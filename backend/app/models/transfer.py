"""SQLAlchemy ORM models for Smart Redistribution proposals and audit logs."""

from datetime import UTC, datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def _utc_now() -> datetime:
    return datetime.now(UTC)


class TransferProposal(Base):
    """Human-approved stock redistribution proposal between two facilities.

    Maps to Core Feature 3: Smart Redistribution. Proposals are never auto-executed.

    Attributes:
        id: Primary key identifier.
        source_facility_id: Donor facility foreign key.
        target_facility_id: Recipient facility foreign key.
        medicine_id: Medicine foreign key.
        batch_id: Specific donor inventory batch foreign key.
        proposed_quantity: Integer units proposed for transfer (> 0).
        transit_hours: Estimated transport duration in hours.
        distance_km: Transport distance in kilometers.
        risk_reduced: Projected improvement in recipient days-of-supply / risk score.
        wastage_avoided: Projected units saved from expiry at donor.
        priority_score: Composite optimization priority score (0..100).
        status: Proposal workflow state (PENDING, APPROVED, REJECTED).
        rationale: Human-readable justification of quantity and constraints.
        reviewed_by: Actor identifier who approved/rejected the proposal.
        reviewed_at: UTC timestamp of human review decision.
        review_note: Optional reviewer note recorded during decision.
        created_at: UTC creation timestamp.
    """

    __tablename__ = "transfer_proposals"
    __table_args__ = (
        CheckConstraint(
            "source_facility_id != target_facility_id",
            name="ck_transfer_distinct_facilities",
        ),
        CheckConstraint("proposed_quantity > 0", name="ck_transfer_qty_pos"),
        Index("ix_transfers_status_priority", "status", "priority_score"),
        Index("ix_transfers_source_target", "source_facility_id", "target_facility_id"),
        Index("ix_transfers_medicine", "medicine_id"),
        Index("ix_transfers_batch_id", "batch_id"),
        Index("ix_transfers_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_facility_id: Mapped[int] = mapped_column(
        ForeignKey("facilities.id", ondelete="CASCADE"),
        nullable=False,
    )
    target_facility_id: Mapped[int] = mapped_column(
        ForeignKey("facilities.id", ondelete="CASCADE"),
        nullable=False,
    )
    medicine_id: Mapped[int] = mapped_column(
        ForeignKey("medicines.id", ondelete="CASCADE"),
        nullable=False,
    )
    batch_id: Mapped[int] = mapped_column(
        ForeignKey("inventory_batches.id", ondelete="CASCADE"),
        nullable=False,
    )
    proposed_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    transit_hours: Mapped[float] = mapped_column(Float, nullable=False)
    distance_km: Mapped[float] = mapped_column(Float, nullable=False)
    risk_reduced: Mapped[float] = mapped_column(Float, nullable=False)
    wastage_avoided: Mapped[int] = mapped_column(Integer, nullable=False)
    priority_score: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING")
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    reviewed_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
    )


class TransferAuditLog(Base):
    """Immutable audit trail for human approval or rejection of transfer proposals.

    Attributes:
        id: Primary key identifier.
        proposal_id: Reviewed TransferProposal foreign key.
        action: Decision recorded ('APPROVED' or 'REJECTED').
        actor_id: Reviewer identifier.
        actor_role: Authorized role held by the reviewer.
        previous_status: Status prior to review.
        new_status: Resulting status after review.
        note: Optional reviewer justification note.
        created_at: UTC timestamp of the audit event.
    """

    __tablename__ = "transfer_audit_logs"
    __table_args__ = (
        Index("ix_transfer_audit_proposal_id", "proposal_id"),
        Index("ix_transfer_audit_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    proposal_id: Mapped[int] = mapped_column(
        ForeignKey("transfer_proposals.id", ondelete="CASCADE"),
        nullable=False,
    )
    action: Mapped[str] = mapped_column(String(20), nullable=False)
    actor_id: Mapped[str] = mapped_column(String(100), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(40), nullable=False)
    previous_status: Mapped[str] = mapped_column(String(20), nullable=False)
    new_status: Mapped[str] = mapped_column(String(20), nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
    )
