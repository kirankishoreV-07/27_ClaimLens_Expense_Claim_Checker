"""API smoke tests (FastAPI TestClient). Uses the regex extractor so no LLM is needed."""

import pytest
from fastapi.testclient import TestClient

from claimlens import db
from claimlens.api.main import app
from claimlens.config import get_settings

client = TestClient(app)
needs_db = pytest.mark.skipif(not db.ping(), reason="PostgreSQL not reachable")

BILL = """Test Smoke Kitchen
Bill No: SMOKE-1
Date: 02/03/2027
Veg Thali 1      300.00
GRAND TOTAL      Rs. 300.00"""


@pytest.fixture(autouse=True)
def regex_only(monkeypatch):
    monkeypatch.setattr(get_settings(), "llm_provider", "none")


def test_version_reports_commit_model_and_policy():
    r = client.get("/version")
    assert r.status_code == 200
    assert {"commit_sha", "model", "policy_version", "engine_version"} <= r.json().keys()


@needs_db
def test_health_ok():
    assert client.get("/health").json()["status"] == "ok"


@needs_db
def test_submit_get_and_audit_roundtrip():
    emp = client.get("/samples?limit=1").json()[0]["form"]["employee_id"]
    body = {
        "claim_id": "TEST-API-1",
        "employee_id": emp,
        "trip_purpose": "smoke",
        "trip_start": "2027-03-01",
        "trip_end": "2027-03-04",
        "submitted_on": "2027-03-06",
        "amount_claimed": 300,
        "bill_text": BILL,
    }
    try:
        r = client.post("/claims", json=body)
        assert r.status_code == 200, r.text
        out = r.json()
        assert out["decision"] in ("approve", "reject") and out["rule_id"].startswith("R")
        got = client.get("/claims/TEST-API-1").json()
        assert got["decisions"][0]["rule_id"] == out["rule_id"]
        assert got["audit"][0]["event"] == "decided"
    finally:
        with db.connection() as conn:
            conn.execute("DELETE FROM claims WHERE claim_id = 'TEST-API-1'")


def test_invalid_input_is_422_not_500():
    assert client.post("/claims", json={"claim_id": "x"}).status_code == 422
    bad = {
        "claim_id": "TEST-API-2",
        "employee_id": "not-an-id",
        "trip_purpose": "x",
        "trip_start": "2027-03-01",
        "trip_end": "2027-03-04",
        "submitted_on": "2027-03-06",
        "amount_claimed": -5,
        "bill_text": BILL,
    }
    assert client.post("/claims", json=bad).status_code == 422


@needs_db
def test_unknown_claim_404_and_policy_search():
    assert client.get("/claims/NOPE-404").status_code == 404
    hits = client.get("/policy/search", params={"q": "alcohol"}).json()
    assert hits and hits[0]["rule_id"] == "R3.2"


def test_ui_served():
    r = client.get("/")
    assert r.status_code == 200 and "ClaimLens" in r.text


@needs_db
def test_demo_scenarios_and_metrics():
    sc = client.get("/demo/scenarios").json()
    assert len(sc) == 11 and all(s["claim_id"].startswith("CLM-26-") for s in sc)
    m = client.get("/metrics").json()
    assert m["test"]["claimlens"]["n"] == 37
    assert "llm_live" in client.get("/version").json()


def test_git_sha_prefers_render_commit_over_placeholder(monkeypatch):
    from claimlens import config

    monkeypatch.setenv("GIT_SHA", "unknown")
    monkeypatch.setenv("RENDER_GIT_COMMIT", "abc1234")
    config.get_settings.cache_clear()
    config.git_sha.cache_clear()
    try:
        assert config.git_sha() == "abc1234"
    finally:
        config.get_settings.cache_clear()
        config.git_sha.cache_clear()
