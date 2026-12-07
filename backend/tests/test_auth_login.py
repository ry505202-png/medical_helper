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
            demo_mode=False,
            jwt_secret_key="replace-with-key",  # noqa: S106
        )


def test_demo_session_roles_and_escalation_blocked(
    client: TestClient, test_settings: Settings
) -> None:
    """Demo session issues role-scoped JWTs when enabled and blocks invalid/extra fields."""
    test_settings.demo_mode = True
    for role in ("viewer", "pharmacist", "approver"):
        resp = client.post("/api/v1/auth/demo-session", json={"role": role})
        assert resp.status_code == 200
        body = resp.json()
        assert body["role"] == role
        assert body["username"] == f"demo_{role}"
        assert body["access_token"]

    bad_role = client.post("/api/v1/auth/demo-session", json={"role": "admin"})
    assert bad_role.status_code == 422

    extra_field = client.post(
        "/api/v1/auth/demo-session",
        json={"role": "viewer", "is_admin": True},
    )
    assert extra_field.status_code == 422


def test_demo_session_returns_404_when_disabled(
    client: TestClient, test_settings: Settings
) -> None:
    """Demo session endpoint returns 404 when MEDISYNC_DEMO_MODE is false."""
    test_settings.demo_mode = False
    resp = client.post("/api/v1/auth/demo-session", json={"role": "approver"})
    assert resp.status_code == 404


def test_demo_viewer_cannot_approve_and_approver_writes_audit_log(
    client: TestClient, test_settings: Settings
) -> None:
    """Viewer is forbidden from approving; approver approval writes an audit log."""
    test_settings.demo_mode = True
    viewer_token = client.post("/api/v1/auth/demo-session", json={"role": "viewer"}).json()[
        "access_token"
    ]
    approver_token = client.post("/api/v1/auth/demo-session", json={"role": "approver"}).json()[
        "access_token"
    ]

    proposals_resp = client.get(
        "/api/v1/redistribution/proposals",
        headers={"Authorization": f"Bearer {approver_token}"},
    )
    assert proposals_resp.status_code == 200
    pending = [p for p in proposals_resp.json()["items"] if p["status"] == "PENDING"]
    if not pending:
        return
    transfer_id = pending[0]["id"]

    denied = client.post(
        f"/api/v1/redistribution/{transfer_id}/decision",
        headers={"Authorization": f"Bearer {viewer_token}"},
        json={"decision": "APPROVE", "note": "Attempted by viewer"},
    )
    assert denied.status_code == 403

    approved = client.post(
        f"/api/v1/redistribution/{transfer_id}/decision",
        headers={"Authorization": f"Bearer {approver_token}"},
        json={"decision": "APPROVE", "note": "Approved by demo_approver"},
    )
    assert approved.status_code == 200

    audit_resp = client.get(
        "/api/v1/audit-logs",
        headers={"Authorization": f"Bearer {approver_token}"},
    )
    assert audit_resp.status_code == 200
    assert any(
        entry["transfer_id"] == transfer_id and entry["actor_role"] == "approver"
        for entry in audit_resp.json()["items"]
    )


def test_expired_token_rejected() -> None:
    """Expired JWT tokens are rejected by decode_access_token."""
    from datetime import UTC, datetime, timedelta

    import jwt

    from app.core.auth import AuthenticationError, decode_access_token

    settings = Settings(environment="development", demo_mode=True)
    expired_payload = {
        "sub": "demo_approver",
        "role": "approver",
        "iat": int((datetime.now(UTC) - timedelta(hours=2)).timestamp()),
        "exp": int((datetime.now(UTC) - timedelta(hours=1)).timestamp()),
    }
    token = jwt.encode(
        expired_payload,
        settings.jwt_secret_key.get_secret_value(),
        algorithm="HS256",
    )
    with pytest.raises(AuthenticationError):
        decode_access_token(token, settings)
