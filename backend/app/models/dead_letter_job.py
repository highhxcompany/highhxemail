from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPkMixin


class DeadLetterJob(Base, UUIDPkMixin, TimestampMixin):
    """A pipeline operation (almost always a Gmail send/reply) that
    failed permanently — every retry the tenacity-based backoff in
    GmailService allows was exhausted, or the failure was a class that
    isn't retryable at all (e.g. mailbox de-authorized). Recorded here
    instead of just an ActivityLog line so operators have a queryable,
    actionable worklist ("show me everything still needing manual
    attention") rather than needing to grep logs for failures that
    happened to be the last of their retries.

    resolved=False rows are what an operator/support workflow triages;
    resolved=True keeps the row for audit history without it cluttering
    an "unresolved" view.
    """
    __tablename__ = "dead_letter_jobs"
    __table_args__ = (
        CheckConstraint("attempt_count >= 0", name="ck_dead_letter_jobs_attempt_count_non_negative"),
    )

    task_name: Mapped[str] = mapped_column(String(128))  # e.g. "warmup_engine.start_new_conversation"
    mailbox_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("mailboxes.id", ondelete="SET NULL"), nullable=True, index=True
    )
    payload: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON-encoded context (thread id, recipient, etc.)
    error: Mapped[str] = mapped_column(Text)
    attempt_count: Mapped[int] = mapped_column(Integer, default=1)
    resolved: Mapped[bool] = mapped_column(Boolean, default=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
