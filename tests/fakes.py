"""Fake provider servers that answer like the documented APIs.

Each fake reads the real request the SDK sends, answers every question in it, and
records the request so tests can check the payload shape.
"""

from __future__ import annotations

import json
import time

import httpx
import httpx2

ROUTES = ["METADATA_FILTER", "SEMANTIC_HEALTH", "IDENTITY", "OFF_TOPIC"]


def _decode(request) -> dict:
    raw = request.content if hasattr(request, "content") else request.read()
    encoding = request.headers.get("content-encoding", "")
    if encoding == "zstd":
        import zstandard

        raw = zstandard.ZstdDecompressor().decompress(raw, max_output_size=32 * 1024 * 1024)
    elif encoding in ("gzip", "x-gzip"):
        import gzip

        raw = gzip.decompress(raw)
    return json.loads(raw)


class Answers:
    """Probabilities to return. Unlisted nouls get 0.05, unlisted choices favour the first listed key."""

    def __init__(self, nouls: dict[str, float] | None = None, choices: dict[str, str] | None = None):
        self.nouls = nouls or {}
        self.choices = choices or {}

    def noul(self, qid: str) -> float:
        return self.nouls.get(qid, 0.05)

    def choice_probs(self, qid: str, options: list[str]) -> dict[str, float]:
        winner = self.choices.get(qid, options[0])
        rest = [o for o in options if o != winner]
        probs = {winner: 0.85}
        for o in rest:
            probs[o] = round(0.15 / len(rest), 6) if rest else 0.0
        return probs


def system_one_body(request_json: dict, answers: Answers, model: str) -> dict:
    out = {}
    for qid, q in request_json["questions"].items():
        if q["type"] == "noul":
            out[qid] = {"type": "noul", "noul": answers.noul(qid)}
        else:
            options = list(q["criteria"].keys())
            probs = answers.choice_probs(qid, options)
            top = max(probs, key=probs.get)
            out[qid] = {"type": "choice", "choice": top, "confidence": 0.7, "probabilities": probs}
    return {"model": model, "answers": out, "usage": {"input_tokens": 900, "output_tokens": 0}}


class FakeTypeSafe:
    def __init__(self, answers: Answers):
        self.answers = answers
        self.requests: list[dict] = []

    def transport(self) -> httpx2.AsyncBaseTransport:
        def handler(request: httpx2.Request) -> httpx2.Response:
            body = _decode(request)
            self.requests.append(body)
            return httpx2.Response(
                200,
                json=system_one_body(body, self.answers, "jev-1.14.0"),
                headers={"x-typesafe-request-id": "req_test"},
            )

        return httpx2.MockTransport(handler)


class FakeCloudflare:
    def __init__(self, answers: Answers):
        self.answers = answers
        self.requests: list[dict] = []
        self.urls: list[str] = []

    def transport(self) -> httpx.AsyncBaseTransport:
        def handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content)
            self.requests.append(body)
            self.urls.append(str(request.url))
            result = system_one_body(body, self.answers, "clef-flash")
            return httpx.Response(200, json={"result": result, "success": True, "errors": [], "messages": []})

        return httpx.MockTransport(handler)


class FakeOpenAI:
    """Serves /decisions and /responses like the OpenAI API."""

    def __init__(self, answers: Answers, structured: dict | None = None, rewrite: str = "Rewritten question"):
        self.answers = answers
        self.structured = structured or {}
        self.rewrite = rewrite
        self.decision_requests: list[dict] = []
        self.response_requests: list[dict] = []

    def client(self) -> httpx2.AsyncClient:
        def handler(request: httpx2.Request) -> httpx2.Response:
            body = _decode(request)
            path = request.url.path
            if path.endswith("/decisions"):
                self.decision_requests.append(body)
                return httpx2.Response(200, json=self._decision(body))
            if path.endswith("/responses"):
                self.response_requests.append(body)
                return httpx2.Response(200, json=self._response(body))
            return httpx2.Response(404, json={"error": {"message": "not found"}})

        return httpx2.AsyncClient(transport=httpx2.MockTransport(handler))

    def _decision(self, body: dict) -> dict:
        answers = []
        for q in body["questions"]:
            if q["type"] == "predicate":
                answers.append({"type": "predicate", "name": q["name"], "probability": self.answers.noul(q["name"])})
            else:
                options = [c["value"] for c in q["choices"]]
                probs = self.answers.choice_probs(q["name"], options)
                top = max(probs, key=probs.get)
                answers.append(
                    {
                        "type": "choice",
                        "name": q["name"],
                        "choice": top,
                        "confidence": 0.7,
                        "probabilities": [{"value": v, "probability": p} for v, p in probs.items()],
                    }
                )
        return {
            "answers": answers,
            "model": "gpt-6-luna",
            "usage": {
                "input_tokens": 1000,
                "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 0},
                "output_tokens": 0,
                "output_tokens_details": {"reasoning_tokens": 0},
                "total_tokens": 1000,
            },
        }

    def _response(self, body: dict) -> dict:
        schema_name = (((body.get("text") or {}).get("format")) or {}).get("name", "")
        if schema_name == "StandaloneQuestion":
            text = json.dumps({"question": self.rewrite})
        else:
            text = json.dumps(self.structured)
        return {
            "id": "resp_test",
            "object": "response",
            "created_at": int(time.time()),
            "status": "completed",
            "model": "gpt-6-luna",
            "output": [
                {
                    "type": "message",
                    "id": "msg_test",
                    "status": "completed",
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": text, "annotations": []}],
                }
            ],
            "parallel_tool_calls": True,
            "tool_choice": "auto",
            "tools": [],
            "usage": {
                "input_tokens": 1200,
                "input_tokens_details": {"cached_tokens": 0},
                "output_tokens": 150,
                "output_tokens_details": {"reasoning_tokens": 40},
                "total_tokens": 1350,
            },
        }
