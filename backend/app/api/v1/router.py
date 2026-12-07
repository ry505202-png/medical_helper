"""Versioned API v1 router aggregator."""

from fastapi import APIRouter

from app.api.v1 import advisor, auth, demo, expiry, forecasts, health, procurement, transfers

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(demo.router)
api_router.include_router(forecasts.router)
api_router.include_router(expiry.router)
api_router.include_router(transfers.router)
api_router.include_router(procurement.router)
api_router.include_router(advisor.router)
