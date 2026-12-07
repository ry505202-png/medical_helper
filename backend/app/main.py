"""FastAPI application factory and ASGI entrypoint for MediSync."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from starlette.middleware.gzip import GZipMiddleware

from app.api.v1.health import router as root_health_router
from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.database import create_db_engine, create_session_factory, init_db
from app.core.logging import configure_logging
from app.core.security import (
    RequestSizeLimitMiddleware,
    SecurityHeadersMiddleware,
    create_limiter,
    enforce_rate_limit,
)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the MediSync FastAPI application."""
    active_settings = settings or get_settings()
    logger = configure_logging(active_settings.log_level)
    engine = create_db_engine(active_settings.database_url)
    session_factory = create_session_factory(engine)
    limiter = create_limiter(active_settings.rate_limit_default)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        init_db(engine)
        logger.info(
            "MediSync initialized (env=%s, simulated_data_only=%s)",
            active_settings.environment,
            active_settings.simulated_data_only,
        )
        yield
        engine.dispose()

    app = FastAPI(
        title=active_settings.app_name,
        version="0.1.0",
        description="MediSync AI medicine supply intelligence API (simulated data only).",
        dependencies=[Depends(enforce_rate_limit)],
        lifespan=lifespan,
    )

    app.state.settings = active_settings
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.limiter = limiter

    @app.exception_handler(Exception)
    async def generic_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
        logger.error("Unhandled internal error (%s)", type(exc).__name__)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "An internal error occurred."},
        )

    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)  # type: ignore[arg-type]
    app.add_middleware(GZipMiddleware, minimum_size=500)
    app.add_middleware(RequestSizeLimitMiddleware, max_bytes=active_settings.max_request_bytes)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=active_settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization"],
    )

    app.include_router(root_health_router)
    app.include_router(api_router)
    return app


app = create_app()
