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
from rapidfuzz import fuzz, utils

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


# Words in product names that do not identify the product
_NAME_STOP = {"for", "with", "and", "of", "the", "a", "an", "plus", "in", "to", "&"}

# Pack size and count phrases such as "100 Tablets" or "16 oz". Strength such as "5 MG" is kept.
_SIZE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:veggie\s+|vegetarian\s+|liquid\s+)?"
    r"(?:tablets?|caplets?|capsules?|caps|vcaps|softgels?|gummies|chews|chewables?|lozenges?|ct|count|"
    r"servings?|packets?|sticks?|fl\.?\s*oz|oz|lbs?|ml|kg|g)\b",
    re.IGNORECASE,
)


def _tokens(text: str) -> list[str]:
    # Split "200mg" into "200 mg" so it matches names written as "200 MG"
    spaced = re.sub(r"(\d)([a-z])", r"\1 \2", text.lower())
    return re.findall(r"[a-z0-9]+(?:\.[0-9]+)?", spaced)


def _clean_query(text: str) -> str:
    return " ".join(w for w in _tokens(text) if w not in _FILLER)


class Catalog:
    def __init__(self, products: list[Product]):
        self.products = products
        self.by_id = {p.product_id: p for p in products}
        self._keys = [self._key(p) for p in products]
        self._name_tokens = [
            [t for t in _tokens(_SIZE.sub(" ", p.name)) if t not in _NAME_STOP] for p in products
        ]
        self._brand_tokens = [[t for t in _tokens(p.brand or "") if t not in _NAME_STOP] for p in products]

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

        # Coverage uses every word of the query; filler words only leave the overall score
        query_tokens = set(_tokens(query))
        scored = {i: self._score(query_tokens, cleaned, i) for i in range(len(self.products))}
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

    def _score(self, query_tokens: set[str], cleaned: str, index: int) -> float:
        """Mostly: share of the product name words found in the query, allowing small typos.

        A product counts only when nearly all of its name is mentioned, so "melatonin" alone
        does not pick one melatonin product, and "5 MG" versus "3 MG" separates two products.
        """
        name_tokens = self._name_tokens[index]
        if not name_tokens:
            return 0.0
        matched = 0
        for token in name_tokens:
            if token in query_tokens:
                matched += 1
            elif len(token) >= 5 and any(len(q) >= 4 and fuzz.ratio(token, q) >= 88 for q in query_tokens):
                matched += 1
        coverage = matched / len(name_tokens)
        overall = fuzz.token_set_ratio(cleaned, self._keys[index], processor=utils.default_process)
        score = 80.0 * coverage + 0.2 * overall
        brand = self._brand_tokens[index]
        if brand and all(t in query_tokens for t in brand):
            score += 5.0
        return min(score, 100.0)


@lru_cache(maxsize=1)
def get_catalog() -> Catalog:
    return Catalog.load()
