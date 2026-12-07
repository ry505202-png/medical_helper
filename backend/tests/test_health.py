"""Tests for /health and /api/v1/health endpoints, security headers, and rate limits."""

from pathlib import Path

from fastapi.testclient import TestClient
from pytest import MonkeyPatch

from app.core.config import Settings
from app.main import create_app


def test_root_health_returns_ok_and_security_headers(client: TestClient) -> None:
    """Verify /health returns 200 OK, simulated flag, DB ok, and security headers."""
    response = client.get("/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["app_name"] == "MediSync-Test"
    assert payload["environment"] == "test"
    assert payload["database"] == "ok"
    assert payload["simulated_data_only"] is True
    assert "timestamp_utc" in payload

    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "default-src 'none'" in response.headers["content-security-policy"]
    assert "permissions-policy" in response.headers


def test_v1_health_matches_root_health(client: TestClient) -> None:
    """Verify /api/v1/health returns the same readiness structure."""
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["database"] == "ok"


def test_health_degraded_when_database_probe_fails(
    test_settings: Settings,
    monkeypatch: MonkeyPatch,
) -> None:
    """Verify /health reports degraded (503) if database connectivity fails."""
    monkeypatch.setattr("app.api.v1.health.check_db_connection", lambda _db: False)
    app = create_app(settings=test_settings)
    with TestClient(app) as test_client:
        response = test_client.get("/health")

    assert response.status_code == 503
    payload = response.json()
    assert payload["status"] == "degraded"
    assert payload["database"] == "unavailable"


def test_cors_allowlist_permits_configured_origin_and_blocks_unknown(client: TestClient) -> None:
    """Verify explicit CORS allowlist behavior."""
    allowed = client.get("/health", headers={"Origin": "http://localhost:5173"})
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"

    blocked = client.get("/health", headers={"Origin": "https://evil.example.com"})
    assert "access-control-allow-origin" not in blocked.headers


def test_rate_limit_enforced_when_exceeded(tmp_path: Path) -> None:
    """Verify slowapi rate limiting rejects excessive bursts with HTTP 429."""
    limited_settings = Settings(
        database_url=f"sqlite:///{(tmp_path / 'rate.db').as_posix()}",
        rate_limit_default="2/minute",
        cors_origins=["http://localhost:5173"],
    )
    app = create_app(settings=limited_settings)
    with TestClient(app) as test_client:
        assert test_client.get("/health").status_code == 200
        assert test_client.get("/health").status_code == 200
        third = test_client.get("/health")
        assert third.status_code == 429
