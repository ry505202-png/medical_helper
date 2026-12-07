"""SQLAlchemy ORM model for batch-level inventory with expiry dates."""

from datetime import UTC, date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def _utc_now() -> datetime:
    return datetime.now(UTC)


class InventoryBatch(Base):
    """Batch-level stock on hand with explicit expiry date for FEFO tracking.

    Attributes:
        id: Primary key identifier.
        facility_id: Owning facility foreign key.
        medicine_id: Medicine foreign key.
        batch_number: Manufacturer/simulated batch identifier.
        quantity_on_hand: Remaining non-negative units in this batch.
        expiry_date: Expiration date of the batch.
        received_at: Date batch was received at the facility.
        updated_at: UTC last-updated timestamp.
    """

    __tablename__ = "inventory_batches"
    __table_args__ = (
        UniqueConstraint(
            "facility_id",
            "medicine_id",
            "batch_number",
            name="uq_batch_facility_med_num",
        ),
        CheckConstraint("quantity_on_hand >= 0", name="ck_batch_qty_nonneg"),
        Index("ix_batches_facility_medicine", "facility_id", "medicine_id"),
        Index("ix_batches_expiry_date", "expiry_date"),
        Index("ix_batches_medicine_expiry", "medicine_id", "expiry_date"),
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
    batch_number: Mapped[str] = mapped_column(String(64), nullable=False)
    quantity_on_hand: Mapped[int] = mapped_column(Integer, nullable=False)
    expiry_date: Mapped[date] = mapped_column(Date, nullable=False)
    received_at: Mapped[date] = mapped_column(Date, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
    )
