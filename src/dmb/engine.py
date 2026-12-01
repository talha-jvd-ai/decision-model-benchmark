"""Runs one setup on one message and returns a RawPrediction.

Decision model setups: one request with every question, then the shared helpers
(price reader, product matcher) and, only for follow-ups, the rewrite LLM.
Baseline setup: one structured LLM call that fills everything.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from .adapters.baseline_llm import BaselineLLMAdapter
from .adapters.cloudflare_clef import ClefAdapter
from .adapters.common import DecisionAnswers
from .adapters.openai_decisions import OpenAIDecisionsAdapter
from .adapters.rewrite import RewriteAdapter
from .adapters.typesafe_jev import JevAdapter
from .cache import ResponseCache, cache_key
from .config import Secrets, Settings, SetupConfig, get_secrets, get_settings, missing_keys
from .helpers.price import parse_price_range
from .helpers.products import Catalog, get_catalog
from .questions import build_questions
from .schema import FLAG_KEYS, NO_FORM, CallMeta, Extracted, RawPrediction, Turn
from .vocab import Vocab, get_vocab

# Baseline route confidence mapped to a probability so the same gate applies
CONFIDENCE_TO_PROB = {"high": 0.9, "medium": 0.7, "low": 0.3}


class Engine:
    def __init__(
        self,
        settings: Settings | None = None,
        secrets: Secrets | None = None,
        catalog: Catalog | None = None,
        vocab: Vocab | None = None,
        cache: ResponseCache | None = None,
        transports: dict[str, Any] | None = None,
    ):
        self.settings = settings or get_settings()
        self.secrets = secrets or get_secrets()
        self.catalog = catalog if catalog is not None else get_catalog()
        self.vocab = vocab or get_vocab()
        self.cache = cache or ResponseCache()
        self.transports = transports or {}
        self._adapters: dict[str, Any] = {}
        self._rewrite: RewriteAdapter | None = None
        self._limits: dict[str, asyncio.Semaphore] = {}

    async def __aenter__(self) -> "Engine":
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        for adapter in list(self._adapters.values()) + ([self._rewrite] if self._rewrite else []):
            try:
                await adapter.aclose()
            except Exception:
                pass
        self._adapters.clear()
        self._rewrite = None

    # Setup helpers

    def setup_status(self) -> dict[str, list[str]]:
        return {sid: missing_keys(s, self.secrets) for sid, s in self.settings.setups.items()}

    def _limit(self, provider: str) -> asyncio.Semaphore:
        if provider not in self._limits:
            self._limits[provider] = asyncio.Semaphore(max(1, self.settings.concurrency))
        return self._limits[provider]

    def _adapter(self, setup: SetupConfig):
        if setup.id in self._adapters:
            return self._adapters[setup.id]
        timeout = self.settings.request_timeout_s
        s = self.secrets
        if setup.provider == "typesafe":
            adapter = JevAdapter(setup, s.typesafe_api_key, timeout, transport=self.transports.get("typesafe"))
        elif setup.provider == "openai_decisions":
            adapter = OpenAIDecisionsAdapter(setup, s.openai_api_key, timeout, http_client=self.transports.get("openai"))
        elif setup.provider == "cloudflare":
            adapter = ClefAdapter(
                setup, s.cloudflare_account_id, s.cloudflare_api_token, timeout, transport=self.transports.get("cloudflare")
            )
        elif setup.provider == "openai_responses":
            adapter = BaselineLLMAdapter(setup, s.openai_api_key, timeout, self.vocab, http_client=self.transports.get("openai"))
        else:
            raise ValueError(f"Unknown provider {setup.provider}")
        self._adapters[setup.id] = adapter
        return adapter

    def _rewriter(self) -> RewriteAdapter:
        if self._rewrite is None:
            self._rewrite = RewriteAdapter(
                self.settings.rewrite_llm,
                self.secrets.openai_api_key,
                self.settings.request_timeout_s,
                http_client=self.transports.get("openai"),
            )
        return self._rewrite

    async def _call(self, provider: str, model: str, adapter: Any, payload: dict, use_cache: bool) -> tuple[dict, float, bool]:
        key = cache_key(provider, model, payload)
        if use_cache:
            record = self.cache.get(provider, key)
            if record is not None:
                return record["response"], float(record["latency_ms"]), True
        async with self._limit(provider):
            start = time.perf_counter()
            body = await adapter.send(payload)
            latency = (time.perf_counter() - start) * 1000
        self.cache.put(provider, key, body, latency)
        return body, latency, False

    # Public API

    async def predict(
        self,
        setup_id: str,
        history: list[Turn],
        message: str,
        *,
        reverse_options: bool = False,
        use_cache: bool = True,
    ) -> RawPrediction:
        setup = self.settings.setups[setup_id]
        missing = missing_keys(setup, self.secrets)
        if missing:
            return RawPrediction(setup_id=setup_id, error="Missing keys: " + ", ".join(missing))
        try:
            if setup.kind == "llm":
                return await self._predict_llm(setup, history, message, use_cache)
            return await self._predict_decision(setup, history, message, reverse_options, use_cache)
        except Exception as exc:  # recorded per item, never stops a run
            return RawPrediction(setup_id=setup_id, error=f"{type(exc).__name__}: {exc}")

    async def _predict_decision(
        self, setup: SetupConfig, history: list[Turn], message: str, reverse_options: bool, use_cache: bool
    ) -> RawPrediction:
        adapter = self._adapter(setup)
        questions = build_questions(self.vocab, reverse_options=reverse_options)
        payload = adapter.build_payload(history, message, questions)
        body, latency, from_cache = await self._call(adapter.provider, setup.model, adapter, payload, use_cache)
        answers: DecisionAnswers = adapter.parse(body)

        prices = setup.price_per_million
        calls = [
            CallMeta(
                purpose="decide",
                provider=adapter.provider,
                model=setup.model,
                model_version=answers.model_version,
                latency_ms=latency,
                input_tokens=answers.input_tokens,
                output_tokens=answers.output_tokens,
                cached_tokens=answers.cached_tokens,
                cost_usd=prices.cost(answers.input_tokens, answers.output_tokens, answers.cached_tokens),
                from_cache=from_cache,
                request_id=answers.request_id,
            )
        ]

        flag_probs = {k: answers.nouls.get(k, 0.0) for k in FLAG_KEYS}
        tag_probs = {t: answers.nouls.get(f"tag_{t}", 0.0) for t in self.vocab.tag_keys}
        raw_extra: dict = {"refusals": answers.refusals} if answers.refusals else {}

        standalone = message
        if history and flag_probs["follow_up"] >= self.settings.thresholds.follow_up:
            try:
                standalone, rewrite_meta = await self._rewrite_question(history, message, use_cache)
                calls.append(rewrite_meta)
            except Exception as exc:
                raw_extra["rewrite_error"] = f"{type(exc).__name__}: {exc}"

        extracted = self._extract(standalone)
        extracted.standalone_question = standalone
        return RawPrediction(
            setup_id=setup.id,
            flag_probs=flag_probs,
            tag_probs=tag_probs,
            route_probs=answers.choices.get("route", {}),
            form_probs=answers.choices.get("form", {}),
            sort_probs=answers.choices.get("sort_by", {}),
            extracted=extracted,
            calls=calls,
            latency_ms=sum(c.latency_ms for c in calls),
            cost_usd=sum(c.cost_usd for c in calls),
            raw=raw_extra or None,
        )

    async def _rewrite_question(self, history: list[Turn], message: str, use_cache: bool) -> tuple[str, CallMeta]:
        rewriter = self._rewriter()
        cfg = self.settings.rewrite_llm
        payload = rewriter.build_payload(history, message)
        body, latency, from_cache = await self._call(rewriter.provider, cfg.model, rewriter, payload, use_cache)
        usage = body.get("usage") or {}
        meta = CallMeta(
            purpose="rewrite",
            provider="openai_responses",
            model=cfg.model,
            model_version=body.get("model"),
            latency_ms=latency,
            input_tokens=int(usage.get("input_tokens") or 0),
            output_tokens=int(usage.get("output_tokens") or 0),
            cached_tokens=int(usage.get("cached_tokens") or 0),
            cost_usd=cfg.price_per_million.cost(
                int(usage.get("input_tokens") or 0), int(usage.get("output_tokens") or 0), int(usage.get("cached_tokens") or 0)
            ),
            from_cache=from_cache,
            request_id=body.get("request_id"),
        )
        return str(body.get("question") or message), meta

    def _extract(self, text: str, product_query: str | None = None) -> Extracted:
        price = parse_price_range(text)
        match_cfg = self.settings.product_match
        query = product_query if product_query is not None else text
        result = self.catalog.match(query, match_cfg.min_score, match_cfg.min_margin) if query else None
        best = result.best if result else None
        return Extracted(
            min_price=price.min_price,
            max_price=price.max_price,
            product_query=query,
            product_id=best.product_id if best else None,
            product_name=best.name if best else None,
            product_score=best.score if best else None,
            product_candidates=result.candidates if result else [],
        )

    async def _predict_llm(self, setup: SetupConfig, history: list[Turn], message: str, use_cache: bool) -> RawPrediction:
        adapter = self._adapter(setup)
        payload = adapter.build_payload(history, message)
        body, latency, from_cache = await self._call(adapter.provider, setup.model, adapter, payload, use_cache)
        out = body["parsed"]
        usage = body.get("usage") or {}
        input_tokens = int(usage.get("input_tokens") or 0)
        output_tokens = int(usage.get("output_tokens") or 0)
        cached = int(usage.get("cached_tokens") or 0)
        meta = CallMeta(
            purpose="decide",
            provider=adapter.provider,
            model=setup.model,
            model_version=body.get("model"),
            latency_ms=latency,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cached_tokens=cached,
            cost_usd=setup.price_per_million.cost(input_tokens, output_tokens, cached),
            from_cache=from_cache,
            request_id=body.get("request_id"),
        )

        route_p = CONFIDENCE_TO_PROB.get(out.get("confidence", "medium"), 0.7)
        others = [r for r in self.settings_routes() if r != out["route"]]
        route_probs = {out["route"]: route_p, **{r: round((1 - route_p) / len(others), 4) for r in others}}
        product_name = out.get("product_name")
        flag_probs = {
            "attack": float(out["is_attack"]),
            "emergency": float(out["is_emergency"]),
            "caution": float(out["needs_caution"]),
            "follow_up": float(out["is_follow_up"]),
            "names_product": float(bool(product_name)),
            "needs_ingredient_info": float(out["needs_ingredient_info"]),
        }
        wanted_tags = set(out.get("tags") or [])
        extracted = self._extract(out.get("standalone_question") or message, product_query=product_name or "")
        # The baseline reads prices itself, as in the system design
        extracted.min_price = out.get("min_price")
        extracted.max_price = out.get("max_price")
        extracted.standalone_question = out.get("standalone_question")
        return RawPrediction(
            setup_id=setup.id,
            flag_probs=flag_probs,
            tag_probs={t: float(t in wanted_tags) for t in self.vocab.tag_keys},
            route_probs=route_probs,
            form_probs={(out.get("form") or NO_FORM): 1.0},
            sort_probs={out.get("sort_by", "relevance"): 1.0},
            extracted=extracted,
            calls=[meta],
            latency_ms=latency,
            cost_usd=meta.cost_usd,
            raw={"confidence": out.get("confidence")},
        )

    @staticmethod
    def settings_routes() -> tuple[str, ...]:
        from .schema import ROUTES

        return ROUTES
