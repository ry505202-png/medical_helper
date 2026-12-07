"""Pydantic schemas for health and platform readiness checks."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class HealthResponse(BaseModel):
    """Strict health check response payload.

    Attributes:
        status: Overall service status ('ok' or 'degraded').
        app_name: Application name.
        environment: Current runtime environment.
        database: Database probe status ('ok' or 'unavailable').
        simulated_data_only: Confirms simulated-only safety invariant.
        timestamp_utc: UTC timestamp of the health check.
    """

    model_config = ConfigDict(extra="forbid")

    status: Literal["ok", "degraded"]
    app_name: str = Field(min_length=1)
    environment: Literal["development", "test", "production"]
    database: Literal["ok", "unavailable"]
    simulated_data_only: Literal[True]
    timestamp_utc: datetime
