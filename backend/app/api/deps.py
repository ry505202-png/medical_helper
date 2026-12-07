"""Shared FastAPI dependencies for database sessions, settings, and JWT RBAC."""

from collections.abc import Generator
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.auth import AuthenticatedActor, AuthenticationError, decode_access_token
from app.core.config import Settings
from app.models.user import User
from app.schemas.auth import UserRole

_BEARER_SCHEME = HTTPBearer(auto_error=False)


def get_app_settings(request: Request) -> Settings:
    """Retrieve the Settings instance attached to FastAPI app state."""
    settings: Settings = request.app.state.settings
    return settings


def get_db(request: Request) -> Generator[Session, None, None]:
    """Yield a scoped SQLAlchemy Session from app state session factory."""
    session_factory: sessionmaker[Session] = request.app.state.session_factory
    session = session_factory()
    try:
        yield session
    finally:
        session.close()


def require_authenticated_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_BEARER_SCHEME)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    db: Session = Depends(get_db),  # noqa: B008
) -> AuthenticatedActor:
    """Validate Bearer JWT token and verify the active user record in the database.

    Raises:
        HTTPException: 401 Unauthorized when missing, expired, tampered, or inactive.
    """
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    try:
        actor = decode_access_token(credentials.credentials, settings)
    except AuthenticationError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
        ) from exc

    if settings.demo_mode and actor.username == f"demo_{actor.role.value}":
        return actor

    user = db.execute(select(User).where(User.username == actor.username)).scalar_one_or_none()
    if user is None or not user.is_active or user.role != actor.role.value:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials could not be validated.",
        )

    return actor


def require_approver_identity(
    actor: Annotated[AuthenticatedActor, Depends(require_authenticated_user)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> AuthenticatedActor:
    """Enforce that only authenticated 'approver' accounts can authorize transfers.

    Raises:
        HTTPException: 403 Forbidden if caller role is viewer or pharmacist.
    """
    allowed = {role.strip().upper() for role in settings.approver_roles}
    if actor.role != UserRole.APPROVER or actor.role.value.upper() not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only users with the 'approver' role may perform this action.",
        )
    return actor
