from __future__ import annotations

import enum
import uuid

from sqlalchemy import CheckConstraint, Enum, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPkMixin


class ThreadStatus(str, enum.Enum):
    OPEN = "open"           # conversation still exchanging replies
    ARCHIVING = "archiving"
    ARCHIVED = "archived"


class Thread(Base, UUIDPkMixin, TimestampMixin):
    __tablename__ = "threads"
    __table_args__ = (
        CheckConstraint("planned_reply_count >= 0", name="ck_threads_planned_reply_count_non_negative"),
        CheckConstraint("replies_so_far >= 0", name="ck_threads_replies_so_far_non_negative"),
    )

    sender_mailbox_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("mailboxes.id", ondelete="CASCADE"), index=True)
    receiver_mailbox_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("mailboxes.id", ondelete="CASCADE"), index=True)
    gmail_thread_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    subject: Mapped[str] = mapped_column(String(500))
    status: Mapped[ThreadStatus] = mapped_column(Enum(ThreadStatus, name="thread_status", values_callable=lambda obj: [e.value for e in obj]), default=ThreadStatus.OPEN)
    planned_reply_count: Mapped[int] = mapped_column(Integer, default=3)  # 2-5, randomized at creation
    replies_so_far: Mapped[int] = mapped_column(Integer, default=0)

    messages: Mapped[list["Message"]] = relationship(  # noqa: F821
        back_populates="thread", cascade="all, delete-orphan", order_by="Message.created_at"
    )
