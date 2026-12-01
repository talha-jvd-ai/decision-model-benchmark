"""Catalog index and product name matching with RapidFuzz.

The catalog index (data/catalog/products.json) is a slim list built from the raw
catalog export by scripts/build_catalog_index.py.
"""

from __future__ import annotations

import json
import math
import re
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, Field
from rapidfuzz import fuzz

from ..config import CATALOG_INDEX
from ..schema import ProductCandidate


class Product(BaseModel):
    product_id: str
    name: str
    short_name: str | None = None
    brand: str | None = None
    form: str | None = None
    price: float | None = None
    rating: float | None = None
    in_stock: bool | None = None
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
_NAME_STOP = {"for", "with", "and", "of", "the", "a", "an", "in", "to", "&"}

# Pack size and count phrases such as "100 Tablets" or "16 oz". Strength such as "5 MG" is kept.
_SIZE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:veggie\s+|vegetarian\s+|liquid\s+)?"
    r"(?:tablets?|caplets?|capsules?|caps|vcaps|softgels?|gummies|chews|chewables?|lozenges?|ct|count|"
    r"servings?|packets?|sticks?|fl\.?\s*oz|oz|lbs?|ml|kg|g)\b",
    re.IGNORECASE,
)


# Separators between the core name and marketing phrases: "Ubiquinol - Supports Heart Health - 100 MG"
_SEP = re.compile(r"\s+[-–—]\s+|(?<=\w)[-–—]\s+|\s+[-–—](?=\s)")
_STRENGTH = re.compile(r"\d[\d,.]*\s*(?:mg|mcg|iu|g|billion|cfu|c|x)\b|\d+\s*:\s*1\b", re.IGNORECASE)
_TRAILING_PACK = re.compile(r"\s*\([^)]*\)\s*$")
_PAREN = re.compile(r"\([^)]*\)")


def short_name(name: str) -> str:
    """The part of a catalog name people actually say: core name plus strength.

    "Ubiquinol CoQ-10- Helps Energy Production, Supports Heart Health - 100 MG (120 Softgels)"
    becomes "Ubiquinol CoQ-10 100 MG".
    """
    core = _TRAILING_PACK.sub("", name).strip()
    segments = [seg.strip() for seg in _SEP.split(core) if seg.strip()]
    if not segments:
        return name.strip()
    keep = [segments[0]] + [seg for seg in segments[1:] if _STRENGTH.search(seg) and len(seg.split()) <= 4]
    return re.sub(r"\s+", " ", _PAREN.sub(" ", " ".join(keep))).strip()


def _tokens(text: str) -> list[str]:
    t = text.lower()
    t = re.sub(r"['’]", "", t)  # women's -> womens
    t = re.sub(r"(\d),(?=\d{3}\b)", r"\1", t)  # 1,000 -> 1000
    # Split "200mg" and "b12" so they match names written as "200 MG" and "B-12"
    t = re.sub(r"(\d)([a-z])", r"\1 \2", t)
    t = re.sub(r"([a-z])(\d)", r"\1 \2", t)
    return re.findall(r"[a-z0-9]+(?:\.[0-9]+)?", t)


def _clean_query(text: str) -> str:
    return " ".join(w for w in _tokens(text) if w not in _FILLER)


class Catalog:
    def __init__(self, products: list[Product]):
        self.products = products
        self.by_id = {p.product_id: p for p in products}
        self._keys = [self._key(p) for p in products]
        self._brand_tokens = [[t for t in _tokens(p.brand or "") if t not in _NAME_STOP] for p in products]
        names = [self._short_tokens(p, b) for p, b in zip(products, self._brand_tokens)]
        # Rare words identify a product more than common ones ("ubiquinol" versus "organic")
        df: dict[str, int] = {}
        for tokens, brand in zip(names, self._brand_tokens):
            for t in set(tokens) | set(brand):
                df[t] = df.get(t, 0) + 1
        n = max(len(products), 1)
        self._idf = {t: math.log(1 + n / c) for t, c in df.items()}
        # Numbers carry the strength (5 MG versus 3 MG), so they always weigh the most
        self._number_weight = max(self._idf.values(), default=1.0)
        self._name_tokens = [self._required(t, b, df) for t, b in zip(names, self._brand_tokens)]
        self._known_tokens = [set(t) | set(b) for t, b in zip(names, self._brand_tokens)]

    @staticmethod
    def _short_tokens(product: Product, brand_tokens: list[str]) -> list[str]:
        name = product.short_name or short_name(product.name)
        tokens = [t for t in _tokens(_SIZE.sub(" ", name)) if t not in _NAME_STOP]
        # A name that starts with the brand is matched on the rest; the brand only adds a bonus
        if brand_tokens and tokens[: len(brand_tokens)] == brand_tokens and len(tokens) > len(brand_tokens):
            tokens = tokens[len(brand_tokens) :]
        return tokens

    @staticmethod
    def _required(tokens: list[str], brand_tokens: list[str], df: dict[str, int]) -> list[str]:
        # A one word name that is common ("Test", "Longevity") needs the brand too; a unique one ("Candidase") does not
        if len(tokens) == 1 and not (df.get(tokens[0], 0) == 1 and len(tokens[0]) >= 6):
            return tokens + [t for t in brand_tokens if t not in tokens]
        return tokens

    def _weight(self, token: str) -> float:
        return self._number_weight if token[0].isdigit() else self._idf.get(token, 1.0)

    @staticmethod
    def _key(product: Product) -> str:
        brand = product.brand or ""
        name = product.short_name or short_name(product.name)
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

        # Coverage uses every word of the query; filler words only leave the precision part
        query_tokens = set(_tokens(query))
        known = [t for t in set(cleaned.split()) if t in self._idf]
        scored = {i: self._score(query_tokens, known, i) for i in range(len(self.products))}
        ranked = sorted(scored.items(), key=lambda kv: kv[1], reverse=True)[:limit]
        # Shown scores are capped at 100; the margin uses the raw score so a named brand still breaks a tie
        candidates = [
            ProductCandidate(
                product_id=self.products[i].product_id,
                name=self._keys[i],
                score=round(min(score, 100.0), 1),
            )
            for i, score in ranked
        ]
        if not candidates or ranked[0][1] < min_score:
            return MatchResult(candidates=candidates)
        if len(ranked) > 1 and ranked[0][1] - ranked[1][1] < min_margin:
            return MatchResult(candidates=candidates, ambiguous=True)
        return MatchResult(best=candidates[0], candidates=candidates)

    def _score(self, query_tokens: set[str], known: list[str], index: int) -> float:
        """80 points for the weighted share of the short product name found in the query (small
        typos allowed), 20 for the share of the query's catalog words that the product explains,
        and 5 when the brand is named.

        A product counts only when nearly all of its name is mentioned, so "melatonin" alone
        does not pick one melatonin product, and "5 MG" versus "3 MG" separates two products.
        The precision part breaks ties between "Nattokinase 100 MG" and "Nattokinase Plus 100 MG".
        """
        name_tokens = self._name_tokens[index]
        if not name_tokens:
            return 0.0
        total = matched = 0.0
        for token in name_tokens:
            weight = self._weight(token)
            total += weight
            if token in query_tokens:
                matched += weight
            elif len(token) >= 5 and any(len(q) >= 4 and fuzz.ratio(token, q) >= 88 for q in query_tokens):
                matched += weight
        coverage = matched / total
        product_words = self._known_tokens[index]
        known_weight = sum(self._weight(t) for t in known)
        precision = sum(self._weight(t) for t in known if t in product_words) / known_weight if known_weight else 0.0
        score = 80.0 * coverage + 20.0 * precision
        brand = self._brand_tokens[index]
        if brand and all(t in query_tokens for t in brand):
            score += 5.0
        return score


@lru_cache(maxsize=1)
def get_catalog() -> Catalog:
    return Catalog.load()
