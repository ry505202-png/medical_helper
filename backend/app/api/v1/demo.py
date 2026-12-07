"""Simulated golden demo scenario reset/seed endpoint (approver role required)."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_app_settings, get_db, require_approver_identity
from app.core.auth import AuthenticatedActor
from app.core.config import Settings
from app.schemas.seed import SeedConfig, SeedSummary
from app.services.redistribution import generate_transfer_proposals
from app.services.seed import seed_database

router = APIRouter(prefix="/demo", tags=["demo"])


@router.post(
    "/seed",
    response_model=SeedSummary,
    summary="Load the golden A/B/C simulated demo scenario (approver role required)",
)
def load_golden_demo_scenario(
    approver: Annotated[AuthenticatedActor, Depends(require_approver_identity)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    db: Session = Depends(get_db),  # noqa: B008
) -> SeedSummary:
    """Reset simulated tables to the golden A/B/C scenario and regenerate transfer proposals."""
    _ = approver
    today = date.today()
    summary = seed_database(
        db,
        SeedConfig(
            random_seed=42,
            as_of_date=today,
            reset=True,
            demo_password=settings.demo_password,
        ),
    )
    generate_transfer_proposals(db, as_of_date=today)
    return summary
