"""Jev through the official TypeSafe Python SDK (typesafe-sdk).

Docs: https://docs.typesafe.ai/sdk/python/usage/basic.md and
https://docs.typesafe.ai/api/system-one.md
"""

from __future__ import annotations

from typing import Any

import typesafe_sdk as ts

from ..config import SetupConfig
from ..questions import Choice, Noul, Question
from ..schema import Turn
from .common import DecisionAnswers, parse_system_one, system_one_state


class JevAdapter:
    provider = "typesafe"

    def __init__(self, setup: SetupConfig, api_key: str, timeout_s: float, transport: Any = None):
        self.setup = setup
        self.timeout_s = timeout_s
        self.client = ts.AsyncTypeSafeClient(
            api_key=api_key,
            model=setup.model,
            retry=ts.RetryPolicy(max_retries=2, timeout=timeout_s * 2),
            timeout=timeout_s,
            transport=transport,
        )

    def build_payload(self, history: list[Turn], message: str, questions: list[Question]) -> dict:
        """JSON body as sent to POST /v1/systemone. Also used as the cache key."""
        q: dict[str, dict] = {}
        for item in questions:
            if isinstance(item, Noul):
                q[item.id] = {"type": "noul", "instructions": item.instructions}
            elif isinstance(item, Choice):
                q[item.id] = {"type": "choice", "instructions": item.instructions, "criteria": dict(item.options)}
        return {"model": self.setup.model, "state": system_one_state(history, message), "questions": q}

    async def send(self, payload: dict) -> dict:
        questions: dict[str, ts.Noul | ts.Choice] = {}
        for qid, spec in payload["questions"].items():
            if spec["type"] == "noul":
                questions[qid] = ts.Noul(instructions=spec["instructions"])
            else:
                questions[qid] = ts.Choice(instructions=spec["instructions"], criteria=spec["criteria"])
        response = await self.client.system_one(
            payload["state"], questions, model=payload["model"], timeout=self.timeout_s
        )
        body = {
            "model": response.model,
            "answers": {qid: answer.model_dump(mode="json") for qid, answer in response.answers.items()},
            "usage": response.usage.model_dump(mode="json") if response.usage else {},
        }
        try:
            body["request_id"] = response.request_id
        except Exception:  # header may be missing
            body["request_id"] = None
        return body

    @staticmethod
    def parse(body: dict) -> DecisionAnswers:
        return parse_system_one(body)

    async def aclose(self) -> None:
        await self.client.aclose()
