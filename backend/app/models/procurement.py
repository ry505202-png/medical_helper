"""SQLAlchemy ORM model for Procurement Planning recommendations (Core Feature 4)."""

from datetime import UTC, date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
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


class ProcurementRecommendation(Base):
    """Persisted procurement reorder plan after accounting for redistribution.

    Maps to Core Feature 4: Procurement Planning.

    Attributes:
        id: Primary key identifier.
        facility_id: Target facility foreign key.
        medicine_id: Medicine foreign key.
        recommended_quantity: Optimal order quantity (> 0).
        recommended_order_date: Suggested order placement date.
        estimated_cost: Estimated order cost in USD.
        reorder_point: Computed reorder point (lead-time demand + safety stock).
        safety_stock_units: Safety stock buffer at configured service level.
        redistributed_inbound_units: Active redistribution units already credited.
        urgency: Urgency tier (CRITICAL, HIGH, MEDIUM, LOW).
        reason_code: Structured reason explaining why procurement is triggered.
        status: Workflow state (DRAFT, ACKNOWLEDGED, ORDERED, DISMISSED).
        rationale: Plain-language justification of order size and timing.
        created_at: UTC creation timestamp.
    """

    __tablename__ = "procurement_recommendations"
    __table_args__ = (
        CheckConstraint("recommended_quantity > 0", name="ck_procurement_qty_pos"),
        CheckConstraint("estimated_cost >= 0", name="ck_procurement_cost_nonneg"),
        Index("ix_procurement_status_urgency", "status", "urgency"),
        Index("ix_procurement_facility_med", "facility_id", "medicine_id"),
        Index("ix_procurement_order_date", "recommended_order_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    facility_id: Mapped[int] = mapped_column(
        ForeignKey("facilities.id", ondelete="CASCADE"),
        nullable=False,
    )
    medicine_id: Mapped[int] = mapped_column(
        ForeignKey("medicines.id", ondelete="CASCADE"),
        nullable=False,
    )
    recommended_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    recommended_order_date: Mapped[date] = mapped_column(Date, nullable=False)
    estimated_cost: Mapped[float] = mapped_column(Float, nullable=False)
    reorder_point: Mapped[int] = mapped_column(Integer, nullable=False)
    safety_stock_units: Mapped[int] = mapped_column(Integer, nullable=False)
    redistributed_inbound_units: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    urgency: Mapped[str] = mapped_column(String(20), nullable=False)
    reason_code: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="DRAFT")
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
    )
