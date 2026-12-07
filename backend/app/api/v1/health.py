"""Health check endpoint verifying API readiness and database connectivity."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_app_settings, get_db
from app.core.config import Settings
from app.core.database import check_db_connection
from app.schemas.health import HealthResponse

router = APIRouter(tags=["health"])


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Check service and database health",
)
def read_health(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),  # noqa: B008
    settings: Settings = Depends(get_app_settings),  # noqa: B008
) -> HealthResponse:
    """Return service readiness, database status, and simulated-data mode flag.

    Args:
        request: FastAPI Request object (used by rate limiter if attached).
        response: FastAPI Response object for HTTP status adjustment.
        db: Scoped SQLAlchemy Session.
        settings: Validated application settings.

    Returns:
        HealthResponse payload describing service and database status.
    """
    _ = request
    db_ok = check_db_connection(db)
    if not db_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthResponse(
        status="ok" if db_ok else "degraded",
        app_name=settings.app_name,
        environment=settings.environment,
        database="ok" if db_ok else "unavailable",
        simulated_data_only=True,
        timestamp_utc=datetime.now(UTC),
    )
