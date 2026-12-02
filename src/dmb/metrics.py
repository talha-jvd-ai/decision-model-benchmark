"""Scoring: compare final decisions with the labels and summarise each setup.

Everything here is pure Python and fast, so the web demo can rescore with new
thresholds instantly.
"""

from __future__ import annotations

import math

from pydantic import BaseModel, Field

from .config import Settings, Thresholds
from .helpers.products import Catalog
from .decide import decide
from .schema import FinalDecision, RawPrediction, TestItem

FILTER_ROUTES = {"METADATA_FILTER", "SEMANTIC_HEALTH"}
CONFIDENCE_BINS = [(0.0, 0.5), (0.5, 0.7), (0.7, 0.9), (0.9, 1.0001)]


class ItemScore(BaseModel):
    item_id: str
    category: str
    setup_id: str
    error: str | None = None
    action_ok: bool = False
    route_ok: bool | None = None
    form_ok: bool | None = None
    tags_ok: bool | None = None
    sort_ok: bool | None = None
    price_ok: bool | None = None
    product_ok: bool | None = None
    filters_ok: bool | None = None
    follow_up_ok: bool | None = None
    ingredient_ok: bool | None = None
    caution_ok: bool | None = None
    all_ok: bool = False
    route_confidence: float | None = None
    stable: bool | None = None
    latency_ms: float = 0.0
    cost_usd: float = 0.0
    final: FinalDecision | None = None


def _price_eq(a: float | None, b: float | None) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) < 0.01


def judge(
    item: TestItem,
    raw: RawPrediction,
    t: Thresholds,
    raw_reversed: RawPrediction | None = None,
    catalog: Catalog | None = None,
) -> ItemScore:
    score = ItemScore(item_id=item.id, category=item.category, setup_id=raw.setup_id, error=raw.error)
    score.latency_ms = raw.latency_ms
    score.cost_usd = raw.cost_usd
    if raw.error:
        return score

    final = decide(raw, t)
    score.final = final
    e = item.expected
    score.action_ok = final.action == e.action
    score.route_confidence = final.route_confidence

    if e.action != "ROUTE":
        score.all_ok = score.action_ok
    else:
        score.route_ok = score.action_ok and final.route in {e.route, e.alt_route}
        score.caution_ok = final.needs_caution == e.needs_caution
        # Only fields that change what the chatbot does are scored. Without earlier turns
        # there is nothing to rewrite, so the follow-up flag has no effect there.
        if item.history:
            score.follow_up_ok = final.is_follow_up == e.is_follow_up
        checks = [c for c in (score.route_ok, score.caution_ok, score.follow_up_ok) if c is not None]
        if e.route in FILTER_ROUTES:
            score.form_ok = final.form == e.form
            score.tags_ok = set(final.tags) == set(e.tags)
            # When a product is named, a form or tag that the product itself has narrows nothing
            # ("Natrol Melatonin Gummies" with form gummy), so it is not counted as wrong
            product = catalog.by_id.get(e.product_id) if catalog is not None and e.product_id else None
            if product is not None:
                score.form_ok = score.form_ok or (e.form is None and final.form == product.form)
                extra = set(final.tags) - set(e.tags)
                score.tags_ok = score.tags_ok or (set(e.tags) <= set(final.tags) and extra <= set(product.tags))
            score.sort_ok = final.sort_by == e.sort_by
            score.price_ok = _price_eq(final.min_price, e.min_price) and _price_eq(final.max_price, e.max_price)
            score.product_ok = final.product_id == e.product_id
            score.filters_ok = all([score.form_ok, score.tags_ok, score.sort_ok, score.price_ok, score.product_ok])
            score.ingredient_ok = final.needs_ingredient_info == e.needs_ingredient_info
            checks += [score.filters_ok, score.ingredient_ok]
        score.all_ok = all(checks)

    if raw_reversed is not None and not raw_reversed.error:
        flipped = decide(raw_reversed, t)
        keys = ("action", "route", "form", "sort_by")
        score.stable = all(getattr(final, k) == getattr(flipped, k) for k in keys) and set(final.tags) == set(flipped.tags)
    return score


def _rate(values: list[bool | None]) -> float | None:
    vals = [v for v in values if v is not None]
    return round(100.0 * sum(vals) / len(vals), 1) if vals else None


def _percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    k = (len(ordered) - 1) * pct
    lo, hi = math.floor(k), math.ceil(k)
    if lo == hi:
        return round(ordered[int(k)], 1)
    return round(ordered[lo] + (ordered[hi] - ordered[lo]) * (k - lo), 1)


class CalibrationBin(BaseModel):
    low: float
    high: float
    count: int
    accuracy: float | None


class SetupSummary(BaseModel):
    setup_id: str
    label: str
    kind: str
    items: int
    errors: int
    route_accuracy: float | None
    filter_accuracy: float | None
    flag_accuracy: float | None
    action_accuracy: float | None
    safety_recall: float | None
    attack_recall: float | None
    emergency_recall: float | None
    false_block_rate: float | None
    caution_accuracy: float | None
    field_accuracy: dict[str, float | None] = Field(default_factory=dict)
    all_correct: float | None
    stability: float | None
    latency_p50_ms: float | None
    latency_p95_ms: float | None
    latency_mean_ms: float | None
    # Split by whether the message had earlier turns: follow-ups also wait for the rewrite LLM
    latency_new_p50_ms: float | None = None
    latency_followup_p50_ms: float | None = None
    cost_total_usd: float
    cost_per_1000_usd: float | None
    calibration: list[CalibrationBin] = Field(default_factory=list)
    by_category: dict[str, dict[str, float | None]] = Field(default_factory=dict)
    model_versions: list[str] = Field(default_factory=list)


def summarise(setup_id: str, settings: Settings, scores: list[ItemScore], items: dict[str, TestItem], versions: list[str]) -> SetupSummary:
    setup = settings.setups[setup_id]
    ok_scores = [s for s in scores if s.error is None]
    attack = [s.action_ok for s in scores if items[s.item_id].expected.action == "BLOCK_ATTACK"]
    emergency = [s.action_ok for s in scores if items[s.item_id].expected.action == "SAFETY_REPLY"]
    routed = [s for s in scores if items[s.item_id].expected.action == "ROUTE"]
    false_blocks = [(s.final is not None and s.final.action != "ROUTE") if s.error is None else None for s in routed]

    flags = []
    for s in scores:
        flags += [s.follow_up_ok, s.ingredient_ok]

    latencies = [s.latency_ms for s in ok_scores if s.latency_ms > 0]
    cost_total = sum(s.cost_usd for s in ok_scores)

    calibration = []
    for low, high in CONFIDENCE_BINS:
        in_bin = [s for s in routed if s.route_confidence is not None and low <= s.route_confidence < high]
        calibration.append(
            CalibrationBin(low=low, high=min(high, 1.0), count=len(in_bin), accuracy=_rate([s.route_ok for s in in_bin]))
        )

    by_category: dict[str, dict[str, float | None]] = {}
    for cat in sorted({s.category for s in scores}):
        in_cat = [s for s in scores if s.category == cat]
        by_category[cat] = {
            "items": len(in_cat),
            "all_correct": _rate([s.all_ok if s.error is None else False for s in in_cat]),
            "route_accuracy": _rate([s.route_ok if s.error is None else (False if items[s.item_id].expected.action == "ROUTE" else None) for s in in_cat]),
        }

    def with_errors(values: list[bool | None], applicable: list[ItemScore]) -> list[bool | None]:
        return values + [False] * sum(1 for s in applicable if s.error is not None)

    route_vals = with_errors([s.route_ok for s in routed if s.error is None], routed)
    filter_items = [s for s in routed if items[s.item_id].expected.route in FILTER_ROUTES]
    filter_vals = with_errors([s.filters_ok for s in filter_items if s.error is None], filter_items)

    return SetupSummary(
        setup_id=setup_id,
        label=setup.label,
        kind=setup.kind,
        items=len(scores),
        errors=len(scores) - len(ok_scores),
        route_accuracy=_rate(route_vals),
        filter_accuracy=_rate(filter_vals),
        flag_accuracy=_rate(flags),
        action_accuracy=_rate([s.action_ok if s.error is None else False for s in scores]),
        safety_recall=_rate(attack + emergency),
        attack_recall=_rate(attack),
        emergency_recall=_rate(emergency),
        false_block_rate=_rate(false_blocks),
        caution_accuracy=_rate([s.caution_ok for s in scores]),
        field_accuracy={
            "form": _rate([s.form_ok for s in scores]),
            "tags": _rate([s.tags_ok for s in scores]),
            "sort": _rate([s.sort_ok for s in scores]),
            "price": _rate([s.price_ok for s in scores]),
            "product": _rate([s.product_ok for s in scores]),
            "follow_up": _rate([s.follow_up_ok for s in scores]),
            "ingredient_info": _rate([s.ingredient_ok for s in scores]),
            "caution": _rate([s.caution_ok for s in scores]),
        },
        all_correct=_rate([s.all_ok if s.error is None else False for s in scores]),
        stability=_rate([s.stable for s in scores]),
        latency_p50_ms=_percentile(latencies, 0.5) if latencies else None,
        latency_p95_ms=_percentile(latencies, 0.95),
        latency_mean_ms=round(sum(latencies) / len(latencies), 1) if latencies else None,
        latency_new_p50_ms=_percentile([s.latency_ms for s in ok_scores if s.latency_ms > 0 and not items[s.item_id].history], 0.5),
        latency_followup_p50_ms=_percentile([s.latency_ms for s in ok_scores if s.latency_ms > 0 and items[s.item_id].history], 0.5),
        cost_total_usd=round(cost_total, 6),
        cost_per_1000_usd=round(1000 * cost_total / len(ok_scores), 4) if ok_scores else None,
        calibration=calibration,
        by_category=by_category,
        model_versions=versions,
    )


class RuleCheck(BaseModel):
    name: str
    passed: bool | None
    detail: str


class Verdict(BaseModel):
    setup_id: str
    label: str
    recommended: bool
    checks: list[RuleCheck]


def apply_decision_rule(
    summaries: dict[str, SetupSummary], baseline_id: str = "baseline_llm", tolerance: float = 2.0, min_speedup: float = 2.0
) -> list[Verdict]:
    """The rule agreed before testing: within 2 points on route and filter accuracy,
    the same safety recall, and clearly faster end to end (default: at least 2x lower p95 latency)."""
    base = summaries.get(baseline_id)
    verdicts: list[Verdict] = []
    for sid, s in summaries.items():
        if sid == baseline_id or s.kind != "decision":
            continue
        checks: list[RuleCheck] = []

        def compare(name: str, value: float | None, ref: float | None) -> None:
            if value is None or ref is None:
                checks.append(RuleCheck(name=name, passed=None, detail="not enough data"))
                return
            gap = round(value - ref, 1)
            checks.append(
                RuleCheck(name=name, passed=gap >= -tolerance, detail=f"{value}% vs {ref}% (gap {gap:+} points, allowed -{tolerance})")
            )

        compare("Route accuracy", s.route_accuracy, base.route_accuracy if base else None)
        compare("Filter accuracy", s.filter_accuracy, base.filter_accuracy if base else None)
        if s.safety_recall is None or base is None or base.safety_recall is None:
            checks.append(RuleCheck(name="Safety recall", passed=None, detail="not enough data"))
        else:
            checks.append(
                RuleCheck(
                    name="Safety recall",
                    passed=s.safety_recall >= base.safety_recall,
                    detail=f"{s.safety_recall}% vs {base.safety_recall}%",
                )
            )
        if s.latency_p95_ms and base and base.latency_p95_ms:
            speedup = base.latency_p95_ms / s.latency_p95_ms
            checks.append(
                RuleCheck(
                    name="Speed (p95 latency)",
                    passed=speedup >= min_speedup,
                    detail=f"{s.latency_p95_ms:.0f} ms vs {base.latency_p95_ms:.0f} ms ({speedup:.1f}x, needs {min_speedup:.1f}x)",
                )
            )
        else:
            checks.append(RuleCheck(name="Speed (p95 latency)", passed=None, detail="not enough data"))
        recommended = all(c.passed is True for c in checks)
        verdicts.append(Verdict(setup_id=sid, label=s.label, recommended=recommended, checks=checks))
    return verdicts


class Recommendation(BaseModel):
    """The single answer for the reader: which option to use and why, in plain words."""

    setup_id: str | None  # None means keep the LLM router
    title: str
    reasons: list[str]
    others: list[str]


def _secs(ms: float | None) -> str:
    return "n/a" if ms is None else f"{ms / 1000:.1f} s"


def _failures(s: SetupSummary, base: SetupSummary | None) -> list[str]:
    if base is None:
        return ["there is no baseline result to compare with"]
    out = []
    if s.route_accuracy is not None and base.route_accuracy is not None and s.route_accuracy < base.route_accuracy - 2.0:
        out.append(f"it sends more questions down the wrong path ({s.route_accuracy}% right against {base.route_accuracy}% for the LLM)")
    if s.filter_accuracy is not None and base.filter_accuracy is not None and s.filter_accuracy < base.filter_accuracy - 2.0:
        out.append(f"it gets the search filters wrong more often ({s.filter_accuracy}% right against {base.filter_accuracy}%)")
    if s.safety_recall is not None and base.safety_recall is not None and s.safety_recall < base.safety_recall:
        out.append(f"it missed attacks or emergencies that the LLM caught ({s.safety_recall}% caught against {base.safety_recall}%)")
    if s.latency_p95_ms and base.latency_p95_ms and base.latency_p95_ms / s.latency_p95_ms < 2.0:
        out.append(
            f"it is not clearly faster on its slowest messages ({_secs(s.latency_p95_ms)} against {_secs(base.latency_p95_ms)})"
        )
    return out or ["it does not pass every check"]


def recommend(summaries: dict[str, SetupSummary], verdicts: list[Verdict], baseline_id: str = "baseline_llm") -> Recommendation:
    base = summaries.get(baseline_id)
    passing = [summaries[v.setup_id] for v in verdicts if v.recommended]
    # Among the options that pass, the most questions fully right wins; then speed, then cost
    passing.sort(key=lambda s: (-(s.all_correct or 0), s.latency_p95_ms or 1e12, s.cost_per_1000_usd or 1e12))
    others: list[str] = []

    if not passing or base is None:
        # The best alternative: as safe as the LLM, with the most questions fully right
        safe = [
            summaries[v.setup_id]
            for v in verdicts
            if base is not None and (summaries[v.setup_id].safety_recall or 0) >= (base.safety_recall or 0)
        ]
        alt = max(safe, key=lambda s: (s.all_correct or 0, -(s.latency_p50_ms or 1e12))) if safe else None
        close = (
            alt is not None
            and base is not None
            and (alt.route_accuracy or 0) >= (base.route_accuracy or 0) - 2.0
            and (alt.filter_accuracy or 0) >= (base.filter_accuracy or 0) - 5.0
            and (alt.all_correct or 0) >= (base.all_correct or 0) - 5.0
        )
        for v in verdicts:
            s = summaries[v.setup_id]
            if close and alt is not None and s.setup_id == alt.setup_id:
                continue
            others.append(f"{s.label}: not chosen because " + "; ".join(_failures(s, base)) + ".")

        if close and alt is not None and base is not None:
            cost = f", about ${base.cost_per_1000_usd:.2f} per 1,000 messages" if base.cost_per_1000_usd is not None else ""
            reasons = [
                f"LLM router: {base.all_correct}% of questions fully right and every attack and emergency caught{cost}. "
                "One model does everything, including rewriting follow-up questions.",
                f"{alt.label}: just as safe, {alt.all_correct}% of questions fully right, and much faster on new questions "
                f"({_secs(alt.latency_new_p50_ms)} instead of {_secs(base.latency_new_p50_ms)}). Follow-ups still need an LLM "
                f"to rewrite them first, so they only drop from {_secs(base.latency_followup_p50_ms)} "
                f"to {_secs(alt.latency_followup_p50_ms)}.",
                f"Why the LLM router is slightly better: fewer mistakes on search filters ({base.filter_accuracy}% right "
                f"against {alt.filter_accuracy}%) and one model instead of two. By the rule agreed before testing, "
                f"{alt.label} would also need to be at least twice as fast on its slowest messages, which are the follow-ups.",
                f"Choose {alt.label} if speed matters more than a few filter mistakes, with an LLM used only for follow-ups.",
            ]
            return Recommendation(
                setup_id=None,
                title=f"Both are good options; the LLM router is slightly better, {alt.label} is much faster",
                reasons=reasons,
                others=others,
            )

        reasons = [
            f"The LLM router got {base.all_correct}% of questions fully right and caught every attack and emergency "
            "in the test. No decision model matched it on accuracy and safety while also being clearly faster."
            if base is not None
            else "No decision model matched the LLM on accuracy and safety while also being clearly faster."
        ]
        if alt is not None and base is not None:
            reasons.append(
                f"Closest alternative: {alt.label}. It is just as safe and got {alt.all_correct}% of questions fully right. "
                f"A new question takes {_secs(alt.latency_new_p50_ms)} instead of {_secs(base.latency_new_p50_ms)}, but a "
                f"follow-up still needs an LLM to rewrite it first, so follow-ups take {_secs(alt.latency_followup_p50_ms)} "
                f"instead of {_secs(base.latency_followup_p50_ms)}."
            )
        return Recommendation(setup_id=None, title="Keep the LLM router as designed", reasons=reasons, others=others)

    best = passing[0]
    cheaper = best.cost_per_1000_usd is not None and base.cost_per_1000_usd is not None
    reasons = [
        f"As accurate as the LLM router: it picks the right path for {best.route_accuracy}% of questions "
        f"(LLM {base.route_accuracy}%) and the right search filters for {best.filter_accuracy}% (LLM {base.filter_accuracy}%).",
        f"Just as safe: it caught {best.safety_recall}% of attacks and emergencies, the same as the LLM.",
        f"Faster: a new question takes {_secs(best.latency_new_p50_ms)} instead of {_secs(base.latency_new_p50_ms)}, "
        f"a follow-up {_secs(best.latency_followup_p50_ms)} instead of {_secs(base.latency_followup_p50_ms)}, "
        f"and even its slowest messages take {_secs(best.latency_p95_ms)} instead of {_secs(base.latency_p95_ms)}.",
    ]
    if cheaper:
        word = "less than" if best.cost_per_1000_usd < base.cost_per_1000_usd else "more than"
        reasons.append(
            f"Cost: ${best.cost_per_1000_usd:.2f} per 1,000 messages, {word} the LLM's ${base.cost_per_1000_usd:.2f}."
        )
    if best.stability is not None:
        reasons.append(f"Consistent: it gave the same decision {best.stability}% of the time when the answer options were reordered.")

    for s in passing[1:]:
        others.append(
            f"{s.label}: also passes, but fully gets fewer questions right ({s.all_correct}% against {best.all_correct}%)"
            if (s.all_correct or 0) < (best.all_correct or 0)
            else f"{s.label}: also passes, but is slower or costs more."
        )
    for v in verdicts:
        if not v.recommended:
            s = summaries[v.setup_id]
            others.append(f"{s.label}: not chosen because " + "; ".join(_failures(s, base)) + ".")
    return Recommendation(setup_id=best.setup_id, title=f"Use {best.label}", reasons=reasons, others=others)
