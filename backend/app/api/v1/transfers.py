"""Smart Redistribution API endpoints (Core Feature 3 — JWT RBAC & human-in-the-loop)."""

import math
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Body, Depends, HTTPException, Path, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_approver_identity, require_authenticated_user
from app.core.auth import AuthenticatedActor
from app.schemas.transfer import (
    PaginatedTransferAuditLogResponse,
    PaginatedTransferProposalResponse,
    ProposalStatus,
    TransferProposalItem,
    TransferReviewRequest,
    TransferReviewResponse,
)
from app.services.redistribution import (
    ProposalNotFoundError,
    ProposalStateConflictError,
    filter_transfer_proposals,
    generate_transfer_proposals,
    list_persisted_proposals,
    list_transfer_audit_logs,
    review_transfer_proposal,
)

router = APIRouter(tags=["transfer-proposals"])


def _build_paginated_response(
    all_items: list[TransferProposalItem],
    filtered: list[TransferProposalItem],
    page: int,
    page_size: int,
) -> PaginatedTransferProposalResponse:
    """Slice filtered proposals and compute status counts."""
    total = len(filtered)
    total_pages = math.ceil(total / page_size) if total > 0 else 0
    offset = (page - 1) * page_size
    page_items = filtered[offset : offset + page_size]
    return PaginatedTransferProposalResponse(
        items=page_items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
        pending_count=sum(1 for item in all_items if item.status == "PENDING"),
        approved_count=sum(1 for item in all_items if item.status == "APPROVED"),
        rejected_count=sum(1 for item in all_items if item.status == "REJECTED"),
        simulated_data_only=True,
        auto_execution_disabled=True,
    )


def _handle_review(
    db: Session,
    proposal_id: int,
    decision: ProposalStatus,
    approver: AuthenticatedActor,
    payload: TransferReviewRequest | None,
) -> TransferReviewResponse:
    """Delegate human approval/rejection and map domain exceptions to HTTP errors."""
    note = payload.note if payload is not None else ""
    try:
        return review_transfer_proposal(
            session=db,
            proposal_id=proposal_id,
            decision=decision,
            actor_id=approver.username,
            actor_role=approver.role.value,
            note=note,
        )
    except ProposalNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ProposalStateConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get(
    "/transfer-proposals",
    response_model=PaginatedTransferProposalResponse,
    summary="List Smart Redistribution transfer proposals with filters and pagination",
)
def get_transfer_proposals(
    actor: Annotated[AuthenticatedActor, Depends(require_authenticated_user)],
    proposal_status: Annotated[
        ProposalStatus | None,
        Query(alias="status", description="Filter by status (PENDING, APPROVED, REJECTED)."),
    ] = None,
    source_facility: Annotated[
        str | None,
        Query(min_length=1, max_length=64, description="Filter by donor facility code or ID."),
    ] = None,
    target_facility: Annotated[
        str | None,
        Query(min_length=1, max_length=64, description="Filter by recipient facility code or ID."),
    ] = None,
    medicine: Annotated[
        str | None,
        Query(min_length=1, max_length=64, description="Filter by medicine SKU or ID."),
    ] = None,
    as_of_date: Annotated[
        date | None,
        Query(description="Reference anchor date (YYYY-MM-DD) when generating proposals."),
    ] = None,
    page: Annotated[int, Query(ge=1, description="1-based page number.")] = 1,
    page_size: Annotated[int, Query(ge=1, le=100, description="Items per page (max 100).")] = 20,
    db: Session = Depends(get_db),  # noqa: B008
) -> PaginatedTransferProposalResponse:
    """Return paginated transfer proposals (Core Feature 3 — never auto-executed)."""
    _ = actor
    all_items = list_persisted_proposals(db, generate_if_empty=True, as_of_date=as_of_date)
    filtered = filter_transfer_proposals(
        all_items,
        status=proposal_status,
        source_facility=source_facility,
        target_facility=target_facility,
        medicine=medicine,
    )
    return _build_paginated_response(all_items, filtered, page, page_size)


@router.post(
    "/transfer-proposals/generate",
    response_model=PaginatedTransferProposalResponse,
    summary="Recompute PENDING transfer proposals (approver role required)",
)
def regenerate_transfer_proposals(
    approver: Annotated[AuthenticatedActor, Depends(require_approver_identity)],
    as_of_date: Annotated[
        date | None,
        Query(description="Reference anchor date (YYYY-MM-DD); defaults to today."),
    ] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    db: Session = Depends(get_db),  # noqa: B008
) -> PaginatedTransferProposalResponse:
    """Regenerate PENDING transfer proposals using current inventory and forecasts."""
    _ = approver
    all_items = generate_transfer_proposals(db, as_of_date=as_of_date)
    return _build_paginated_response(all_items, all_items, page, page_size)


@router.post(
    "/transfer-proposals/{proposal_id}/approve",
    response_model=TransferReviewResponse,
    summary="Approve a PENDING transfer proposal (approver JWT required, audit-logged)",
)
def approve_transfer_proposal(
    proposal_id: Annotated[int, Path(ge=1, description="Transfer proposal ID.")],
    approver: Annotated[AuthenticatedActor, Depends(require_approver_identity)],
    payload: Annotated[TransferReviewRequest | None, Body()] = None,
    db: Session = Depends(get_db),  # noqa: B008
) -> TransferReviewResponse:
    """Approve a PENDING transfer proposal with audit logging (never auto-executes)."""
    return _handle_review(db, proposal_id, "APPROVED", approver, payload)


@router.post(
    "/transfer-proposals/{proposal_id}/reject",
    response_model=TransferReviewResponse,
    summary="Reject a PENDING transfer proposal (approver JWT required, audit-logged)",
)
def reject_transfer_proposal(
    proposal_id: Annotated[int, Path(ge=1, description="Transfer proposal ID.")],
    approver: Annotated[AuthenticatedActor, Depends(require_approver_identity)],
    payload: Annotated[TransferReviewRequest | None, Body()] = None,
    db: Session = Depends(get_db),  # noqa: B008
) -> TransferReviewResponse:
    """Reject a PENDING transfer proposal with audit logging."""
    return _handle_review(db, proposal_id, "REJECTED", approver, payload)


@router.get(
    "/audit-logs",
    response_model=PaginatedTransferAuditLogResponse,
    summary="List immutable transfer approval/rejection audit log entries",
)
def get_transfer_audit_logs(
    actor: Annotated[AuthenticatedActor, Depends(require_authenticated_user)],
    proposal_id: Annotated[int | None, Query(ge=1, description="Filter by proposal ID.")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    db: Session = Depends(get_db),  # noqa: B008
) -> PaginatedTransferAuditLogResponse:
    """Return paginated audit logs of human review actions."""
    _ = actor
    return list_transfer_audit_logs(db, proposal_id=proposal_id, page=page, page_size=page_size)
