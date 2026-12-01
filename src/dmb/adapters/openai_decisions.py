"""OpenAI Decisions API through the official openai Python SDK.

Docs: https://developers.openai.com/docs/guides/decisions and
https://developers.openai.com/api/reference/python/resources/decisions/methods/create/
Conversation history is passed as ordered messages, as the guide recommends.
"""

from __future__ import annotations

from typing import Any

from openai import AsyncOpenAI

from ..config import SetupConfig
from ..questions import CONTEXT, Choice, Noul, Question
from ..schema import Turn
from .common import DecisionAnswers


class OpenAIDecisionsAdapter:
    provider = "openai_decisions"

    def __init__(self, setup: SetupConfig, api_key: str, timeout_s: float, http_client: Any = None):
        self.setup = setup
        self.client = AsyncOpenAI(api_key=api_key, timeout=timeout_s, max_retries=2, http_client=http_client)

    def build_payload(self, history: list[Turn], message: str, questions: list[Question]) -> dict:
        messages: list[dict] = [{"role": "developer", "content": CONTEXT}]
        messages += [{"role": turn.role, "content": turn.text} for turn in history]
        messages.append({"role": "user", "content": message})
        q: list[dict] = []
        for item in questions:
            if isinstance(item, Noul):
                q.append({"type": "predicate", "name": item.id, "instructions": item.instructions})
            elif isinstance(item, Choice):
                q.append(
                    {
                        "type": "choice",
                        "name": item.id,
                        "instructions": item.instructions,
                        "choices": [{"value": value, "description": text} for value, text in item.options.items()],
                    }
                )
        return {"model": self.setup.model, "input": messages, "questions": q}

    async def send(self, payload: dict) -> dict:
        decision = await self.client.decisions.create(
            model=payload["model"], input=payload["input"], questions=payload["questions"]
        )
        body = decision.model_dump(mode="json")
        body["request_id"] = getattr(decision, "_request_id", None)
        return body

    @staticmethod
    def parse(body: dict) -> DecisionAnswers:
        out = DecisionAnswers(model_version=body.get("model"), request_id=body.get("request_id"))
        for answer in body.get("answers") or []:
            name, kind = answer.get("name"), answer.get("type")
            if kind == "predicate":
                out.nouls[name] = float(answer["probability"])
            elif kind == "choice":
                out.choices[name] = {str(p["value"]): float(p["probability"]) for p in answer.get("probabilities") or []}
            elif kind == "refusal":
                out.refusals.append(str(name))
        usage = body.get("usage") or {}
        out.input_tokens = int(usage.get("input_tokens") or 0)
        out.output_tokens = int(usage.get("output_tokens") or 0)
        out.cached_tokens = int((usage.get("input_tokens_details") or {}).get("cached_tokens") or 0)
        return out

    async def aclose(self) -> None:
        await self.client.close()
