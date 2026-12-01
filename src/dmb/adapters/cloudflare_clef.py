"""Clef-flash on Cloudflare Workers AI through the REST API.

Docs: https://developers.cloudflare.com/workers-ai/models/clef-flash/ and
https://developers.cloudflare.com/workers-ai/get-started/rest-api/
The request and answers follow the System One format; over REST the reply sits
under "result" inside Cloudflare's envelope.
"""

from __future__ import annotations

import asyncio
import json

import httpx

from ..config import SetupConfig
from ..questions import Choice, Noul, Question
from ..schema import Turn
from .common import AdapterError, DecisionAnswers, parse_system_one, system_one_state

API_BASE = "https://api.cloudflare.com/client/v4"
MAX_QUESTIONS = 64  # documented limit per request
RETRY_STATUSES = {408, 429, 500, 502, 503, 504, 529}


class ClefAdapter:
    provider = "cloudflare"

    def __init__(self, setup: SetupConfig, account_id: str, api_token: str, timeout_s: float, transport=None):
        self.setup = setup
        self.url = f"{API_BASE}/accounts/{account_id}/ai/run/{setup.route or '@cf/cloudflare/clef-flash'}"
        self.client = httpx.AsyncClient(
            headers={"Authorization": f"Bearer {api_token}"},
            timeout=timeout_s,
            transport=transport,
        )

    def build_payload(self, history: list[Turn], message: str, questions: list[Question]) -> dict:
        if len(questions) > MAX_QUESTIONS:
            raise AdapterError(f"Clef accepts at most {MAX_QUESTIONS} questions, got {len(questions)}")
        q: dict[str, dict] = {}
        for item in questions:
            if isinstance(item, Noul):
                q[item.id] = {"type": "noul", "instructions": item.instructions}
            elif isinstance(item, Choice):
                q[item.id] = {"type": "choice", "instructions": item.instructions, "criteria": dict(item.options)}
        return {"model": self.setup.model, "state": system_one_state(history, message), "questions": q}

    async def send(self, payload: dict) -> dict:
        last_error = ""
        for attempt in range(3):
            response = await self.client.post(self.url, json=payload)
            if response.status_code in RETRY_STATUSES and attempt < 2:
                last_error = f"HTTP {response.status_code}"
                await asyncio.sleep(0.5 * (2**attempt))
                continue
            try:
                data = response.json()
            except json.JSONDecodeError as exc:
                raise AdapterError(f"Cloudflare returned HTTP {response.status_code} with a non JSON body") from exc
            if response.status_code >= 400 or data.get("success") is False:
                errors = data.get("errors") or [{"message": f"HTTP {response.status_code}"}]
                raise AdapterError("Cloudflare error: " + "; ".join(str(e.get("message", e)) for e in errors))
            body = data.get("result", data)
            body.setdefault("request_id", response.headers.get("cf-ray"))
            return body
        raise AdapterError(f"Cloudflare request failed after retries ({last_error})")

    @staticmethod
    def parse(body: dict) -> DecisionAnswers:
        return parse_system_one(body)

    async def aclose(self) -> None:
        await self.client.aclose()
