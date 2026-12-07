"""SQLAlchemy ORM model for daily simulated medicine consumption history."""

from datetime import UTC, date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def _utc_now() -> datetime:
    return datetime.now(UTC)


class ConsumptionHistory(Base):
    """Daily simulated consumption quantity per facility and medicine.

    Attributes:
        id: Primary key identifier.
        facility_id: Facility foreign key.
        medicine_id: Medicine foreign key.
        usage_date: Calendar date of consumption.
        quantity_consumed: Non-negative units dispensed on usage_date.
        created_at: UTC creation timestamp.
    """

    __tablename__ = "consumption_history"
    __table_args__ = (
        UniqueConstraint(
            "facility_id",
            "medicine_id",
            "usage_date",
            name="uq_consumption_facility_med_date",
        ),
        CheckConstraint("quantity_consumed >= 0", name="ck_consumption_nonneg"),
        Index(
            "ix_consumption_facility_med_date",
            "facility_id",
            "medicine_id",
            "usage_date",
        ),
        Index("ix_consumption_usage_date", "usage_date"),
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
    usage_date: Mapped[date] = mapped_column(Date, nullable=False)
    quantity_consumed: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
    )
