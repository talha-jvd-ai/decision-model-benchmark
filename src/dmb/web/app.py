"""Web demo backend: a password login, live comparison, the test set and saved results.

Serves the built React app from web/dist when it exists, so one container runs
everything. Run locally with: dmb serve
"""

from __future__ import annotations

import asyncio
import hmac
import logging
import os
import secrets as pysecrets
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.sessions import SessionMiddleware

from ..config import ROOT, Secrets, Settings, Thresholds, get_secrets, get_settings
from ..decide import decide
from ..engine import Engine
from ..evaluation import load_run, score_run
from ..metrics import judge
from ..questions import FORM_OPTIONS, ROUTE_OPTIONS, SORT_OPTIONS
from ..schema import CATEGORIES, RawPrediction, Turn
from ..testset import category_counts, load_testset

log = logging.getLogger("dmb.web")

STATIC_DIR = ROOT / "web" / "dist"
MAX_MESSAGE_CHARS = 1000
MAX_HISTORY_TURNS = 10
LOGIN_WINDOW_S = 600
LOGIN_MAX_FAILURES = 5


class LiveBudget:
    """Caps paid model calls per UTC day. Kept in memory, so a restart resets it."""

    def __init__(self, limit: int):
        self.limit = max(0, limit)
        self._day = ""
        self._used = 0

    def _roll(self) -> None:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        if today != self._day:
            self._day, self._used = today, 0

    @property
    def used(self) -> int:
        self._roll()
        return self._used

    @property
    def remaining(self) -> int:
        return max(0, self.limit - self.used)

    def add(self, calls: int) -> None:
        self._roll()
        self._used += calls

    def as_dict(self) -> dict[str, int]:
        return {"limit": self.limit, "used": self.used, "remaining": self.remaining}


class LoginGuard:
    """Slows down password guessing: a few failures per address per window."""

    def __init__(self) -> None:
        self._failures: dict[str, deque[float]] = defaultdict(deque)

    def _recent(self, key: str) -> deque[float]:
        q = self._failures[key]
        cutoff = time.monotonic() - LOGIN_WINDOW_S
        while q and q[0] < cutoff:
            q.popleft()
        return q

    def blocked(self, key: str) -> bool:
        return len(self._recent(key)) >= LOGIN_MAX_FAILURES

    def fail(self, key: str) -> None:
        self._recent(key).append(time.monotonic())

    def reset(self, key: str) -> None:
        self._failures.pop(key, None)


# Request bodies


class LoginBody(BaseModel):
    password: str = Field(max_length=200)


class AskBody(BaseModel):
    message: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)
    history: list[Turn] = Field(default_factory=list, max_length=MAX_HISTORY_TURNS)
    setups: list[str] | None = None
    fresh: bool = False
    reverse_options: bool = False
    thresholds: Thresholds | None = None


class RunItemBody(BaseModel):
    setups: list[str] | None = None
    fresh: bool = False
    thresholds: Thresholds | None = None


class ScoreBody(BaseModel):
    thresholds: Thresholds | None = None


def _cookie_secure() -> bool:
    flag = os.environ.get("COOKIE_SECURE", "").strip().lower()
    if flag in ("1", "true", "yes"):
        return True
    if flag in ("0", "false", "no"):
        return False
    # Render sets RENDER=true on every service, and it always serves HTTPS
    return bool(os.environ.get("RENDER"))


def create_app(
    settings: Settings | None = None,
    secrets: Secrets | None = None,
    engine_factory: Callable[[], Engine] | None = None,
    static_dir: Path | None = STATIC_DIR,
) -> FastAPI:
    settings = settings or get_settings()
    secrets = secrets or get_secrets()
    make_engine = engine_factory or (lambda: Engine(settings=settings, secrets=secrets))

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.engine = make_engine()
        yield
        await app.state.engine.aclose()

    app = FastAPI(title="Decision Model Benchmark", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    session_secret = secrets.session_secret.strip()
    if not session_secret:
        log.warning("SESSION_SECRET is not set; using a random one, so logins reset on every restart.")
        session_secret = pysecrets.token_urlsafe(32)
    app.add_middleware(
        SessionMiddleware,
        secret_key=session_secret,
        session_cookie="dmb_session",
        max_age=7 * 24 * 3600,
        same_site="lax",
        https_only=_cookie_secure(),
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    budget = LiveBudget(secrets.live_calls_per_day)
    guard = LoginGuard()
    app.state.budget = budget

    def require_login(request: Request) -> None:
        if not request.session.get("auth"):
            raise HTTPException(status_code=401, detail="Please log in.")

    def engine_of(request: Request) -> Engine:
        return request.app.state.engine

    def pick_setups(requested: list[str] | None) -> list[str]:
        ids = requested or list(settings.setups)
        unknown = [s for s in ids if s not in settings.setups]
        if unknown:
            raise HTTPException(status_code=400, detail=f"Unknown setups: {', '.join(unknown)}")
        return ids

    def check_budget() -> None:
        if budget.remaining <= 0:
            raise HTTPException(
                status_code=429,
                detail=f"The daily limit of {budget.limit} live model calls is used up. Saved results still work.",
            )

    def charge(raws: list[RawPrediction]) -> None:
        # Only calls that reached a provider count; cache hits are free
        budget.add(sum(1 for raw in raws for call in raw.calls if not call.from_cache))

    def _norm(text: str) -> str:
        return " ".join(text.lower().split())

    def _key(setup_id: str, history: list[Turn], message: str) -> tuple:
        return (setup_id, _norm(message), tuple((t.role, _norm(t.text)) for t in history))

    def saved_answers() -> dict[tuple, RawPrediction]:
        """Answers from the saved test run, so a test question asked again costs nothing.
        These ship with the deployment, unlike the response cache, which lives on one machine."""
        run = load_run()
        if run is None:
            return {}
        items = {i.id: i for i in load_testset()}
        out: dict[tuple, RawPrediction] = {}
        for record in run.predictions:
            item = items.get(record.item_id)
            if item is None or record.raw.error or record.setup_id not in settings.setups:
                continue
            raw = record.raw.model_copy(deep=True)
            for call in raw.calls:
                call.from_cache = True
            out[_key(record.setup_id, item.history, item.message)] = raw
        return out

    async def answer(
        engine: Engine, ids: list[str], history: list[Turn], message: str, fresh: bool, reverse: bool = False
    ) -> list[RawPrediction]:
        saved = {} if fresh or reverse else saved_answers()
        found = {s: saved[_key(s, history, message)] for s in ids if _key(s, history, message) in saved}
        missing = [s for s in ids if s not in found]
        if missing:
            check_budget()
        live = await asyncio.gather(
            *(engine.predict(s, history, message, reverse_options=reverse, use_cache=not fresh) for s in missing)
        )
        by_id = {**found, **dict(zip(missing, live))}
        charge(list(live))
        return [by_id[s] for s in ids]

    def present(raw: RawPrediction, t: Thresholds) -> dict[str, Any]:
        setup = settings.setups[raw.setup_id]
        final = None if raw.error else decide(raw, t)
        return {
            "setup_id": raw.setup_id,
            "label": setup.label,
            "kind": setup.kind,
            "raw": raw.model_dump(exclude={"raw"}),
            "final": final.model_dump() if final else None,
            "from_cache": bool(raw.calls) and all(c.from_cache for c in raw.calls),
        }

    # Public routes

    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> dict[str, bool]:
        return {"ok": True}

    @app.post("/api/login")
    async def login(body: LoginBody, request: Request) -> dict[str, bool]:
        if not secrets.app_password:
            raise HTTPException(status_code=503, detail="APP_PASSWORD is not set on the server.")
        who = request.client.host if request.client else "unknown"
        if guard.blocked(who):
            raise HTTPException(status_code=429, detail="Too many wrong attempts. Try again in 10 minutes.")
        if not hmac.compare_digest(body.password.encode("utf-8"), secrets.app_password.encode("utf-8")):
            guard.fail(who)
            raise HTTPException(status_code=401, detail="Wrong password.")
        guard.reset(who)
        request.session.clear()
        request.session["auth"] = True
        return {"ok": True}

    @app.post("/api/logout")
    async def logout(request: Request) -> dict[str, bool]:
        request.session.clear()
        return {"ok": True}

    @app.get("/api/me")
    async def me(request: Request) -> dict[str, bool]:
        return {"authenticated": bool(request.session.get("auth")), "password_set": bool(secrets.app_password)}

    # Logged in routes

    @app.get("/api/status", dependencies=[Depends(require_login)])
    async def status(engine: Engine = Depends(engine_of)) -> dict[str, Any]:
        missing = engine.setup_status()
        items = load_testset()
        run = load_run()
        return {
            "setups": [
                {
                    "id": s.id,
                    "label": s.label,
                    "kind": s.kind,
                    "provider": s.provider,
                    "model": s.model,
                    "ready": not missing[s.id],
                    "missing": missing[s.id],
                }
                for s in settings.setups.values()
            ],
            "catalog_size": len(engine.catalog),
            "testset_size": len(items),
            "testset_categories": category_counts(items),
            "results": None
            if run is None
            else {"run_id": run.run_id, "created_at": run.created_at, "setups": run.setups, "testset_size": run.testset_size},
            "thresholds": settings.thresholds.model_dump(),
            "live_calls": budget.as_dict(),
            "options": {
                "routes": [{"value": k, "description": v} for k, v in ROUTE_OPTIONS.items()],
                "forms": [{"value": k, "description": v} for k, v in FORM_OPTIONS.items()],
                "sorts": [{"value": k, "description": v} for k, v in SORT_OPTIONS.items()],
                "tags": [{"key": t.key, "label": t.label} for t in engine.vocab.tags],
                "categories": list(CATEGORIES),
            },
        }

    @app.post("/api/ask", dependencies=[Depends(require_login)])
    async def ask(body: AskBody, engine: Engine = Depends(engine_of)) -> dict[str, Any]:
        ids = pick_setups(body.setups)
        raws = await answer(engine, ids, body.history, body.message, body.fresh, body.reverse_options)
        t = body.thresholds or settings.thresholds
        return {"results": [present(r, t) for r in raws], "live_calls": budget.as_dict()}

    @app.get("/api/testset", dependencies=[Depends(require_login)])
    async def testset(engine: Engine = Depends(engine_of)) -> dict[str, Any]:
        items = load_testset()
        ids = {i.expected.product_id for i in items if i.expected.product_id}
        products = {
            pid: {"name": p.short_name or p.name, "brand": p.brand, "price": p.price, "form": p.form, "tags": p.tags}
            for pid in ids
            if (p := engine.catalog.by_id.get(pid))
        }
        return {"items": [i.model_dump() for i in items], "categories": category_counts(items), "products": products}

    @app.post("/api/testset/{item_id}/run", dependencies=[Depends(require_login)])
    async def run_item(item_id: str, body: RunItemBody, engine: Engine = Depends(engine_of)) -> dict[str, Any]:
        item = next((i for i in load_testset() if i.id == item_id), None)
        if item is None:
            raise HTTPException(status_code=404, detail="No such question.")
        ids = pick_setups(body.setups)
        raws = await answer(engine, ids, item.history, item.message, body.fresh)
        t = body.thresholds or settings.thresholds
        results = []
        for raw in raws:
            entry = present(raw, t)
            entry["score"] = judge(item, raw, t, catalog=engine.catalog).model_dump(exclude={"final"})
            results.append(entry)
        return {"item": item.model_dump(), "results": results, "live_calls": budget.as_dict()}

    def scored_payload(t: Thresholds | None, engine: Engine) -> dict[str, Any]:
        run = load_run()
        if run is None:
            return {"available": False}
        items = load_testset()
        scored = score_run(run, items, thresholds=t, settings=settings, catalog=engine.catalog)
        return {
            "available": True,
            "run": {"run_id": run.run_id, "created_at": run.created_at, "setups": run.setups, "testset_size": run.testset_size},
            "thresholds": (t or settings.thresholds).model_dump(),
            **scored.model_dump(),
        }

    @app.get("/api/results", dependencies=[Depends(require_login)])
    async def results(engine: Engine = Depends(engine_of)) -> dict[str, Any]:
        return scored_payload(None, engine)

    @app.post("/api/results/score", dependencies=[Depends(require_login)])
    async def rescore(body: ScoreBody, engine: Engine = Depends(engine_of)) -> dict[str, Any]:
        return scored_payload(body.thresholds, engine)

    @app.get("/api/results/item/{item_id}", dependencies=[Depends(require_login)])
    async def result_item(item_id: str) -> dict[str, Any]:
        run = load_run()
        item = next((i for i in load_testset() if i.id == item_id), None)
        if run is None or item is None:
            raise HTTPException(status_code=404, detail="No saved result for this question.")
        t = settings.thresholds
        out = []
        for record in run.predictions:
            if record.item_id != item_id or record.setup_id not in settings.setups:
                continue
            entry = present(record.raw, t)
            entry["reversed"] = record.raw_reversed.model_dump(exclude={"raw"}) if record.raw_reversed else None
            out.append(entry)
        return {"item": item.model_dump(), "results": out}

    @app.get("/api/tools/price", dependencies=[Depends(require_login)])
    async def tool_price(text: str) -> dict[str, Any]:
        from ..helpers.price import parse_price_range

        return parse_price_range(text[:MAX_MESSAGE_CHARS]).model_dump()

    @app.get("/api/tools/match", dependencies=[Depends(require_login)])
    async def tool_match(text: str, engine: Engine = Depends(engine_of)) -> dict[str, Any]:
        if not len(engine.catalog):
            raise HTTPException(status_code=404, detail="The catalog index is not built yet.")
        pm = settings.product_match
        return engine.catalog.match(text[:MAX_MESSAGE_CHARS], pm.min_score, pm.min_margin).model_dump()

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception) -> JSONResponse:
        log.exception("Unhandled error on %s", request.url.path)
        return JSONResponse(status_code=500, content={"detail": "Something went wrong on the server."})

    if static_dir is not None and (static_dir / "index.html").is_file():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="web")
    else:

        @app.get("/", include_in_schema=False)
        async def no_ui() -> JSONResponse:
            return JSONResponse({"detail": "The web UI is not built. Run: cd web && npm install && npm run build"})

    return app


def get_app() -> FastAPI:
    return create_app()
