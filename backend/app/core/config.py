"""Application configuration validated with Pydantic."""

import secrets
from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application settings loaded from environment variables.

    Attributes:
        app_name: Display name of the service.
        environment: Deployment environment identifier.
        simulated_data_only: Safety invariant enforcing simulated-only operation.
        database_url: SQLAlchemy connection string.
        cors_origins: Explicit list of allowed CORS origins (never wildcard '*').
        rate_limit_default: Default rate limit string for API routes.
        cache_ttl_seconds: Time-to-live for cached analytics/forecasts.
        log_level: Standard Python logging level name.
    """

    model_config = SettingsConfigDict(
        env_prefix="MEDISYNC_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = Field(default="MediSync", min_length=1, max_length=64)
    environment: Literal["development", "test", "production"] = "development"
    simulated_data_only: bool = True
    database_url: str = Field(default="sqlite:///./medisync_sim.db", min_length=1)
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )
    rate_limit_default: str = Field(default="120/minute", min_length=3)
    cache_ttl_seconds: int = Field(default=300, ge=1, le=86400)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    approver_roles: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["APPROVER"]
    )
    jwt_secret_key: SecretStr = Field(
        default_factory=lambda: SecretStr(secrets.token_urlsafe(32))
    )
    jwt_expire_minutes: int = Field(default=60, ge=5, le=1440)
    max_request_bytes: int = Field(default=65536, ge=1024, le=10_485_760)
    demo_password: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    gemini_model: str = Field(default="gemini-2.5-flash", min_length=1, max_length=80)
    gemini_timeout_seconds: float = Field(default=8.0, gt=0.1, le=60.0)
    gemini_max_retries: int = Field(default=2, ge=0, le=5)

    @model_validator(mode="after")
    def validate_production_secrets(self) -> "Settings":
        """Ensure production deployments configure a strong explicit JWT signing key."""
        secret = self.jwt_secret_key.get_secret_value().strip()
        if len(secret) < 16 or "replace-with" in secret.lower():
            raise ValueError("MEDISYNC_JWT_SECRET_KEY must be at least 16 non-placeholder chars.")
        return self

    @field_validator("approver_roles", mode="before")
    @classmethod
    def parse_approver_roles(cls, value: object) -> list[str]:
        """Parse comma-separated or list approver roles in uppercase."""
        if isinstance(value, str):
            roles = [item.strip().upper() for item in value.split(",") if item.strip()]
        elif isinstance(value, list):
            roles = [str(item).strip().upper() for item in value if str(item).strip()]
        else:
            raise ValueError("approver_roles must be a list or comma-separated string.")
        if not roles:
            raise ValueError("approver_roles cannot be empty.")
        return roles

    @field_validator("simulated_data_only")
    @classmethod
    def enforce_simulated_data_only(cls, value: bool) -> bool:
        """Reject configurations attempting to disable simulated-only mode."""
        if not value:
            raise ValueError("MEDISYNC_SIMULATED_DATA_ONLY must remain true.")
        return value

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> list[str]:
        """Parse comma-separated or list CORS origins and forbid wildcard '*'."""
        if isinstance(value, str):
            origins = [item.strip() for item in value.split(",") if item.strip()]
        elif isinstance(value, list):
            origins = [str(item).strip() for item in value if str(item).strip()]
        else:
            raise ValueError("cors_origins must be a list or comma-separated string.")

        if not origins:
            raise ValueError("cors_origins allowlist cannot be empty.")
        if "*" in origins:
            raise ValueError("Wildcard '*' is forbidden in cors_origins allowlist.")
        return origins


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
