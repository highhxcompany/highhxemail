from __future__ import annotations

import enum
import uuid

from sqlalchemy import Boolean, Enum, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPkMixin


class MessageFolder(str, enum.Enum):
    INBOX = "inbox"
    SPAM = "spam"
    UNKNOWN = "unknown"
    ARCHIVED = "archived"


class MessageDirection(str, enum.Enum):
    OUTBOUND = "outbound"  # sent by sender_mailbox
    INBOUND = "inbound"    # reply from receiver_mailbox


class Message(Base, UUIDPkMixin, TimestampMixin):
    __tablename__ = "messages"

    thread_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("threads.id", ondelete="CASCADE"), index=True)
    from_mailbox_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("mailboxes.id", ondelete="CASCADE"), index=True)
    to_mailbox_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("mailboxes.id", ondelete="CASCADE"), index=True)

    gmail_message_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    direction: Mapped[MessageDirection] = mapped_column(Enum(MessageDirection, name="message_direction", values_callable=lambda obj: [e.value for e in obj]))
    subject: Mapped[str] = mapped_column(String(500))
    body: Mapped[str] = mapped_column(Text)

    folder: Mapped[MessageFolder] = mapped_column(Enum(MessageFolder, name="message_folder", values_callable=lambda obj: [e.value for e in obj]), default=MessageFolder.UNKNOWN)
    moved_from_spam: Mapped[bool] = mapped_column(Boolean, default=False)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    is_starred: Mapped[bool] = mapped_column(Boolean, default=False)
    is_important: Mapped[bool] = mapped_column(Boolean, default=False)
    is_replied: Mapped[bool] = mapped_column(Boolean, default=False)

    # Inbox placement monitoring: which Gmail category tab (if any) this
    # landed in — a message can be in INBOX *and* CATEGORY_PROMOTIONS at
    # once (tabs are filtered views, not a separate folder), so this is
    # tracked independently of `folder`. None when not applicable (e.g.
    # spam, or not yet classified).
    gmail_category: Mapped[str | None] = mapped_column(String(32), nullable=True)

    # Bounce detection (see services.bounce_detection_service): set when
    # a delivery status notification referencing this outbound message
    # is found in the sender's own mailbox.
    bounced: Mapped[bool] = mapped_column(Boolean, default=False)

    thread: Mapped["Thread"] = relationship(back_populates="messages")  # noqa: F821
