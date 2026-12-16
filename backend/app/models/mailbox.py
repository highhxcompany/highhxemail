from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Enum, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPkMixin


class WarmupStatus(str, enum.Enum):
    PAUSED = "paused"
    RUNNING = "running"
    STOPPED = "stopped"


class Mailbox(Base, UUIDPkMixin, TimestampMixin):
    __tablename__ = "mailboxes"
    __table_args__ = (
        CheckConstraint("health_score >= 0 AND health_score <= 100", name="ck_mailboxes_health_score_range"),
        CheckConstraint("daily_send_limit >= 0", name="ck_mailboxes_daily_send_limit_non_negative"),
        CheckConstraint("ramp_up_day >= 1", name="ck_mailboxes_ramp_up_day_positive"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="SET NULL"), nullable=True, index=True
    )
    email_address: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    provider: Mapped[str] = mapped_column(String(50), default="gmail")

    # OAuth material — access token is short-lived and kept in plaintext memory-cache
    # only; refresh token is encrypted at rest (see core.security.encrypt_secret).
    encrypted_refresh_token: Mapped[str] = mapped_column(Text, nullable=False)
    access_token: Mapped[str | None] = mapped_column(Text, nullable=True)
    access_token_expires_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    scopes: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Gmail push notifications (users.watch): historyId lets us fetch only
    # what changed since the last notification instead of polling; watches
    # expire after ~7 days and are renewed by tasks/gmail_watch_tasks.py.
    watch_history_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    watch_expires_at: Mapped[str | None] = mapped_column(String(64), nullable=True)

    warmup_status: Mapped[WarmupStatus] = mapped_column(
        Enum(WarmupStatus, name="warmup_status", values_callable=lambda obj: [e.value for e in obj]), default=WarmupStatus.PAUSED
    )
    daily_send_limit: Mapped[int] = mapped_column(Integer, default=5)  # ramps up over time
    ramp_up_day: Mapped[int] = mapped_column(Integer, default=1)
    health_score: Mapped[int] = mapped_column(Integer, default=100)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    # Anomaly detection / automatic recovery (see services.anomaly_service):
    # distinguishes "the system paused this for you" from "you paused it
    # yourself" so a recovery sweep only ever touches mailboxes it itself
    # paused, never a mailbox someone deliberately stopped.
    auto_paused: Mapped[bool] = mapped_column(Boolean, default=False)
    auto_paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Explainable recommendations (see services.recommendation_service):
    # the human-readable reason the last ramp/throttle decision was made,
    # surfaced directly on the mailbox rather than requiring a log dive.
    last_ramp_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    owner: Mapped["User"] = relationship(back_populates="mailboxes")  # noqa: F821
    workspace: Mapped["Workspace | None"] = relationship(back_populates="mailboxes")  # noqa: F821
    warmup_jobs: Mapped[list["WarmupJob"]] = relationship(  # noqa: F821
        back_populates="mailbox", cascade="all, delete-orphan"
    )
