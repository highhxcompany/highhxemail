from __future__ import annotations

from datetime import date as date_type

from sqlalchemy import CheckConstraint, Date, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPkMixin


class DomainReputation(Base, UUIDPkMixin, TimestampMixin):
    """Current reputation snapshot for a sending DOMAIN (e.g.
    'acmecorp.com'), aggregated across every mailbox at that domain —
    distinct from Mailbox.health_score, which is per-mailbox. A domain
    with ten mostly-healthy mailboxes and one badly-behaving one should
    show that badly-behaving mailbox's damage at the domain level even
    though the other nine still look individually fine; this is what
    lets an agency see "this client's domain is at risk" as a single
    number instead of scanning every mailbox by hand.

    Recomputed by services.domain_reputation_service, scheduled via
    tasks.domain_reputation_tasks.recompute_domain_reputations.
    """
    __tablename__ = "domain_reputations"
    __table_args__ = (
        UniqueConstraint("domain", name="uq_domain_reputations_domain"),
        CheckConstraint("reputation_score >= 0 AND reputation_score <= 100", name="ck_domain_reputations_score_range"),
        CheckConstraint("mailbox_count >= 0", name="ck_domain_reputations_mailbox_count_non_negative"),
    )

    domain: Mapped[str] = mapped_column(String(255), index=True)
    reputation_score: Mapped[int] = mapped_column(Integer, default=100)
    mailbox_count: Mapped[int] = mapped_column(Integer, default=0)
    avg_inbox_rate: Mapped[float] = mapped_column(Numeric(5, 2), default=0)
    avg_spam_rate: Mapped[float] = mapped_column(Numeric(5, 2), default=0)


class DomainReputationHistory(Base, UUIDPkMixin, TimestampMixin):
    """Daily snapshot of DomainReputation, so a domain's trend can be
    plotted over days/weeks rather than only showing the current value —
    the same relationship Statistic has to Mailbox.health_score."""
    __tablename__ = "domain_reputation_history"
    __table_args__ = (
        UniqueConstraint("domain", "date", name="uq_domain_reputation_history_domain_date"),
        CheckConstraint("reputation_score >= 0 AND reputation_score <= 100", name="ck_domain_reputation_history_score_range"),
    )

    domain: Mapped[str] = mapped_column(String(255), index=True)
    date: Mapped[date_type] = mapped_column(Date, index=True)
    reputation_score: Mapped[int] = mapped_column(Integer, default=100)
    mailbox_count: Mapped[int] = mapped_column(Integer, default=0)
    avg_inbox_rate: Mapped[float] = mapped_column(Numeric(5, 2), default=0)
    avg_spam_rate: Mapped[float] = mapped_column(Numeric(5, 2), default=0)
