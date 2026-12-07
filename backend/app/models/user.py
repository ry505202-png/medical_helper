"""SQLAlchemy ORM model for simulated MediSync RBAC demo users."""

from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def _utc_now() -> datetime:
    return datetime.now(UTC)


class User(Base):
    """Simulated user account for JWT role-based access control.

    Attributes:
        id: Primary key identifier.
        username: Unique login handle (e.g., demo_viewer, demo_pharmacist, demo_approver).
        full_name: Display name for audit logs.
        role: RBAC role ('viewer', 'pharmacist', or 'approver').
        password_hash: Argon2id password hash (never plaintext).
        is_active: Whether account is enabled for authentication.
        created_at: UTC creation timestamp.
    """

    __tablename__ = "users"
    __table_args__ = (Index("ix_users_role_active", "role", "is_active"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    role: Mapped[str] = mapped_column(String(24), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
    )
