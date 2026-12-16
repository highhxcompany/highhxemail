from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPkMixin


class User(Base, UUIDPkMixin, TimestampMixin):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)

    # GDPR: soft-delete first (grace period for accidental/abusive deletion
    # requests, and for support to reverse fraud-driven deletions), hard
    # delete via a scheduled sweep after the grace period — see
    # app.services.gdpr_service and tasks.scheduler_tasks.purge_soft_deleted_users.
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    mailboxes: Mapped[list["Mailbox"]] = relationship(  # noqa: F821
        back_populates="owner", cascade="all, delete-orphan"
    )
