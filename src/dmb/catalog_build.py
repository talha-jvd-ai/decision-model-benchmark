"""Build the slim catalog index and tag list from the raw catalog export.

Input: the raw JSON list (data/catalog/raw/*.json, kept local).
Output: data/catalog/products.json and data/catalog/vocab.json (committed).
Run with: dmb build-catalog
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from .config import CATALOG_DIR, CATALOG_INDEX, VOCAB_FILE
from .helpers.products import Product, short_name
from .vocab import Tag, tag_key

RAW_DIR = CATALOG_DIR / "raw"

# Catalog form names mapped to the router's ten forms
FORM_MAP = {
    "capsules": "capsule",
    "vegetarian capsules": "capsule",
    "vegan capsules": "capsule",
    "tablet(s)": "tablet",
    "vegan tablets": "tablet",
    "vegetarian tablets": "tablet",
    "caplets": "tablet",
    "quick dissolving tabs": "tablet",
    "softgels": "softgel",
    "vegetarian softgel(s)": "softgel",
    "gummies": "gummy",
    "chewable tablets": "chewable",
    "soft chews": "chewable",
    "chews": "chewable",
    "lozenges": "lozenge",
    "powder": "powder",
    "stick(s)": "powder",
    "packet(s)": "powder",
    "granules": "powder",
    "liquid": "liquid",
    "oil": "liquid",
    "syrup": "liquid",
    "cream": "topical",
}

# Labels that mean the same thing to a shopper are merged, so the router never has to pick between twins
TAG_ALIASES = {"Milk Free": "Dairy Free", "Kosher Pareve": "Kosher"}

# A tag becomes a router question only when enough products carry it to make the filter useful
MIN_TAG_COUNT = 20


def _tags(item: dict) -> list[str]:
    info = item.get("productInfo") or {}
    spec = item.get("specifications") or {}
    labels = set(info.get("dietaryBadges") or []) | set(spec.get("allergenClaims") or []) | set(spec.get("specialtyDiets") or [])
    return sorted({TAG_ALIASES.get(label, label) for label in labels})


def _category(item: dict) -> str | None:
    path = [p for p in item.get("breadcrumbPath") or [] if p and p != "Home"]
    return path[-1] if path else item.get("categoryPath")


def find_raw_file() -> Path:
    files = sorted(RAW_DIR.glob("*.json"))
    if not files:
        raise SystemExit(f"Put the raw catalog JSON in {RAW_DIR}/ first.")
    return files[0]


def build(raw_path: Path) -> tuple[list[Product], list[Tag], dict]:
    items = json.loads(raw_path.read_text(encoding="utf-8"))
    if not isinstance(items, list):
        raise SystemExit("Expected the catalog file to be a JSON list of products.")

    label_counts = Counter(label for item in items for label in _tags(item))
    tags = [
        Tag(key=tag_key(label), label=label, count=count)
        for label, count in label_counts.most_common()
        if count >= MIN_TAG_COUNT
    ]
    kept = {t.label for t in tags}

    products: list[Product] = []
    unmapped_forms: Counter[str] = Counter()
    for item in items:
        raw_form = ((item.get("specifications") or {}).get("productForm") or "").strip()
        form = FORM_MAP.get(raw_form.lower(), "other" if raw_form else None)
        if form == "other":
            unmapped_forms[raw_form] += 1
        products.append(
            Product(
                product_id=item["productId"],
                name=item["productName"].strip(),
                short_name=short_name(item["productName"]),
                brand=(item.get("brandName") or "").strip() or None,
                form=form,
                price=item.get("currentPrice"),
                rating=item.get("averageRating"),
                in_stock=(item.get("stockStatus") == "In Stock") if item.get("stockStatus") else None,
                tags=[tag_key(label) for label in _tags(item) if label in kept],
                category=_category(item),
            )
        )
    report = {
        "products": len(products),
        "tags_kept": len(tags),
        "tags_dropped": {label: c for label, c in label_counts.items() if label not in kept},
        "forms": dict(Counter(p.form for p in products)),
        "forms_mapped_to_other": dict(unmapped_forms),
    }
    return products, tags, report


def write(products: list[Product], tags: list[Tag]) -> None:
    CATALOG_INDEX.parent.mkdir(parents=True, exist_ok=True)
    CATALOG_INDEX.write_text(
        json.dumps([p.model_dump(exclude_none=True) for p in products], indent=1, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    VOCAB_FILE.write_text(
        json.dumps({"tags": [t.model_dump() for t in tags]}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
