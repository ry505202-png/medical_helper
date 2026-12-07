"""JWT authentication endpoints for simulated MediSync RBAC demo users."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import get_app_settings, get_db, require_authenticated_user
from app.core.auth import AuthenticatedActor, create_access_token, verify_password
from app.core.config import Settings
from app.models.user import User
from app.schemas.auth import (
    CurrentUserResponse,
    DemoSessionRequest,
    LoginRequest,
    TokenResponse,
    TokenType,
    UserRole,
)

router = APIRouter(prefix="/auth", tags=["authentication"])
logger = logging.getLogger(__name__)


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Authenticate a simulated demo user and issue a short-lived JWT",
)
def login_for_access_token(
    payload: LoginRequest,
    db: Session = Depends(get_db),  # noqa: B008
    settings: Settings = Depends(get_app_settings),  # noqa: B008
) -> TokenResponse:
    """Verify username and Argon2id password hash and issue an HS256 JWT."""
    try:
        user = db.execute(
            select(User).where(User.username == payload.username)
        ).scalar_one_or_none()
        password_valid = (
            user is not None
            and user.is_active
            and verify_password(payload.password, user.password_hash)
        )
    except (SQLAlchemyError, ValueError) as exc:
        logger.warning(
            "Authentication check failed for username=%s: %s",
            payload.username,
            type(exc).__name__,
        )
        password_valid = False
        user = None

    if not password_valid or user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )

    role = UserRole(user.role)
    token, expires_in = create_access_token(user.username, role, settings)
    return TokenResponse(
        access_token=token,
        token_type=TokenType.BEARER,
        expires_in_seconds=expires_in,
        username=user.username,
        role=role,
        simulated_data_only=True,
    )


@router.post(
    "/demo-session",
    response_model=TokenResponse,
    summary="Issue a simulated demo JWT for the requested role when demo mode is enabled",
)
def create_demo_session(
    payload: DemoSessionRequest,
    settings: Settings = Depends(get_app_settings),  # noqa: B008
) -> TokenResponse:
    """Issue a short-lived JWT for a simulated demo role when MEDISYNC_DEMO_MODE=true."""
    if not settings.demo_mode:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Demo mode is disabled.",
        )

    username = f"demo_{payload.role.value}"
    try:
        token, expires_in = create_access_token(username, payload.role, settings)
    except Exception as exc:
        logger.warning("Demo session creation failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Demo session service unavailable.",
        ) from exc
    return TokenResponse(
        access_token=token,
        token_type=TokenType.BEARER,
        expires_in_seconds=expires_in,
        username=username,
        role=payload.role,
        simulated_data_only=True,
    )


@router.get(
    "/me",
    response_model=CurrentUserResponse,
    summary="Return the currently authenticated user profile",
)
def read_current_user(
    actor: Annotated[AuthenticatedActor, Depends(require_authenticated_user)],
    db: Session = Depends(get_db),  # noqa: B008
) -> CurrentUserResponse:
    """Return profile details for the authenticated JWT subject."""
    user = db.execute(select(User).where(User.username == actor.username)).scalar_one_or_none()
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials could not be validated.",
        )
    return CurrentUserResponse(
        username=user.username,
        full_name=user.full_name,
        role=UserRole(user.role),
        simulated_data_only=True,
    )
