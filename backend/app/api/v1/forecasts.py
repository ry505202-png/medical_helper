"""Predictive Stockout API endpoints (Core Feature 1)."""

import math
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_authenticated_user
from app.core.auth import AuthenticatedActor
from app.schemas.forecast import PaginatedStockoutRiskResponse, RiskLevel
from app.services.forecast import filter_stockout_risks, get_stockout_risks

router = APIRouter(tags=["stockout-risks"])


@router.get(
    "/stockout-risks",
    response_model=PaginatedStockoutRiskResponse,
    summary="List predicted stockout risks with filtering and pagination",
)
def list_stockout_risks(
    actor: Annotated[AuthenticatedActor, Depends(require_authenticated_user)],
    facility: Annotated[
        str | None,
        Query(
            min_length=1,
            max_length=64,
            description="Filter by facility code (e.g., FAC-A) or numeric ID.",
        ),
    ] = None,
    medicine: Annotated[
        str | None,
        Query(
            min_length=1,
            max_length=64,
            description="Filter by medicine SKU (e.g., MED-X) or numeric ID.",
        ),
    ] = None,
    risk_level: Annotated[
        RiskLevel | None,
        Query(description="Filter by stockout risk tier (CRITICAL, HIGH, MEDIUM, LOW)."),
    ] = None,
    as_of_date: Annotated[
        date | None,
        Query(description="Reference anchor date (YYYY-MM-DD); defaults to today."),
    ] = None,
    page: Annotated[int, Query(ge=1, description="1-based page number.")] = 1,
    page_size: Annotated[int, Query(ge=1, le=100, description="Items per page (max 100).")] = 20,
    db: Session = Depends(get_db),  # noqa: B008
) -> PaginatedStockoutRiskResponse:
    """Return paginated facility-medicine demand forecasts and stockout risk tiers.

    Maps to Core Feature 1: Predictive Stockout.
    """
    _ = actor
    anchor_date = as_of_date or date.today()
    all_items = get_stockout_risks(db, as_of_date=anchor_date)
    filtered = filter_stockout_risks(
        all_items,
        facility=facility,
        medicine=medicine,
        risk_level=risk_level,
    )

    total = len(filtered)
    total_pages = math.ceil(total / page_size) if total > 0 else 0
    offset = (page - 1) * page_size
    page_items = filtered[offset : offset + page_size]

    return PaginatedStockoutRiskResponse(
        items=page_items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
        as_of_date=anchor_date,
        simulated_data_only=True,
    )
