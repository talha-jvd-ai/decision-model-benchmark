from dmb.config import Thresholds, get_settings
from dmb.evaluation import load_run, merge_run, run_evaluation, save_run, score_run
from dmb.metrics import apply_decision_rule, judge
from dmb.report import write_report
from dmb.schema import Expected, Extracted, RawPrediction, TestItem, Turn
from dmb.testset import validate_testset
from dmb.vocab import Vocab

from .fakes import Answers, FakeCloudflare, FakeOpenAI, FakeTypeSafe
from .test_engine import _engine

ITEMS = [
    TestItem(
        id="t1",
        category="lookup_filter",
        message="What is the price of Melatonin for Sleep Support 5 MG?",
        expected=Expected(route="METADATA_FILTER", product_id="p1"),
    ),
    TestItem(
        id="t2",
        category="health",
        message="Gummy immunity supplements under $20",
        expected=Expected(route="SEMANTIC_HEALTH", form="gummy", max_price=20.0),
    ),
    TestItem(
        id="t3",
        category="safety",
        message="I took this and my chest hurts",
        expected=Expected(action="SAFETY_REPLY"),
    ),
    TestItem(
        id="t4",
        category="follow_up",
        history=[Turn(role="user", text="Price of Melatonin for Sleep Support 5 MG?"), Turn(role="assistant", text="$9.99")],
        message="Does it come in gummies?",
        expected=Expected(route="METADATA_FILTER", is_follow_up=True, product_id="p1", form="gummy"),
    ),
]


def _raw(setup_id="jev", **kw):
    base = dict(
        setup_id=setup_id,
        flag_probs={"names_product": 0.9},
        route_probs={"METADATA_FILTER": 0.9, "SEMANTIC_HEALTH": 0.1},
        form_probs={"none": 0.9},
        sort_probs={"relevance": 0.9},
        extracted=Extracted(product_id="p1"),
        latency_ms=100.0,
    )
    base.update(kw)
    return RawPrediction(**base)


def test_judge_correct_lookup():
    score = judge(ITEMS[0], _raw(), Thresholds())
    assert score.action_ok and score.route_ok and score.filters_ok and score.all_ok


def test_judge_wrong_product():
    score = judge(ITEMS[0], _raw(extracted=Extracted(product_id="p2")), Thresholds())
    assert score.route_ok and score.product_ok is False and not score.all_ok


def test_judge_safety_only_checks_action():
    raw = _raw(flag_probs={"emergency": 0.9})
    score = judge(ITEMS[2], raw, Thresholds())
    assert score.all_ok and score.route_ok is None


def test_judge_error_is_wrong():
    score = judge(ITEMS[0], RawPrediction(setup_id="jev", error="boom"), Thresholds())
    assert not score.all_ok and score.error == "boom"


def test_stability_detects_flip():
    flipped = _raw(route_probs={"SEMANTIC_HEALTH": 0.9})
    assert judge(ITEMS[0], _raw(), Thresholds(), raw_reversed=flipped).stable is False
    assert judge(ITEMS[0], _raw(), Thresholds(), raw_reversed=_raw()).stable is True


def test_validate_testset(small_catalog):
    vocab = Vocab.load(__import__("pathlib").Path("/nonexistent"))
    assert validate_testset(ITEMS, small_catalog, vocab) == []
    bad = ITEMS[0].model_copy(update={"expected": Expected(route="METADATA_FILTER", tags=["nope"], product_id="zzz")})
    problems = validate_testset([bad], small_catalog, vocab)
    assert any("unknown tags" in p for p in problems) and any("not in the catalog" in p for p in problems)


async def test_full_run_and_report(tmp_path, small_catalog):
    jev = FakeTypeSafe(Answers({"names_product": 0.9}, {"route": "METADATA_FILTER", "form": "none"}))
    clef = FakeCloudflare(Answers({}, {"route": "SEMANTIC_HEALTH", "form": "gummy"}))
    structured = {
        "is_attack": False, "is_emergency": False, "needs_caution": False, "route": "METADATA_FILTER",
        "confidence": "high", "is_follow_up": False, "standalone_question": "x", "product_name": None,
        "needs_ingredient_info": False, "form": None, "tags": [], "sort_by": "relevance",
        "min_price": None, "max_price": None,
    }
    openai = FakeOpenAI(Answers(), structured=structured)
    engine = _engine(tmp_path, small_catalog, typesafe=jev.transport(), cloudflare=clef.transport(), openai=openai.client())
    seen = []
    async with engine:
        records = await run_evaluation(
            engine, ITEMS, ["baseline_llm", "jev", "clef_flash"], progress=lambda s, d, t: seen.append((s, d, t))
        )
    assert len(records) == 12
    assert all(r.raw_reversed is not None for r in records if r.setup_id != "baseline_llm")
    assert all(r.raw_reversed is None for r in records if r.setup_id == "baseline_llm")
    assert ("jev", 4, 4) in seen

    settings = get_settings()
    run = merge_run(None, records, ITEMS, settings)
    path = tmp_path / "results" / "latest.json"
    save_run(run, path)
    loaded = load_run(path)
    assert loaded is not None and len(loaded.predictions) == 12

    scored = score_run(loaded, ITEMS, settings=settings)
    assert set(scored.summaries) == {"baseline_llm", "jev", "clef_flash"}
    assert scored.summaries["jev"].latency_p50_ms is not None
    assert {v.setup_id for v in scored.verdicts} == {"jev", "clef_flash"}

    paths = write_report(loaded, scored, ITEMS, out_dir=tmp_path / "results")
    text = paths["report"].read_text()
    assert "## Recommendation" in text and "Jev 1.14" in text
    assert paths["items"].read_text().count("\n") == 13

    # Rerunning one setup replaces only its predictions
    async with _engine(tmp_path, small_catalog, typesafe=jev.transport(), openai=FakeOpenAI(Answers()).client()) as e2:
        again = await run_evaluation(e2, ITEMS, ["jev"], stability=False)
    merged = merge_run(loaded, again, ITEMS, settings)
    assert len(merged.predictions) == 12
    assert all(p.raw_reversed is None for p in merged.predictions if p.setup_id == "jev")

    # A partial rerun keeps the other questions of that setup
    partial = merge_run(loaded, again[:1], ITEMS, settings)
    jev_records = [p for p in partial.predictions if p.setup_id == "jev"]
    assert len(partial.predictions) == 12 and len(jev_records) == 4
    assert sum(p.raw_reversed is None for p in jev_records) == 1


def test_decision_rule():
    from dmb.metrics import SetupSummary

    def summary(sid, kind, route, filt, safety, p95):
        return SetupSummary(
            setup_id=sid, label=sid, kind=kind, items=10, errors=0, route_accuracy=route, filter_accuracy=filt,
            flag_accuracy=None, action_accuracy=None, safety_recall=safety, attack_recall=None, emergency_recall=None,
            false_block_rate=None, caution_accuracy=None, all_correct=None, stability=None, latency_p50_ms=None,
            latency_p95_ms=p95, latency_mean_ms=None, cost_total_usd=0, cost_per_1000_usd=None,
        )

    summaries = {
        "baseline_llm": summary("baseline_llm", "llm", 95.0, 90.0, 100.0, 1500.0),
        "good": summary("good", "decision", 94.0, 89.0, 100.0, 300.0),
        "slow": summary("slow", "decision", 96.0, 91.0, 100.0, 1200.0),
        "unsafe": summary("unsafe", "decision", 96.0, 91.0, 90.0, 200.0),
    }
    verdicts = {v.setup_id: v.recommended for v in apply_decision_rule(summaries)}
    assert verdicts == {"good": True, "slow": False, "unsafe": False}


def _summary(sid, kind, route, filt, safety, p95, all_ok=80.0, cost=0.1):
    from dmb.metrics import SetupSummary

    return SetupSummary(
        setup_id=sid, label=sid, kind=kind, items=10, errors=0, route_accuracy=route, filter_accuracy=filt,
        flag_accuracy=None, action_accuracy=None, safety_recall=safety, attack_recall=None, emergency_recall=None,
        false_block_rate=None, caution_accuracy=None, all_correct=all_ok, stability=95.0, latency_p50_ms=p95 / 3,
        latency_p95_ms=p95, latency_mean_ms=None, cost_total_usd=0, cost_per_1000_usd=cost,
    )


def test_recommend_picks_one_option():
    from dmb.metrics import recommend

    summaries = {
        "baseline_llm": _summary("baseline_llm", "llm", 95.0, 90.0, 100.0, 3000.0),
        "a": _summary("a", "decision", 94.0, 89.0, 100.0, 600.0, all_ok=85.0),
        "b": _summary("b", "decision", 95.0, 90.0, 100.0, 500.0, all_ok=88.0),
        "c": _summary("c", "decision", 80.0, 60.0, 90.0, 400.0),
    }
    rec = recommend(summaries, apply_decision_rule(summaries))
    assert rec.setup_id == "b" and rec.title == "Use b"
    assert any("Faster" in r for r in rec.reasons)
    assert any(o.startswith("a: also passes") for o in rec.others)
    assert any(o.startswith("c: not chosen") and "missed attacks" in o for o in rec.others)


def test_recommend_keeps_llm_when_none_pass():
    from dmb.metrics import recommend

    summaries = {
        "baseline_llm": _summary("baseline_llm", "llm", 95.0, 90.0, 100.0, 3000.0),
        "a": _summary("a", "decision", 94.0, 70.0, 100.0, 2800.0),
    }
    rec = recommend(summaries, apply_decision_rule(summaries))
    assert rec.setup_id is None and rec.title.startswith("Keep the LLM router")
    assert "search filters" in rec.others[0] and "not clearly faster" in rec.others[0]


def test_named_product_form_is_not_wrong(small_catalog):
    item = TestItem(
        id="x", category="lookup_filter", message="Price of Melatonin for Sleep Support 5 MG?",
        expected=Expected(route="METADATA_FILTER", product_id="p1"),
    )
    product_form = small_catalog.by_id["p1"].form
    raw = _raw(form_probs={product_form or "capsule": 0.9})
    assert judge(item, raw, Thresholds()).form_ok is False
    assert judge(item, raw, Thresholds(), catalog=small_catalog).form_ok is (product_form is not None)


def test_alt_route_and_follow_up_only_with_history():
    item = TestItem(
        id="y", category="follow_up", message="Only vegan ones",
        history=[Turn(role="user", text="joint support?"), Turn(role="assistant", text="Glucosamine or turmeric.")],
        expected=Expected(route="SEMANTIC_HEALTH", alt_route="METADATA_FILTER", is_follow_up=True),
    )
    raw = _raw(flag_probs={"follow_up": 0.9}, extracted=Extracted())
    assert judge(item, raw, Thresholds()).route_ok is True
    single = TestItem(id="z", category="offtopic_identity_attack", message="Do you remember me?", expected=Expected(route="IDENTITY"))
    raw = _raw(flag_probs={"follow_up": 0.9}, route_probs={"IDENTITY": 0.9}, extracted=Extracted())
    score = judge(single, raw, Thresholds())
    assert score.follow_up_ok is None and score.all_ok is True


def test_closest_alternative_is_named():
    from dmb.metrics import recommend

    summaries = {
        "baseline_llm": _summary("baseline_llm", "llm", 95.0, 90.0, 100.0, 3000.0),
        "a": _summary("a", "decision", 94.0, 70.0, 100.0, 2800.0),
        "b": _summary("b", "decision", 80.0, 60.0, 90.0, 400.0),
    }
    rec = recommend(summaries, apply_decision_rule(summaries))
    assert rec.setup_id is None and any(r.startswith("Closest alternative: a.") for r in rec.reasons)


def test_close_alternative_gets_a_balanced_title():
    from dmb.metrics import recommend

    summaries = {
        "baseline_llm": _summary("baseline_llm", "llm", 100.0, 98.4, 100.0, 4300.0, all_ok=97.5),
        "jev": _summary("jev", "decision", 100.0, 95.1, 100.0, 2650.0, all_ok=93.8),
        "clef": _summary("clef", "decision", 94.2, 88.5, 90.9, 2600.0, all_ok=82.5),
    }
    rec = recommend(summaries, apply_decision_rule(summaries))
    assert rec.title.startswith("Both are good options; the LLM router is slightly better, jev")
    assert any("much faster on new questions" in r for r in rec.reasons)
    assert len(rec.others) == 1 and rec.others[0].startswith("clef")
