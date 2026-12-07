"""Tests for JWT login endpoint behavior (success, wrong password, missing user, JWT secret)."""

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings


def test_login_success_demo_approver(client: TestClient, test_settings: Settings) -> None:
    """Valid seeded demo_approver credentials return 200 and a bearer token."""
    demo_password = (
        test_settings.demo_password.get_secret_value()
        if test_settings.demo_password is not None
        else "MediSyncDemo!2026"
    )
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "demo_approver", "password": demo_password},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["username"] == "demo_approver"
    assert body["role"] == "APPROVER"
    assert body["token_type"] == "bearer"  # noqa: S105
    assert body["access_token"]


def test_login_wrong_password_returns_401(client: TestClient) -> None:
    """Wrong password returns 401 Unauthorized, never 500."""
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "demo_approver", "password": "WrongPassword!99"},
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid username or password."


def test_login_missing_user_returns_401(client: TestClient) -> None:
    """Unknown username returns 401 Unauthorized, never 500."""
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "nonexistent_user", "password": "MediSyncDemo!2026"},
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid username or password."


def test_missing_jwt_secret_handling() -> None:
    """Placeholder/missing JWT secret falls back safely in dev and fails in production."""
    dev_settings = Settings(
        environment="development",
        jwt_secret_key="replace-with-key",  # noqa: S106
    )
    assert len(dev_settings.jwt_secret_key.get_secret_value()) >= 16

    with pytest.raises(ValueError, match="MEDISYNC_JWT_SECRET_KEY"):
        Settings(
            environment="production",
            jwt_secret_key="replace-with-key",  # noqa: S106
        )
