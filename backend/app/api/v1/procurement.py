"""Procurement Planning API endpoints (Core Feature 4)."""

import math
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_authenticated_user
from app.core.auth import AuthenticatedActor
from app.schemas.procurement import (
    PaginatedProcurementResponse,
    ProcurementReasonCode,
    ProcurementUrgency,
)
from app.services.procurement import (
    DEFAULT_SERVICE_LEVEL,
    filter_procurement_recommendations,
    get_procurement_recommendations,
)

router = APIRouter(tags=["procurement-recommendations"])


@router.get(
    "/procurement-recommendations",
    response_model=PaginatedProcurementResponse,
    summary="List residual procurement recommendations after redistribution accounting",
)
def list_procurement_recommendations(
    actor: Annotated[AuthenticatedActor, Depends(require_authenticated_user)],
    facility: Annotated[
        str | None,
        Query(min_length=1, max_length=64, description="Filter by facility code or numeric ID."),
    ] = None,
    medicine: Annotated[
        str | None,
        Query(min_length=1, max_length=64, description="Filter by medicine SKU or numeric ID."),
    ] = None,
    urgency: Annotated[
        ProcurementUrgency | None,
        Query(description="Filter by urgency tier (CRITICAL, HIGH, MEDIUM, LOW)."),
    ] = None,
    reason_code: Annotated[
        ProcurementReasonCode | None,
        Query(description="Filter by procurement trigger reason code."),
    ] = None,
    service_level: Annotated[
        float,
        Query(ge=0.80, le=0.999, description="Target cycle service level (default 0.95)."),
    ] = DEFAULT_SERVICE_LEVEL,
    as_of_date: Annotated[
        date | None,
        Query(description="Reference anchor date (YYYY-MM-DD); defaults to today."),
    ] = None,
    page: Annotated[int, Query(ge=1, description="1-based page number.")] = 1,
    page_size: Annotated[int, Query(ge=1, le=100, description="Items per page (max 100).")] = 20,
    db: Session = Depends(get_db),  # noqa: B008
) -> PaginatedProcurementResponse:
    """Return paginated procurement plans for shortages remaining after redistribution.

    Maps to Core Feature 4: Procurement Planning.
    """
    _ = actor
    anchor_date = as_of_date or date.today()
    all_items = get_procurement_recommendations(
        db,
        as_of_date=anchor_date,
        service_level=service_level,
    )
    filtered = filter_procurement_recommendations(
        all_items,
        facility=facility,
        medicine=medicine,
        urgency=urgency,
        reason_code=reason_code,
    )

    total = len(filtered)
    total_pages = math.ceil(total / page_size) if total > 0 else 0
    offset = (page - 1) * page_size
    page_items = filtered[offset : offset + page_size]

    return PaginatedProcurementResponse(
        items=page_items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
        total_recommended_units=sum(item.recommended_order_quantity for item in filtered),
        total_estimated_cost=round(sum(item.estimated_cost for item in filtered), 2),
        service_level=service_level,
        as_of_date=anchor_date,
        simulated_data_only=True,
    )
