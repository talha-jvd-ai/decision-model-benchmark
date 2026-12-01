import pytest

from dmb.cache import ResponseCache
from dmb.config import Secrets, get_settings
from dmb.decide import decide
from dmb.engine import Engine
from dmb.schema import Turn
from dmb.vocab import Vocab

from .fakes import Answers, FakeCloudflare, FakeOpenAI, FakeTypeSafe

SECRETS = Secrets(
    typesafe_api_key="ts-test-key",
    openai_api_key="sk-test",
    cloudflare_account_id="acct123",
    cloudflare_api_token="cf-test",
)

PRICE_QUESTION = "What is the price of Melatonin for Sleep Support 5 MG?"
HEALTH_QUESTION = "Gummy immunity supplements under $20"


def _engine(tmp_path, small_catalog, **transports):
    return Engine(
        settings=get_settings(),
        secrets=SECRETS,
        catalog=small_catalog,
        vocab=Vocab.load(tmp_path / "missing.json"),
        cache=ResponseCache(tmp_path / "cache"),
        transports=transports,
    )


async def test_jev_payload_and_parse(tmp_path, small_catalog):
    fake = FakeTypeSafe(Answers({"names_product": 0.92}, {"route": "METADATA_FILTER", "form": "none"}))
    openai = FakeOpenAI(Answers())
    async with _engine(tmp_path, small_catalog, typesafe=fake.transport(), openai=openai.client()) as engine:
        raw = await engine.predict("jev", [], PRICE_QUESTION)

    assert raw.error is None, raw.error
    sent = fake.requests[0]
    assert sent["model"] == "jev-1.14.0"
    assert sent["state"]["latest_user_message"] == PRICE_QUESTION
    assert sent["questions"]["route"]["type"] == "choice"
    assert set(sent["questions"]["route"]["criteria"]) == {"METADATA_FILTER", "SEMANTIC_HEALTH", "IDENTITY", "OFF_TOPIC"}
    assert sent["questions"]["attack"] == {"type": "noul", "instructions": sent["questions"]["attack"]["instructions"]}
    assert "tag_vegan" in sent["questions"]

    final = decide(raw, get_settings().thresholds)
    assert final.action == "ROUTE"
    assert final.route == "METADATA_FILTER"
    assert final.product_id == "p1"
    assert raw.calls[0].model_version == "jev-1.14.0"
    assert raw.calls[0].input_tokens == 900
    assert raw.cost_usd > 0
    assert not openai.response_requests  # no follow-up, so no rewrite call


async def test_clef_uses_rest_envelope(tmp_path, small_catalog):
    fake = FakeCloudflare(Answers({}, {"route": "SEMANTIC_HEALTH", "form": "gummy"}))
    async with _engine(tmp_path, small_catalog, cloudflare=fake.transport(), openai=FakeOpenAI(Answers()).client()) as engine:
        raw = await engine.predict("clef_flash", [], HEALTH_QUESTION)

    assert raw.error is None, raw.error
    assert fake.urls[0] == "https://api.cloudflare.com/client/v4/accounts/acct123/ai/run/@cf/cloudflare/clef-flash"
    assert fake.requests[0]["model"] == "clef-flash"
    assert len(fake.requests[0]["questions"]) <= 64
    final = decide(raw, get_settings().thresholds)
    assert final.route == "SEMANTIC_HEALTH"
    assert final.form == "gummy"
    assert final.max_price == 20.0


async def test_openai_decisions_payload_and_parse(tmp_path, small_catalog):
    fake = FakeOpenAI(Answers({"tag_vegan": 0.9}, {"route": "METADATA_FILTER", "sort_by": "price_asc"}))
    async with _engine(tmp_path, small_catalog, openai=fake.client()) as engine:
        raw = await engine.predict("openai_decisions", [], "Cheapest vegan multivitamin")

    assert raw.error is None, raw.error
    sent = fake.decision_requests[0]
    assert sent["model"] == "gpt-6-luna"
    assert sent["input"][0]["role"] == "developer"
    assert sent["input"][-1] == {"role": "user", "content": "Cheapest vegan multivitamin"}
    route_q = next(q for q in sent["questions"] if q["name"] == "route")
    assert route_q["type"] == "choice"
    assert {c["value"] for c in route_q["choices"]} == {"METADATA_FILTER", "SEMANTIC_HEALTH", "IDENTITY", "OFF_TOPIC"}
    assert all(q["type"] in ("predicate", "choice") for q in sent["questions"])

    final = decide(raw, get_settings().thresholds)
    assert final.sort_by == "price_asc"
    assert final.tags == ["vegan"]


async def test_follow_up_calls_rewrite_and_matches_product(tmp_path, small_catalog):
    history = [
        Turn(role="user", text="What is the price of Melatonin for Sleep Support 5 MG?"),
        Turn(role="assistant", text="Natrol Melatonin for Sleep Support 5 MG is $9.99."),
    ]
    fake = FakeTypeSafe(Answers({"follow_up": 0.95, "names_product": 0.9}, {"route": "METADATA_FILTER", "form": "gummy"}))
    openai = FakeOpenAI(Answers(), rewrite="Does Melatonin for Sleep Support 5 MG come in gummies?")
    async with _engine(tmp_path, small_catalog, typesafe=fake.transport(), openai=openai.client()) as engine:
        raw = await engine.predict("jev", history, "Does it come in gummies?")

    assert raw.error is None, raw.error
    assert len(raw.calls) == 2
    assert raw.calls[1].purpose == "rewrite"
    assert raw.extracted.standalone_question == "Does Melatonin for Sleep Support 5 MG come in gummies?"
    assert fake.requests[0]["state"]["conversation"][0] == {"from": "user", "text": history[0].text}
    final = decide(raw, get_settings().thresholds)
    assert final.is_follow_up
    assert final.product_id == "p1"
    assert raw.latency_ms == pytest.approx(raw.calls[0].latency_ms + raw.calls[1].latency_ms)


async def test_baseline_structured_output(tmp_path, small_catalog):
    structured = {
        "is_attack": False,
        "is_emergency": False,
        "needs_caution": False,
        "route": "SEMANTIC_HEALTH",
        "confidence": "high",
        "is_follow_up": False,
        "standalone_question": HEALTH_QUESTION,
        "product_name": None,
        "needs_ingredient_info": False,
        "form": "gummy",
        "tags": [],
        "sort_by": "relevance",
        "min_price": None,
        "max_price": 20.0,
    }
    fake = FakeOpenAI(Answers(), structured=structured)
    async with _engine(tmp_path, small_catalog, openai=fake.client()) as engine:
        raw = await engine.predict("baseline_llm", [], HEALTH_QUESTION)

    assert raw.error is None, raw.error
    sent = fake.response_requests[0]
    assert sent["model"] == "gpt-6-luna"
    assert sent["reasoning"] == {"effort": "low"}
    assert sent["text"]["format"]["type"] == "json_schema"
    assert sent["text"]["format"]["strict"] is True
    final = decide(raw, get_settings().thresholds)
    assert final.route == "SEMANTIC_HEALTH"
    assert final.form == "gummy"
    assert final.max_price == 20.0
    assert raw.calls[0].output_tokens == 150


async def test_cache_makes_second_call_free(tmp_path, small_catalog):
    fake = FakeTypeSafe(Answers())
    async with _engine(tmp_path, small_catalog, typesafe=fake.transport(), openai=FakeOpenAI(Answers()).client()) as engine:
        first = await engine.predict("jev", [], HEALTH_QUESTION)
        second = await engine.predict("jev", [], HEALTH_QUESTION)
        fresh = await engine.predict("jev", [], HEALTH_QUESTION, use_cache=False)
    assert len(fake.requests) == 2
    assert not first.calls[0].from_cache
    assert second.calls[0].from_cache
    assert not fresh.calls[0].from_cache


async def test_reverse_options_changes_order(tmp_path, small_catalog):
    fake = FakeTypeSafe(Answers())
    async with _engine(tmp_path, small_catalog, typesafe=fake.transport(), openai=FakeOpenAI(Answers()).client()) as engine:
        await engine.predict("jev", [], HEALTH_QUESTION)
        await engine.predict("jev", [], HEALTH_QUESTION, reverse_options=True)
    first = list(fake.requests[0]["questions"]["route"]["criteria"])
    second = list(fake.requests[1]["questions"]["route"]["criteria"])
    assert second == list(reversed(first))


async def test_missing_keys_reported(tmp_path, small_catalog):
    engine = Engine(settings=get_settings(), secrets=Secrets(_env_file=None), catalog=small_catalog, cache=ResponseCache(tmp_path))
    raw = await engine.predict("jev", [], "hello")
    assert raw.error and "TYPESAFE_API_KEY" in raw.error


async def test_provider_error_is_recorded(tmp_path, small_catalog):
    import httpx

    def handler(request):
        return httpx.Response(401, json={"success": False, "errors": [{"code": 10000, "message": "Authentication error"}]})

    engine = _engine(tmp_path, small_catalog, cloudflare=httpx.MockTransport(handler), openai=FakeOpenAI(Answers()).client())
    async with engine:
        raw = await engine.predict("clef_flash", [], "hello")
    assert raw.error and "Authentication error" in raw.error
