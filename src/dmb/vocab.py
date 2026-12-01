"""Controlled vocabulary: dietary tags from the catalog index.

scripts/build_catalog_index.py writes data/catalog/vocab.json. Until then a small
default list is used so the code and tests run.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel

from .config import VOCAB_FILE


class Tag(BaseModel):
    key: str
    label: str
    count: int = 0


DEFAULT_TAGS = [
    Tag(key="vegan", label="Vegan"),
    Tag(key="vegetarian", label="Vegetarian"),
    Tag(key="gluten_free", label="Gluten Free"),
    Tag(key="dairy_free", label="Dairy Free"),
    Tag(key="non_gmo", label="Non-GMO"),
    Tag(key="sugar_free", label="Sugar Free"),
    Tag(key="organic", label="Organic"),
    Tag(key="kosher", label="Kosher"),
]


def tag_key(label: str) -> str:
    """Stable id for a tag label, safe as a question name for every provider."""
    key = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")
    return key or "tag"


class Vocab(BaseModel):
    tags: list[Tag]

    @property
    def tag_keys(self) -> list[str]:
        return [t.key for t in self.tags]

    @classmethod
    def load(cls, path: Path = VOCAB_FILE) -> "Vocab":
        if path.is_file():
            data = json.loads(path.read_text(encoding="utf-8"))
            return cls.model_validate(data)
        return cls(tags=DEFAULT_TAGS)


@lru_cache(maxsize=1)
def get_vocab() -> Vocab:
    return Vocab.load()
