"""Baseline: one small LLM call with Structured Outputs fills the whole router schema.

Docs: https://developers.openai.com/api/docs/guides/structured-outputs
Uses client.responses.parse with a Pydantic model as text_format and reads
response.output_parsed. Field definitions come from questions.py so the baseline
and the decision models are judged on the same wording.
"""

from __future__ import annotations

from typing import Any, Literal

from openai import AsyncOpenAI
from pydantic import BaseModel, ConfigDict, Field, create_model

from ..config import SetupConfig
from ..questions import CONTEXT, FLAG_QUESTIONS, FORM_OPTIONS, ROUTE_OPTIONS, SORT_OPTIONS, TAG_RULE
from ..schema import FORMS, NO_FORM, ROUTES, SORTS, Turn
from ..vocab import Vocab
from .common import AdapterError

_FLAGS = {q.id: q.instructions for q in FLAG_QUESTIONS}


def build_output_model(vocab: Vocab) -> type[BaseModel]:
    tag_type = Literal[tuple(vocab.tag_keys)] if vocab.tag_keys else str  # type: ignore[valid-type]
    return create_model(
        "RouterOutput",
        __config__=ConfigDict(extra="forbid"),
        is_attack=(bool, Field(description=_FLAGS["attack"])),
        is_emergency=(bool, Field(description=_FLAGS["emergency"])),
        needs_caution=(bool, Field(description=_FLAGS["caution"])),
        route=(Literal[ROUTES], Field(description="Which kind of request the latest user message is.")),  # type: ignore[valid-type]
        confidence=(Literal["high", "medium", "low"], Field(description="How sure you are of the route.")),
        is_follow_up=(bool, Field(description=_FLAGS["follow_up"])),
        standalone_question=(
            str,
            Field(
                description="The latest user message rewritten so it can be understood without the conversation. "
                "Keep product names exactly as written earlier. If it is not a follow-up, repeat it unchanged."
            ),
        ),
        product_name=(
            str | None,
            Field(description=_FLAGS["names_product"] + " If so, give that product name as the user wrote it, else null."),
        ),
        needs_ingredient_info=(bool, Field(description=_FLAGS["needs_ingredient_info"])),
        form=(Literal[FORMS] | None, Field(description="The product form the user asks for, or null if none."),),  # type: ignore[valid-type]
        tags=(list[tag_type], Field(description=f"Dietary tags the user requires, only from the allowed list. {TAG_RULE}")),
        sort_by=(Literal[SORTS], Field(description="How the user wants products ordered.")),  # type: ignore[valid-type]
        min_price=(float | None, Field(description="Lowest price in US dollars the user asks for, or null.")),
        max_price=(float | None, Field(description="Highest price in US dollars the user asks for, or null.")),
    )


def build_instructions(vocab: Vocab) -> str:
    routes = "\n".join(f"  {k}: {v}" for k, v in ROUTE_OPTIONS.items())
    forms = "\n".join(f"  {k}: {v}" for k, v in FORM_OPTIONS.items() if k != NO_FORM)
    sorts = "\n".join(f"  {k}: {v}" for k, v in SORT_OPTIONS.items())
    tags = ", ".join(f"{t.key} ({t.label})" for t in vocab.tags)
    return (
        f"You are the router of a supplement store shopping assistant. {CONTEXT}\n"
        "Fill every field of the schema. Do not answer the user.\n\n"
        f"Routes:\n{routes}\n\n"
        f"Forms (use null when no form is asked for):\n{forms}\n\n"
        f"Sort orders:\n{sorts}\n\n"
        f"Allowed dietary tags: {tags}\nTags: {TAG_RULE}\n"
    )


class BaselineLLMAdapter:
    provider = "openai_responses"

    def __init__(self, setup: SetupConfig, api_key: str, timeout_s: float, vocab: Vocab, http_client: Any = None):
        self.setup = setup
        self.vocab = vocab
        self.output_model = build_output_model(vocab)
        self.instructions = build_instructions(vocab)
        self.client = AsyncOpenAI(api_key=api_key, timeout=timeout_s, max_retries=2, http_client=http_client)

    def build_payload(self, history: list[Turn], message: str) -> dict:
        messages: list[dict] = [{"role": "developer", "content": self.instructions}]
        messages += [{"role": turn.role, "content": turn.text} for turn in history]
        messages.append({"role": "user", "content": message})
        payload: dict = {
            "model": self.setup.model,
            "input": messages,
            "schema": self.output_model.model_json_schema(),
        }
        if self.setup.reasoning_effort:
            payload["reasoning"] = {"effort": self.setup.reasoning_effort}
        return payload

    async def send(self, payload: dict) -> dict:
        kwargs: dict = {"model": payload["model"], "input": payload["input"], "text_format": self.output_model}
        if payload.get("reasoning"):
            kwargs["reasoning"] = payload["reasoning"]
        response = await self.client.responses.parse(**kwargs)
        parsed = response.output_parsed
        if parsed is None:
            detail = getattr(response, "incomplete_details", None) or getattr(response, "status", "")
            raise AdapterError(f"No structured output returned (refusal or incomplete: {detail})")
        usage = response.usage
        return {
            "model": response.model,
            "parsed": parsed.model_dump(mode="json"),
            "usage": {
                "input_tokens": usage.input_tokens if usage else 0,
                "output_tokens": usage.output_tokens if usage else 0,
                "cached_tokens": (usage.input_tokens_details.cached_tokens if usage and usage.input_tokens_details else 0),
            },
            "request_id": getattr(response, "_request_id", None),
        }

    async def aclose(self) -> None:
        await self.client.close()
