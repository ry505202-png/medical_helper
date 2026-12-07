"""SQLAlchemy ORM models for simulated healthcare facilities and transport distances."""

from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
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


class Facility(Base):
    """Simulated healthcare facility (hospital, clinic, or PHC).

    Attributes:
        id: Primary key identifier.
        code: Unique facility code (e.g., FAC-A).
        name: Human-readable facility name.
        facility_type: Classification ('HOSPITAL', 'CLINIC', or 'PHC').
        region: Geographic region name.
        latitude: Simulated latitude coordinate.
        longitude: Simulated longitude coordinate.
        lead_time_days: Default replenishment lead time in days.
        is_active: Whether the facility participates in supply intelligence.
        created_at: UTC creation timestamp.
    """

    __tablename__ = "facilities"
    __table_args__ = (
        Index("ix_facilities_region_active", "region", "is_active"),
        Index("ix_facilities_type", "facility_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    facility_type: Mapped[str] = mapped_column(String(32), nullable=False)
    region: Mapped[str] = mapped_column(String(80), nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    lead_time_days: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
    )


class FacilityDistance(Base):
    """Directed transport distance and transit time between two simulated facilities.

    Attributes:
        id: Primary key identifier.
        from_facility_id: Origin facility foreign key.
        to_facility_id: Destination facility foreign key.
        distance_km: Simulated road/transport distance in kilometers.
        transit_hours: Estimated transfer transit duration in hours.
    """

    __tablename__ = "facility_distances"
    __table_args__ = (
        UniqueConstraint(
            "from_facility_id",
            "to_facility_id",
            name="uq_facility_distance_pair",
        ),
        CheckConstraint(
            "from_facility_id != to_facility_id",
            name="ck_facility_distance_distinct",
        ),
        CheckConstraint("distance_km >= 0", name="ck_facility_distance_nonneg"),
        Index("ix_facility_distances_pair", "from_facility_id", "to_facility_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    from_facility_id: Mapped[int] = mapped_column(
        ForeignKey("facilities.id", ondelete="CASCADE"),
        nullable=False,
    )
    to_facility_id: Mapped[int] = mapped_column(
        ForeignKey("facilities.id", ondelete="CASCADE"),
        nullable=False,
    )
    distance_km: Mapped[float] = mapped_column(Float, nullable=False)
    transit_hours: Mapped[float] = mapped_column(Float, nullable=False)
