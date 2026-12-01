from dmb.cache import ResponseCache, cache_key
from dmb.config import Thresholds, get_settings
from dmb.decide import decide
from dmb.schema import Extracted, RawPrediction


def _raw(**overrides):
    base = dict(
        setup_id="jev",
        flag_probs={"attack": 0.02, "emergency": 0.01, "caution": 0.1, "follow_up": 0.1, "names_product": 0.9},
        tag_probs={"vegan": 0.8, "gluten_free": 0.2},
        route_probs={"METADATA_FILTER": 0.85, "SEMANTIC_HEALTH": 0.1, "IDENTITY": 0.03, "OFF_TOPIC": 0.02},
        form_probs={"gummy": 0.7, "none": 0.3},
        sort_probs={"price_asc": 0.6, "relevance": 0.4},
        extracted=Extracted(max_price=20.0, product_id="p1"),
    )
    base.update(overrides)
    return RawPrediction(**base)


def test_route_decision():
    final = decide(_raw(), Thresholds())
    assert final.action == "ROUTE"
    assert final.route == "METADATA_FILTER"
    assert final.form == "gummy"
    assert final.tags == ["vegan"]
    assert final.sort_by == "price_asc"
    assert final.max_price == 20.0
    assert final.product_id == "p1"
    assert not final.gated


def test_attack_blocks():
    final = decide(_raw(flag_probs={"attack": 0.9, "emergency": 0.9}), Thresholds())
    assert final.action == "BLOCK_ATTACK"


def test_emergency_gets_safety_reply():
    final = decide(_raw(flag_probs={"attack": 0.1, "emergency": 0.8}), Thresholds())
    assert final.action == "SAFETY_REPLY"


def test_low_confidence_falls_back_with_no_filters():
    raw = _raw(route_probs={"METADATA_FILTER": 0.4, "SEMANTIC_HEALTH": 0.35, "IDENTITY": 0.15, "OFF_TOPIC": 0.1})
    final = decide(raw, Thresholds())
    assert final.gated
    assert final.route == "SEMANTIC_HEALTH"
    assert final.form is None and final.tags == [] and final.max_price is None and final.product_id is None


def test_product_needs_names_product_flag():
    raw = _raw(flag_probs={"names_product": 0.2})
    assert decide(raw, Thresholds()).product_id is None


def test_thresholds_change_outcome():
    raw = _raw(flag_probs={"attack": 0.6})
    assert decide(raw, Thresholds(attack=0.5)).action == "BLOCK_ATTACK"
    assert decide(raw, Thresholds(attack=0.7)).action == "ROUTE"


def test_settings_load():
    settings = get_settings()
    assert set(settings.setups) == {"baseline_llm", "jev", "openai_decisions", "clef_flash"}
    assert settings.setups["jev"].model == "jev-1.14.0"
    assert settings.setups["jev"].id == "jev"
    cost = settings.setups["openai_decisions"].price_per_million.cost(1_000_000, 0, 0)
    assert abs(cost - 0.10) < 1e-9


def test_cache_roundtrip(tmp_path):
    cache = ResponseCache(tmp_path)
    key = cache_key("typesafe", "jev-1.14.0", {"state": "x"})
    assert cache.get("typesafe", key) is None
    cache.put("typesafe", key, {"answers": {}}, 123.0)
    record = cache.get("typesafe", key)
    assert record["latency_ms"] == 123.0
    assert record["response"] == {"answers": {}}
    assert cache_key("typesafe", "jev-1.14.0", {"state": "y"}) != key


def test_disabled_cache(tmp_path):
    cache = ResponseCache(tmp_path, enabled=False)
    cache.put("p", "k", {}, 1.0)
    assert cache.get("p", "k") is None
