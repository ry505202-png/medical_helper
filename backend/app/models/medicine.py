"""SQLAlchemy ORM model for essential medicines catalog."""

from datetime import UTC, datetime

from sqlalchemy import CheckConstraint, DateTime, Float, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def _utc_now() -> datetime:
    return datetime.now(UTC)


class Medicine(Base):
    """Essential medicine catalog item with cost, shelf life, and lead time.

    Attributes:
        id: Primary key identifier.
        sku: Unique stock-keeping unit identifier (e.g., MED-X).
        name: Medicine display name and dosage form.
        category: Therapeutic category (e.g., Antibiotics, Analgesics).
        unit: Dispensing unit (e.g., tablet, vial, pack).
        unit_cost: Simulated unit cost in USD.
        criticality_weight: Clinical priority multiplier (1.0 to 5.0).
        shelf_life_days: Standard total shelf life in days from manufacture.
        min_shelf_life_days: Minimum remaining shelf life acceptable for transfers.
        lead_time_days: Standard procurement lead time in days.
        created_at: UTC creation timestamp.
    """

    __tablename__ = "medicines"
    __table_args__ = (
        CheckConstraint("unit_cost >= 0", name="ck_medicine_cost_nonneg"),
        CheckConstraint("shelf_life_days > 0", name="ck_medicine_shelf_life_pos"),
        CheckConstraint("lead_time_days >= 0", name="ck_medicine_lead_time_nonneg"),
        Index("ix_medicines_category", "category"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sku: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(80), nullable=False)
    unit: Mapped[str] = mapped_column(String(24), nullable=False)
    unit_cost: Mapped[float] = mapped_column(Float, nullable=False)
    criticality_weight: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    shelf_life_days: Mapped[int] = mapped_column(Integer, nullable=False)
    min_shelf_life_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    lead_time_days: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
    )
