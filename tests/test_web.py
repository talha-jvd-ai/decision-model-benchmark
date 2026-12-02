import pytest
from fastapi.testclient import TestClient

from dmb.cache import ResponseCache
from dmb.config import Secrets, get_settings
from dmb.engine import Engine
from dmb.evaluation import PredictionRecord, merge_run
from dmb.schema import CallMeta, RawPrediction
from dmb.vocab import Vocab
from dmb.web import app as web_app

from .fakes import Answers, FakeCloudflare, FakeOpenAI, FakeTypeSafe
from .test_evaluation import ITEMS

SECRETS = Secrets(
    typesafe_api_key="ts-test-key",
    openai_api_key="sk-test",
    cloudflare_account_id="acct123",
    cloudflare_api_token="cf-test",
    app_password="open sesame",
    session_secret="x" * 40,
    live_calls_per_day=6,
)


@pytest.fixture
def client(tmp_path, small_catalog, monkeypatch):
    jev = FakeTypeSafe(Answers({"names_product": 0.9}, {"route": "METADATA_FILTER", "form": "none"}))
    clef = FakeCloudflare(Answers({"emergency": 0.95}, {"route": "SEMANTIC_HEALTH"}))
    openai = FakeOpenAI(Answers({}, {"route": "SEMANTIC_HEALTH", "form": "gummy"}))

    def factory():
        return Engine(
            settings=get_settings(),
            secrets=SECRETS,
            catalog=small_catalog,
            vocab=Vocab.load(tmp_path / "missing.json"),
            cache=ResponseCache(tmp_path / "cache"),
            transports={"typesafe": jev.transport(), "cloudflare": clef.transport(), "openai": openai.client()},
        )

    preds = [
        PredictionRecord(
            setup_id="jev",
            item_id=item.id,
            raw=RawPrediction(
                setup_id="jev",
                flag_probs={"names_product": 0.9},
                route_probs={"METADATA_FILTER": 0.8, "SEMANTIC_HEALTH": 0.2},
                form_probs={"none": 0.9},
                sort_probs={"relevance": 0.9},
                latency_ms=120.0,
                calls=[CallMeta(provider="typesafe", model="jev-1.14.0", latency_ms=120.0)],
            ),
        )
        for item in ITEMS
    ]
    run = merge_run(None, preds, ITEMS, get_settings())
    monkeypatch.setattr(web_app, "load_testset", lambda: list(ITEMS))
    monkeypatch.setattr(web_app, "load_run", lambda: run)

    app = web_app.create_app(settings=get_settings(), secrets=SECRETS, engine_factory=factory, static_dir=None)
    with TestClient(app) as c:
        yield c


def _login(client):
    r = client.post("/api/login", json={"password": "open sesame"})
    assert r.status_code == 200


def test_health_and_login_required(client):
    assert client.get("/healthz").json() == {"ok": True}
    assert client.get("/api/status").status_code == 401
    assert client.get("/api/me").json()["authenticated"] is False


def test_wrong_password_then_lockout(client):
    for _ in range(5):
        assert client.post("/api/login", json={"password": "nope"}).status_code == 401
    assert client.post("/api/login", json={"password": "open sesame"}).status_code == 429


def test_status_after_login(client):
    _login(client)
    body = client.get("/api/status").json()
    assert [s["id"] for s in body["setups"]] == list(get_settings().setups)
    assert all(s["ready"] for s in body["setups"])
    assert body["testset_size"] == 4 and body["catalog_size"] == 5
    assert body["options"]["routes"][0]["value"] == "METADATA_FILTER"
    assert body["live_calls"]["remaining"] == 6
    client.post("/api/logout")
    assert client.get("/api/status").status_code == 401


def test_ask_counts_live_calls_and_uses_cache(client):
    _login(client)
    body = {"message": "How much is the Melatonin for Sleep Support 5 MG?", "setups": ["jev", "clef_flash"]}
    first = client.post("/api/ask", json=body).json()
    assert {r["setup_id"] for r in first["results"]} == {"jev", "clef_flash"}
    jev = next(r for r in first["results"] if r["setup_id"] == "jev")
    assert jev["final"]["route"] == "METADATA_FILTER" and jev["final"]["product_id"] == "p1"
    clef = next(r for r in first["results"] if r["setup_id"] == "clef_flash")
    assert clef["final"]["action"] == "SAFETY_REPLY"
    assert first["live_calls"]["used"] == 2

    second = client.post("/api/ask", json=body).json()
    assert all(r["from_cache"] for r in second["results"])
    assert second["live_calls"]["used"] == 2

    # Stricter thresholds change the decision without new calls
    strict = client.post("/api/ask", json={**body, "thresholds": {"emergency": 0.99}}).json()
    clef = next(r for r in strict["results"] if r["setup_id"] == "clef_flash")
    assert clef["final"]["action"] == "ROUTE"


def test_daily_cap(client):
    _login(client)
    for i in range(3):
        r = client.post("/api/ask", json={"message": f"question {i}", "setups": ["jev", "clef_flash"], "fresh": True})
        assert r.status_code == 200
    r = client.post("/api/ask", json={"message": "one more", "setups": ["jev"]})
    assert r.status_code == 429


def test_ask_validation(client):
    _login(client)
    assert client.post("/api/ask", json={"message": ""}).status_code == 422
    assert client.post("/api/ask", json={"message": "hi", "setups": ["nope"]}).status_code == 400


def test_results_and_rescore(client):
    _login(client)
    body = client.get("/api/results").json()
    assert body["available"] and "jev" in body["summaries"]
    assert len(body["items"]) == 4
    gated = client.post("/api/results/score", json={"thresholds": {"route_min_probability": 0.95}}).json()
    assert gated["thresholds"]["route_min_probability"] == 0.95
    assert gated["summaries"]["jev"]["route_accuracy"] != body["summaries"]["jev"]["route_accuracy"]

    detail = client.get("/api/results/item/t1").json()
    assert detail["item"]["id"] == "t1" and detail["results"][0]["setup_id"] == "jev"


def test_run_item_and_tools(client):
    _login(client)
    saved = client.post("/api/testset/t1/run", json={"setups": ["jev"]}).json()
    assert saved["results"][0]["from_cache"] is True and saved["live_calls"]["used"] == 0
    r = client.post("/api/testset/t1/run", json={"setups": ["jev"], "fresh": True}).json()
    assert r["results"][0]["score"]["all_ok"] is True
    assert client.post("/api/testset/zzz/run", json={}).status_code == 404
    assert client.get("/api/tools/price", params={"text": "under $25"}).json()["max_price"] == 25.0
    match = client.get("/api/tools/match", params={"text": "Melatonin for Sleep Support 5 MG"}).json()
    assert match["best"]["product_id"] == "p1"


def test_test_questions_use_saved_results(client):
    _login(client)
    body = {"message": "what is the price of Melatonin for Sleep Support 5 MG?", "setups": ["jev", "clef_flash"]}
    r = client.post("/api/ask", json=body).json()
    jev = next(x for x in r["results"] if x["setup_id"] == "jev")
    clef = next(x for x in r["results"] if x["setup_id"] == "clef_flash")
    assert jev["from_cache"] is True and jev["raw"]["latency_ms"] == 120.0
    assert clef["from_cache"] is False
    assert r["live_calls"]["used"] == 1
    fresh = client.post("/api/ask", json={**body, "setups": ["jev"], "fresh": True}).json()
    assert fresh["results"][0]["from_cache"] is False and fresh["live_calls"]["used"] == 2
