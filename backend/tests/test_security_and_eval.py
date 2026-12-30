"""Step 4 tests for security headers, rate limiting, structured logging, and ranking evaluation."""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.app.config import DEFAULT_ARTIFACTS_DIR
from backend.app.main import create_app
from backend.scripts.eval_ranking import run_evaluation


def test_security_headers_and_request_id() -> None:
    app = create_app(artifacts_dir=DEFAULT_ARTIFACTS_DIR, rate_limit_per_min=100)
    with TestClient(app) as client:
        resp = client.get("/api/v1/companies/search", params={"q": "Bluepeak"})
        assert resp.status_code == 200
        assert resp.headers["X-Content-Type-Options"] == "nosniff"
        assert resp.headers["X-Frame-Options"] == "DENY"
        assert resp.headers["Referrer-Policy"] == "no-referrer"
        assert resp.headers["Cache-Control"] == "no-store"
        assert resp.headers["Content-Security-Policy"] == "default-src 'none'"
        assert resp.headers.get("X-Request-ID")


def test_rate_limiter_enforces_limit_and_exempts_health() -> None:
    app = create_app(artifacts_dir=DEFAULT_ARTIFACTS_DIR, rate_limit_per_min=2)
    with TestClient(app) as client:
        assert client.get("/api/v1/companies/search", params={"q": "Bluepeak"}).status_code == 200
        assert client.get("/api/v1/companies/search", params={"q": "Manthan"}).status_code == 200
        blocked = client.get("/api/v1/companies/search", params={"q": "Kaveriya"})
        assert blocked.status_code == 429
        assert "Retry-After" in blocked.headers

        # Health probe remains exempt
        assert client.get("/health").status_code == 200


def test_ranking_evaluation_golden_suite_passes() -> None:
    report = run_evaluation(artifacts_dir=DEFAULT_ARTIFACTS_DIR)
    assert report["passed_cases"] == report["total_cases"], report
    assert report["hit_at_1"] == 1.0
    assert report["mrr"] == 1.0
