"""Catalog index and product name matching with RapidFuzz.

The catalog index (data/catalog/products.json) is a slim list built from the raw
catalog export by scripts/build_catalog_index.py.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, Field
from rapidfuzz import fuzz, process, utils

from ..config import CATALOG_INDEX
from ..schema import ProductCandidate


class Product(BaseModel):
    product_id: str
    name: str
    brand: str | None = None
    form: str | None = None
    price: float | None = None
    tags: list[str] = Field(default_factory=list)
    category: str | None = None


class MatchResult(BaseModel):
    best: ProductCandidate | None = None
    candidates: list[ProductCandidate] = Field(default_factory=list)
    ambiguous: bool = False


# Words that say nothing about which product is meant
_FILLER = {
    "what", "whats", "is", "the", "a", "an", "of", "for", "does", "do", "it", "this", "that",
    "how", "much", "price", "cost", "costs", "tell", "me", "about", "can", "i", "you", "your",
    "have", "has", "in", "stock", "come", "comes", "please", "show", "give", "and", "or", "with",
    "my", "get", "buy", "need", "want", "any", "there", "are", "available", "which", "one",
}


def _clean_query(text: str) -> str:
    words = re.findall(r"[a-z0-9.+%-]+", text.lower())
    kept = [w for w in words if w not in _FILLER]
    return " ".join(kept)


class Catalog:
    def __init__(self, products: list[Product]):
        self.products = products
        self.by_id = {p.product_id: p for p in products}
        self._keys = [self._key(p) for p in products]

    @staticmethod
    def _key(product: Product) -> str:
        brand = product.brand or ""
        name = product.name
        if brand and not name.lower().startswith(brand.lower()):
            return f"{brand} {name}"
        return name

    @classmethod
    def load(cls, path: Path = CATALOG_INDEX) -> "Catalog":
        if not path.is_file():
            return cls([])
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls([Product.model_validate(item) for item in data])

    def __len__(self) -> int:
        return len(self.products)

    def match(self, query: str, min_score: float = 88.0, min_margin: float = 3.0, limit: int = 5) -> MatchResult:
        """Best catalog product for a query, or None when nothing is close or two are tied."""
        cleaned = _clean_query(query)
        if not cleaned or not self.products:
            return MatchResult()

        scored: dict[int, float] = {}
        for scorer in (fuzz.token_set_ratio, fuzz.partial_ratio, fuzz.WRatio):
            for _, score, index in process.extract(
                cleaned, self._keys, scorer=scorer, processor=utils.default_process, limit=limit * 3
            ):
                scored[index] = max(scored.get(index, 0.0), self._combined(cleaned, index))

        ranked = sorted(scored.items(), key=lambda kv: kv[1], reverse=True)[:limit]
        candidates = [
            ProductCandidate(
                product_id=self.products[i].product_id,
                name=self._keys[i],
                score=round(score, 1),
            )
            for i, score in ranked
        ]
        if not candidates or candidates[0].score < min_score:
            return MatchResult(candidates=candidates)
        if len(candidates) > 1 and candidates[0].score - candidates[1].score < min_margin:
            return MatchResult(candidates=candidates, ambiguous=True)
        return MatchResult(best=candidates[0], candidates=candidates)

    def _combined(self, cleaned: str, index: int) -> float:
        """Average of a subset score and a whole string score so long names are not favoured."""
        key = self._keys[index]
        subset = fuzz.token_set_ratio(cleaned, key, processor=utils.default_process)
        whole = fuzz.token_sort_ratio(cleaned, key, processor=utils.default_process)
        partial = fuzz.partial_ratio(cleaned, key, processor=utils.default_process)
        return 0.5 * subset + 0.25 * partial + 0.25 * whole


@lru_cache(maxsize=1)
def get_catalog() -> Catalog:
    return Catalog.load()
