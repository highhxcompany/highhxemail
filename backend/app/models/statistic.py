from __future__ import annotations

import uuid

from sqlalchemy import CheckConstraint, Date, ForeignKey, Integer, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPkMixin


class Statistic(Base, UUIDPkMixin, TimestampMixin):
    """One row per mailbox per calendar day. Rolled up by
    tasks.scheduler_tasks.rollup_daily_statistics (Celery beat, hourly)."""
    __tablename__ = "statistics"
    __table_args__ = (
        UniqueConstraint("mailbox_id", "date", name="uq_mailbox_date"),
        CheckConstraint("health_score_snapshot >= 0 AND health_score_snapshot <= 100", name="ck_statistics_health_score_snapshot_range"),
        CheckConstraint("emails_sent >= 0", name="ck_statistics_emails_sent_non_negative"),
        CheckConstraint("emails_received >= 0", name="ck_statistics_emails_received_non_negative"),
        CheckConstraint("replies_received >= 0", name="ck_statistics_replies_received_non_negative"),
        CheckConstraint("landed_inbox >= 0", name="ck_statistics_landed_inbox_non_negative"),
        CheckConstraint("landed_spam >= 0", name="ck_statistics_landed_spam_non_negative"),
        CheckConstraint("moved_from_spam >= 0", name="ck_statistics_moved_from_spam_non_negative"),
        CheckConstraint("bounced >= 0", name="ck_statistics_bounced_non_negative"),
        CheckConstraint("landed_promotions >= 0", name="ck_statistics_landed_promotions_non_negative"),
    )

    mailbox_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("mailboxes.id", ondelete="CASCADE"))
    date: Mapped[Date] = mapped_column(Date, index=True)

    emails_sent: Mapped[int] = mapped_column(Integer, default=0)
    emails_received: Mapped[int] = mapped_column(Integer, default=0)
    replies_received: Mapped[int] = mapped_column(Integer, default=0)
    landed_inbox: Mapped[int] = mapped_column(Integer, default=0)
    landed_spam: Mapped[int] = mapped_column(Integer, default=0)
    moved_from_spam: Mapped[int] = mapped_column(Integer, default=0)
    # Of messages that landed_inbox, how many Gmail additionally filed
    # under the Promotions tab — placement that's technically "inbox" but
    # functionally much closer to being ignored than Primary placement.
    landed_promotions: Mapped[int] = mapped_column(Integer, default=0)
    bounced: Mapped[int] = mapped_column(Integer, default=0)
    health_score_snapshot: Mapped[int] = mapped_column(Integer, default=100)
