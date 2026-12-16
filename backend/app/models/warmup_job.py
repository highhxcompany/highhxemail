from __future__ import annotations

import enum
import uuid

from sqlalchemy import CheckConstraint, Enum, ForeignKey, Integer
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPkMixin


class JobStatus(str, enum.Enum):
    ACTIVE = "active"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"


class WarmupJob(Base, UUIDPkMixin, TimestampMixin):
    """One row per warm-up 'campaign' attached to a mailbox; the periodic
    Celery beat task uses active jobs to decide which mailboxes are eligible
    for the next send cycle."""
    __tablename__ = "warmup_jobs"
    __table_args__ = (
        CheckConstraint("emails_sent_total >= 0", name="ck_warmup_jobs_emails_sent_total_non_negative"),
        CheckConstraint("target_daily_volume >= 0", name="ck_warmup_jobs_target_daily_volume_non_negative"),
    )

    mailbox_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("mailboxes.id", ondelete="CASCADE"), index=True)
    status: Mapped[JobStatus] = mapped_column(Enum(JobStatus, name="job_status", values_callable=lambda obj: [e.value for e in obj]), default=JobStatus.ACTIVE)
    emails_sent_total: Mapped[int] = mapped_column(Integer, default=0)
    target_daily_volume: Mapped[int] = mapped_column(Integer, default=5)

    mailbox: Mapped["Mailbox"] = relationship(back_populates="warmup_jobs")  # noqa: F821
