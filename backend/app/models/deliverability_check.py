from __future__ import annotations

import uuid

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPkMixin


class DeliverabilityCheck(Base, UUIDPkMixin, TimestampMixin):
    """One real DNS-based deliverability check (SPF / DKIM / DMARC) for a
    mailbox's sending domain, consuming one of the subscription's
    deliverability_test_credits. Not a heuristic — actual DNS TXT record
    lookups against the domain via app.services.deliverability_service."""
    __tablename__ = "deliverability_checks"
    __table_args__ = (
        CheckConstraint("overall_score >= 0 AND overall_score <= 100", name="ck_deliverability_checks_overall_score_range"),
    )

    mailbox_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("mailboxes.id", ondelete="CASCADE"), index=True)
    domain: Mapped[str] = mapped_column(String(255))

    spf_found: Mapped[bool] = mapped_column(Boolean, default=False)
    spf_record: Mapped[str | None] = mapped_column(Text, nullable=True)
    spf_valid: Mapped[bool] = mapped_column(Boolean, default=False)

    dkim_found: Mapped[bool] = mapped_column(Boolean, default=False)
    dkim_selector: Mapped[str | None] = mapped_column(String(64), nullable=True)
    dkim_record: Mapped[str | None] = mapped_column(Text, nullable=True)

    dmarc_found: Mapped[bool] = mapped_column(Boolean, default=False)
    dmarc_record: Mapped[str | None] = mapped_column(Text, nullable=True)
    dmarc_policy: Mapped[str | None] = mapped_column(String(32), nullable=True)  # none/quarantine/reject

    is_blacklisted: Mapped[bool] = mapped_column(Boolean, default=False)
    blacklist_detail: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON-encoded per-IP results

    overall_score: Mapped[int] = mapped_column(Integer, default=0)  # 0-100
