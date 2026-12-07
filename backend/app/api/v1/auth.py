"""JWT authentication endpoints for simulated MediSync RBAC demo users."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_app_settings, get_db, require_authenticated_user
from app.core.auth import AuthenticatedActor, create_access_token, verify_password
from app.core.config import Settings
from app.models.user import User
from app.schemas.auth import CurrentUserResponse, LoginRequest, TokenResponse, TokenType, UserRole

router = APIRouter(prefix="/auth", tags=["authentication"])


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
    user = db.execute(select(User).where(User.username == payload.username)).scalar_one_or_none()
    if (
        user is None
        or not user.is_active
        or not verify_password(payload.password, user.password_hash)
    ):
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
