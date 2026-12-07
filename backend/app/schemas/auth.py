"""Pydantic schemas for JWT authentication and role-based access control."""

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class UserRole(StrEnum):
    """Authorized RBAC roles in MediSync."""

    VIEWER = "viewer"
    PHARMACIST = "pharmacist"
    APPROVER = "approver"


class TokenType(StrEnum):
    """Supported OAuth2/JWT bearer token types."""

    BEARER = "bearer"


class DemoSessionRequest(BaseModel):
    """Strict demo-session payload accepting only viewer, pharmacist, or approver."""

    model_config = ConfigDict(extra="forbid")

    role: UserRole


class LoginRequest(BaseModel):
    """Strict login payload (extra fields such as client-asserted roles are forbidden)."""

    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(min_length=8, max_length=128)


class TokenResponse(BaseModel):
    """JWT bearer token response returned by POST /api/v1/auth/login."""

    model_config = ConfigDict(extra="forbid")

    access_token: str = Field(min_length=16, max_length=2048)
    token_type: TokenType = TokenType.BEARER
    expires_in_seconds: int = Field(gt=0)
    username: str = Field(min_length=3, max_length=64)
    role: UserRole
    simulated_data_only: Literal[True] = True


class CurrentUserResponse(BaseModel):
    """Authenticated user profile returned by GET /api/v1/auth/me."""

    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=3, max_length=64)
    full_name: str = Field(min_length=1, max_length=120)
    role: UserRole
    simulated_data_only: Literal[True] = True
