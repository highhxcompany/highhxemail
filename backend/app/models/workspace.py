from __future__ import annotations

import uuid

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPkMixin


class Workspace(Base, UUIDPkMixin, TimestampMixin):
    """Optional grouping of mailboxes under one client, for agency-tier
    users running warm-up across many clients. A mailbox with no
    workspace_id just belongs directly to the user, same as today —
    this is purely additive and doesn't change single-mailbox usage."""
    __tablename__ = "workspaces"

    owner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    client_label: Mapped[str | None] = mapped_column(String(255), nullable=True)  # e.g. client company name
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    mailboxes: Mapped[list["Mailbox"]] = relationship(back_populates="workspace")  # noqa: F821
