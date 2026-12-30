"""FastAPI endpoint tests covering health, readiness, filters, search, and edge-case contracts."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.app.config import DEFAULT_ARTIFACTS_DIR
from backend.app.main import create_app


@pytest.fixture(scope="module")
def client() -> TestClient:
    app = create_app(artifacts_dir=DEFAULT_ARTIFACTS_DIR)
    with TestClient(app) as test_client:
        yield test_client


def test_health_and_ready_endpoints(client: TestClient) -> None:
    r_health = client.get("/health")
    assert r_health.status_code == 200
    assert r_health.json() == {"status": "ok"}

    r_ready = client.get("/ready")
    assert r_ready.status_code == 200
    body = r_ready.json()
    assert body["status"] == "ok"
    assert body["row_count"] == 600
    assert body["trigram_tokenizer"] is True


def test_filters_endpoint(client: TestClient) -> None:
    resp = client.get("/api/v1/companies/filters")
    assert resp.status_code == 200
    body = resp.json()
    assert "Active" in body["statuses"]
    assert "Strike Off" in body["statuses"]
    assert len(body["states"]) == 10
    assert body["states"] == sorted(body["states"])


def test_empty_and_invalid_character_inputs(client: TestClient) -> None:
    r_empty = client.get("/api/v1/companies/search", params={"q": "   "})
    assert r_empty.status_code == 200
    b_empty = r_empty.json()
    assert b_empty["query_state"] == "empty"
    assert b_empty["ui_guidance"]["examples"]

    r_sym = client.get("/api/v1/companies/search", params={"q": "!@#$%^&*"})
    assert r_sym.status_code == 200
    assert r_sym.json()["query_state"] == "invalid_characters"


def test_long_input_is_accepted_and_truncated_dp5(client: TestClient) -> None:
    long_query = "Bluepeak Infra India Limited " + "address details here " * 10
    resp = client.get("/api/v1/companies/search", params={"q": long_query})
    assert resp.status_code == 200
    body = resp.json()
    assert body["query_state"] == "truncated"
    assert body["truncated"] is True
    assert body["original_query"] == long_query
    assert len(body["executed_query"]) <= body["max_length"]
    assert body["ui_guidance"] is not None


def test_search_cin_exact_and_typo_verification_dp6(client: TestClient) -> None:
    r_exact = client.get("/api/v1/companies/search", params={"q": "U63241UP2023PTC100000"})
    assert r_exact.status_code == 200
    exact_item = r_exact.json()["results"][0]
    assert exact_item["is_verified_identity"] is True
    assert exact_item["similarity_score"] == 1.0

    r_typo = client.get("/api/v1/companies/search", params={"q": "U63241UP2023PTC100009"})
    assert r_typo.status_code == 200
    body = r_typo.json()
    assert body["original_query"] == "U63241UP2023PTC100009"
    typo_item = body["results"][0]
    assert typo_item["is_verified_identity"] is False
    assert "Typo" in typo_item["match_badge"]


def test_search_with_filters_and_invalid_status(client: TestClient) -> None:
    resp = client.get(
        "/api/v1/companies/search",
        params={"q": "Bluepeak", "status": "Active", "state": "MH", "debug": "true"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["filters_applied"] == {"status": ["Active"], "state": ["Maharashtra"]}
    assert body["results"]
    for item in body["results"]:
        assert item["status"] == "Active"
        assert item["state"] == "Maharashtra"
        assert item["score_breakdown"]

    r_bad = client.get(
        "/api/v1/companies/search",
        params={"q": "Bluepeak", "status": "NotARealStatus"},
    )
    assert r_bad.status_code == 400


def test_no_results_gibberish_query(client: TestClient) -> None:
    resp = client.get("/api/v1/companies/search", params={"q": "zxqwertyplmkjhgf"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["query_state"] in ("no_results", "low_confidence_suggestions")
    assert body["results"] == []
    assert body["ui_guidance"] is not None
