from __future__ import annotations

import uuid

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPkMixin


class ActivityLog(Base, UUIDPkMixin, TimestampMixin):
    """Audit trail for every background job / Gmail API call, per the
    'Log all background jobs' security requirement."""
    __tablename__ = "activity_logs"

    mailbox_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("mailboxes.id", ondelete="SET NULL"), nullable=True, index=True
    )
    actor: Mapped[str] = mapped_column(String(64))  # e.g. "celery.warmup_tasks.send_warmup_email"
    action: Mapped[str] = mapped_column(String(128))  # e.g. "gmail.send", "gmail.move_to_inbox"
    status: Mapped[str] = mapped_column(String(16))  # success | failure
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
