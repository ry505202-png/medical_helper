"""Expiry Intelligence API endpoints (Core Feature 2)."""

import math
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_authenticated_user
from app.core.auth import AuthenticatedActor
from app.schemas.expiry import ExpiryAction, ExpiryStatus, PaginatedExpiryRiskResponse
from app.services.expiry import filter_expiry_risks, get_expiry_risks

router = APIRouter(tags=["expiry-risks"])


@router.get(
    "/expiry-risks",
    response_model=PaginatedExpiryRiskResponse,
    summary="List FEFO batch expiry risks and recommended actions",
)
def list_expiry_risks(
    actor: Annotated[AuthenticatedActor, Depends(require_authenticated_user)],
    facility: Annotated[
        str | None,
        Query(
            min_length=1,
            max_length=64,
            description="Filter by facility code (e.g., FAC-B) or numeric ID.",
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
    expiry_status: Annotated[
        ExpiryStatus | None,
        Query(description="Filter by batch status (EXPIRED, EXPIRING_30D, AT_RISK, SAFE)."),
    ] = None,
    recommended_action: Annotated[
        ExpiryAction | None,
        Query(description="Filter by recommended action code."),
    ] = None,
    as_of_date: Annotated[
        date | None,
        Query(description="Reference anchor date (YYYY-MM-DD); defaults to today."),
    ] = None,
    page: Annotated[int, Query(ge=1, description="1-based page number.")] = 1,
    page_size: Annotated[int, Query(ge=1, le=100, description="Items per page (max 100).")] = 20,
    db: Session = Depends(get_db),  # noqa: B008
) -> PaginatedExpiryRiskResponse:
    """Return paginated FEFO batch expiry risk assessments and recommended actions.

    Maps to Core Feature 2: Expiry Intelligence.
    """
    _ = actor
    anchor_date = as_of_date or date.today()
    all_items = get_expiry_risks(db, as_of_date=anchor_date)
    filtered = filter_expiry_risks(
        all_items,
        facility=facility,
        medicine=medicine,
        expiry_status=expiry_status,
        recommended_action=recommended_action,
    )

    total = len(filtered)
    total_pages = math.ceil(total / page_size) if total > 0 else 0
    offset = (page - 1) * page_size
    page_items = filtered[offset : offset + page_size]

    total_wastage_units = sum(item.expected_wastage_units for item in filtered)
    total_wastage_value = round(sum(item.expected_wastage_value for item in filtered), 2)

    return PaginatedExpiryRiskResponse(
        items=page_items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
        total_expected_wastage_units=total_wastage_units,
        total_expected_wastage_value=total_wastage_value,
        as_of_date=anchor_date,
        simulated_data_only=True,
    )
