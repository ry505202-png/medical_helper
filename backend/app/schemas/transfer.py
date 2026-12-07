"""Pydantic schemas for Smart Redistribution proposals and human review (Core Feature 3)."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ProposalStatus = Literal["PENDING", "APPROVED", "REJECTED"]


class TransferProposalItem(BaseModel):
    """Transfer proposal record with enriched facility, medicine, and batch details.

    Maps to Core Feature 3: Smart Redistribution (proposal requiring human approval).
    """

    model_config = ConfigDict(extra="forbid")

    id: int
    source_facility_id: int
    source_facility_code: str
    source_facility_name: str
    target_facility_id: int
    target_facility_code: str
    target_facility_name: str
    medicine_id: int
    medicine_sku: str
    medicine_name: str
    batch_id: int
    batch_number: str
    batch_expiry_date: date
    quantity: int = Field(gt=0)
    transit_hours: float = Field(ge=0.0)
    distance_km: float = Field(ge=0.0)
    risk_reduced: float = Field(ge=0.0)
    wastage_avoided: int = Field(ge=0)
    priority_score: float = Field(ge=0.0, le=100.0)
    status: ProposalStatus
    rationale: str
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    review_note: str | None = None
    created_at: datetime


class PaginatedTransferProposalResponse(BaseModel):
    """Paginated response wrapper for GET /api/v1/transfer-proposals."""

    model_config = ConfigDict(extra="forbid")

    items: list[TransferProposalItem]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)
    total_pages: int = Field(ge=0)
    pending_count: int = Field(ge=0)
    approved_count: int = Field(ge=0)
    rejected_count: int = Field(ge=0)
    simulated_data_only: Literal[True]
    auto_execution_disabled: Literal[True]


class TransferReviewRequest(BaseModel):
    """Validated payload for approving or rejecting a transfer proposal."""

    model_config = ConfigDict(extra="forbid")

    note: str = Field(default="", max_length=500)


class TransferReviewResponse(BaseModel):
    """Response returned after human approval or rejection of a transfer proposal."""

    model_config = ConfigDict(extra="forbid")

    proposal: TransferProposalItem
    audit_log_id: int
    executed_automatically: Literal[False]


class TransferAuditLogItem(BaseModel):
    """Audit trail entry for a human transfer approval or rejection decision."""

    model_config = ConfigDict(extra="forbid")

    id: int
    proposal_id: int
    action: ProposalStatus
    actor_id: str = Field(min_length=1, max_length=100)
    actor_role: str = Field(min_length=1, max_length=40)
    previous_status: ProposalStatus
    new_status: ProposalStatus
    note: str = Field(max_length=500)
    created_at: datetime


class PaginatedTransferAuditLogResponse(BaseModel):
    """Paginated response wrapper for GET /api/v1/audit-logs."""

    model_config = ConfigDict(extra="forbid")

    items: list[TransferAuditLogItem]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)
    total_pages: int = Field(ge=0)
    simulated_data_only: Literal[True]
