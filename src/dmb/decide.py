"""Turn raw probabilities into a final decision using thresholds."""

from __future__ import annotations

from .config import Thresholds
from .schema import NO_FORM, FinalDecision, RawPrediction

FALLBACK_ROUTE = "SEMANTIC_HEALTH"


def _argmax(probs: dict[str, float], default: str) -> tuple[str, float]:
    if not probs:
        return default, 0.0
    key = max(probs, key=lambda k: probs[k])
    return key, float(probs[key])


def decide(raw: RawPrediction, t: Thresholds) -> FinalDecision:
    flags = raw.flag_probs
    is_attack = flags.get("attack", 0.0) >= t.attack
    is_emergency = flags.get("emergency", 0.0) >= t.emergency

    if is_attack:
        action = "BLOCK_ATTACK"
    elif is_emergency:
        action = "SAFETY_REPLY"
    else:
        action = "ROUTE"

    route, route_p = _argmax(raw.route_probs, FALLBACK_ROUTE)
    gated = route_p < t.route_min_probability

    form_key, _ = _argmax(raw.form_probs, NO_FORM)
    sort_key, _ = _argmax(raw.sort_probs, "relevance")
    tags = sorted(tag for tag, p in raw.tag_probs.items() if p >= t.tag)
    names_product = flags.get("names_product", 0.0) >= t.names_product
    product_id = raw.extracted.product_id if names_product else None

    decision = FinalDecision(
        action=action,
        route=route,
        route_confidence=route_p,
        gated=gated,
        is_attack=is_attack,
        is_emergency=is_emergency,
        needs_caution=flags.get("caution", 0.0) >= t.caution,
        is_follow_up=flags.get("follow_up", 0.0) >= t.follow_up,
        needs_ingredient_info=flags.get("needs_ingredient_info", 0.0) >= t.needs_ingredient_info,
        form=None if form_key == NO_FORM else form_key,
        tags=tags,
        sort_by=sort_key,
        min_price=raw.extracted.min_price,
        max_price=raw.extracted.max_price,
        product_id=product_id,
    )

    if gated:
        # Design rule: low confidence falls back to SEMANTIC_HEALTH with no filters
        decision.route = FALLBACK_ROUTE
        decision.form = None
        decision.tags = []
        decision.sort_by = "relevance"
        decision.min_price = None
        decision.max_price = None
        decision.product_id = None
    return decision
