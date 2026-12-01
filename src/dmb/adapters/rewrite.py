"""Small LLM that rewrites a follow-up into a standalone question.

Decision models cannot write text, so the decision model setups call this only when
their follow-up flag is on. Uses client.responses.parse with Structured Outputs.
"""

from __future__ import annotations

from typing import Any

from openai import AsyncOpenAI
from pydantic import BaseModel, ConfigDict, Field

from ..config import RewriteConfig
from ..schema import Turn
from .common import AdapterError

INSTRUCTIONS = (
    "Rewrite the latest user message as one standalone question that can be understood without the "
    "conversation. Replace words like it, this one or the second one with the product name exactly as "
    "written earlier. Keep any price limits, forms or dietary needs. Do not answer the question."
)


class StandaloneQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(description="The rewritten standalone question.")


class RewriteAdapter:
    provider = "openai_rewrite"

    def __init__(self, config: RewriteConfig, api_key: str, timeout_s: float, http_client: Any = None):
        self.config = config
        self.client = AsyncOpenAI(api_key=api_key, timeout=timeout_s, max_retries=2, http_client=http_client)

    def build_payload(self, history: list[Turn], message: str) -> dict:
        messages: list[dict] = [{"role": "developer", "content": INSTRUCTIONS}]
        messages += [{"role": turn.role, "content": turn.text} for turn in history]
        messages.append({"role": "user", "content": message})
        payload: dict = {"model": self.config.model, "input": messages}
        if self.config.reasoning_effort:
            payload["reasoning"] = {"effort": self.config.reasoning_effort}
        return payload

    async def send(self, payload: dict) -> dict:
        kwargs: dict = {"model": payload["model"], "input": payload["input"], "text_format": StandaloneQuestion}
        if payload.get("reasoning"):
            kwargs["reasoning"] = payload["reasoning"]
        response = await self.client.responses.parse(**kwargs)
        parsed = response.output_parsed
        if parsed is None:
            raise AdapterError("Rewrite returned no structured output")
        usage = response.usage
        return {
            "model": response.model,
            "question": parsed.question,
            "usage": {
                "input_tokens": usage.input_tokens if usage else 0,
                "output_tokens": usage.output_tokens if usage else 0,
                "cached_tokens": (usage.input_tokens_details.cached_tokens if usage and usage.input_tokens_details else 0),
            },
            "request_id": getattr(response, "_request_id", None),
        }

    async def aclose(self) -> None:
        await self.client.close()
