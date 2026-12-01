"""File cache for model responses so reruns and demos cost nothing.

The key is a hash of the provider, model and exact request payload. A changed
question wording or model version gives a new key, so stale answers are never reused.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any

from .config import CACHE_DIR


def cache_key(provider: str, model: str, payload: Any) -> str:
    # Key order is kept on purpose: option order is part of the request (stability test)
    blob = json.dumps({"provider": provider, "model": model, "payload": payload}, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


class ResponseCache:
    def __init__(self, root: Path = CACHE_DIR, enabled: bool = True):
        self.root = root
        self.enabled = enabled

    def _path(self, provider: str, key: str) -> Path:
        return self.root / provider / key[:2] / f"{key}.json"

    def get(self, provider: str, key: str) -> dict | None:
        if not self.enabled:
            return None
        path = self._path(provider, key)
        if not path.is_file():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

    def put(self, provider: str, key: str, response: dict, latency_ms: float) -> None:
        if not self.enabled:
            return
        path = self._path(provider, key)
        path.parent.mkdir(parents=True, exist_ok=True)
        record = {"saved_at": time.time(), "latency_ms": latency_ms, "response": response}
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(record, default=str), encoding="utf-8")
        tmp.replace(path)
