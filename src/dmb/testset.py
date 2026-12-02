"""Load and validate the labelled test set (data/testset/testset.jsonl)."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from .config import TESTSET_FILE
from .helpers.products import Catalog
from .schema import TestItem
from .vocab import Vocab


def load_testset(path: Path = TESTSET_FILE) -> list[TestItem]:
    if not path.is_file():
        return []
    items = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            items.append(TestItem.model_validate(json.loads(line)))
        except Exception as exc:
            raise ValueError(f"{path.name} line {number}: {exc}") from exc
    return items


def validate_testset(items: list[TestItem], catalog: Catalog, vocab: Vocab) -> list[str]:
    """Problems that would make scoring unfair. Empty list means the set is clean."""
    problems: list[str] = []
    ids = Counter(item.id for item in items)
    problems += [f"duplicate id {i}" for i, n in ids.items() if n > 1]
    tag_keys = set(vocab.tag_keys)
    for item in items:
        e = item.expected
        where = f"{item.id}:"
        if e.action == "ROUTE" and e.route is None:
            problems.append(f"{where} action ROUTE needs a route")
        if e.alt_route is not None and (e.alt_route == e.route or e.action != "ROUTE"):
            problems.append(f"{where} alt_route must be a different route on a routed question")
        if e.action != "ROUTE" and e.route is not None:
            problems.append(f"{where} a blocked message should have no route")
        if item.category == "follow_up" and not item.history:
            problems.append(f"{where} follow-up item has no history")
        if e.is_follow_up and not item.history:
            problems.append(f"{where} is_follow_up is true but there is no history")
        unknown = set(e.tags) - tag_keys
        if unknown:
            problems.append(f"{where} unknown tags {sorted(unknown)}")
        if e.product_id and len(catalog) and e.product_id not in catalog.by_id:
            problems.append(f"{where} product_id {e.product_id} is not in the catalog")
        if e.min_price is not None and e.max_price is not None and e.min_price > e.max_price:
            problems.append(f"{where} min_price is above max_price")
    return problems


def category_counts(items: list[TestItem]) -> dict[str, int]:
    return dict(Counter(item.category for item in items))


def helper_warnings(items: list[TestItem], catalog: Catalog) -> list[str]:
    """Labels the shared helpers would miss on the message alone. Not errors: follow-ups are
    matched on the rewritten question, and the baseline LLM reads prices itself."""
    from .config import get_settings
    from .helpers.price import parse_price_range

    pm = get_settings().product_match
    warnings: list[str] = []
    for item in items:
        e = item.expected
        if e.action != "ROUTE" or item.history:
            continue
        price = parse_price_range(item.message)
        if (price.min_price, price.max_price) != (e.min_price, e.max_price):
            warnings.append(f"{item.id}: price reader gives {price.min_price}, {price.max_price}; label {e.min_price}, {e.max_price}")
        if len(catalog):
            match = catalog.match(item.message, pm.min_score, pm.min_margin)
            got = match.best.product_id if match.best else None
            if got != e.product_id:
                warnings.append(f"{item.id}: product matcher gives {got}; label {e.product_id}")
    return warnings
