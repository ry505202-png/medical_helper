"""Password hashing (Argon2id) and HS256 JWT token utilities."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from jwt import InvalidTokenError

from app.core.config import Settings
from app.schemas.auth import UserRole

_JWT_ALGORITHM: Final[str] = "HS256"
_PASSWORD_HASHER: Final[PasswordHasher] = PasswordHasher()


class AuthenticationError(ValueError):
    """Raised when credentials or JWT tokens are invalid or expired."""


@dataclass(frozen=True, slots=True)
class AuthenticatedActor:
    """Verified user identity extracted from a signed JWT."""

    username: str
    role: UserRole


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _PASSWORD_HASHER.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored Argon2id hash."""
    try:
        return bool(_PASSWORD_HASHER.verify(password_hash, plain_password))
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def create_access_token(
    username: str,
    role: UserRole,
    settings: Settings,
) -> tuple[str, int]:
    """Mint a signed HS256 JWT with subject, role, issued-at, and expiration claims.

    Args:
        username: Authenticated user handle.
        role: Verified UserRole from the database.
        settings: Active Settings providing signing key and TTL.

    Returns:
        Tuple of (encoded_jwt, expires_in_seconds).
    """
    now = datetime.now(UTC)
    ttl_seconds = settings.jwt_expire_minutes * 60
    payload = {
        "sub": username,
        "role": role.value,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.jwt_expire_minutes)).timestamp()),
    }
    secret = settings.jwt_secret_key.get_secret_value()
    token = jwt.encode(payload, secret, algorithm=_JWT_ALGORITHM)
    return token, ttl_seconds


def decode_access_token(token: str, settings: Settings) -> AuthenticatedActor:
    """Decode and strictly validate an HS256 JWT bearer token.

    Args:
        token: Raw JWT string.
        settings: Active Settings providing verification secret.

    Returns:
        AuthenticatedActor with verified username and UserRole.

    Raises:
        AuthenticationError: If token is expired, malformed, tampered, or has invalid role.
    """
    secret = settings.jwt_secret_key.get_secret_value()
    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=[_JWT_ALGORITHM],
            options={"require": ["sub", "role", "exp", "iat"]},
        )
        subject = str(claims["sub"]).strip()
        role_val = UserRole(str(claims["role"]).strip().lower())
    except (InvalidTokenError, KeyError, ValueError) as exc:
        raise AuthenticationError("Invalid or expired authentication token.") from exc

    if not subject:
        raise AuthenticationError("Invalid token subject.")
    return AuthenticatedActor(username=subject, role=role_val)
