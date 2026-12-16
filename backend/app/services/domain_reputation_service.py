"""
Computes reputation at the DOMAIN level, aggregated across every mailbox
sending from that domain — distinct from Mailbox.health_score, which is
per-mailbox. See DomainReputation's docstring for why this matters: a
domain with several healthy mailboxes and one troubled one should surface
that risk at the domain level even while individual mailboxes still look
fine one at a time.

Weighting: each mailbox contributes to the domain average weighted by its
own send volume over the window, so a high-volume struggling mailbox
correctly drags the domain score down more than a low-volume one would —
a simple unweighted average of health scores would understate risk from
the mailbox actually doing the most sending.
"""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models.domain_reputation import DomainReputation, DomainReputationHistory
from app.models.mailbox import Mailbox
from app.models.statistic import Statistic

REPUTATION_WINDOW_DAYS = 7


def extract_domain(email_address: str) -> str:
    return email_address.rsplit("@", 1)[-1].lower()


def all_domains(db: Session) -> list[str]:
    mailboxes = db.execute(select(Mailbox.email_address).where(Mailbox.is_active.is_(True))).scalars().all()
    return sorted({extract_domain(addr) for addr in mailboxes})


def compute_domain_reputation(db: Session, domain: str) -> dict:
    """Pure computation (no writes) — returns the aggregate numbers for
    `domain` over the trailing window. Split from the upsert so the
    computation itself is trivially unit-testable without touching
    DomainReputation rows."""
    mailboxes = db.execute(select(Mailbox).where(Mailbox.is_active.is_(True))).scalars().all()
    domain_mailbox_ids = [m.id for m in mailboxes if extract_domain(m.email_address) == domain]

    if not domain_mailbox_ids:
        return {"domain": domain, "mailbox_count": 0, "reputation_score": 100, "avg_inbox_rate": 0.0, "avg_spam_rate": 0.0}

    since = date.today() - timedelta(days=REPUTATION_WINDOW_DAYS)
    stats = db.execute(
        select(Statistic).where(Statistic.mailbox_id.in_(domain_mailbox_ids), Statistic.date >= since)
    ).scalars().all()

    total_landed = sum(s.landed_inbox + s.landed_spam for s in stats)
    total_sent = sum(s.emails_sent for s in stats)
    total_bounced = sum(s.bounced for s in stats)

    if total_landed == 0:
        inbox_rate = 0.0
        spam_rate = 0.0
    else:
        inbox_rate = round(100 * sum(s.landed_inbox for s in stats) / total_landed, 2)
        spam_rate = round(100 * sum(s.landed_spam for s in stats) / total_landed, 2)

    bounce_rate = (total_bounced / total_sent) if total_sent else 0.0

    # Volume-weighted average of the member mailboxes' current health
    # scores, so a high-volume troubled mailbox drags the domain down
    # more than a low-volume one — see module docstring.
    mailbox_by_id = {m.id: m for m in mailboxes}
    sent_by_mailbox: dict = {}
    for s in stats:
        sent_by_mailbox[s.mailbox_id] = sent_by_mailbox.get(s.mailbox_id, 0) + s.emails_sent

    weighted_sum = 0.0
    weight_total = 0
    for mailbox_id in domain_mailbox_ids:
        mailbox = mailbox_by_id[mailbox_id]
        weight = max(1, sent_by_mailbox.get(mailbox_id, 0))  # never zero-weight a mailbox entirely
        weighted_sum += mailbox.health_score * weight
        weight_total += weight

    reputation_score = round(weighted_sum / weight_total) if weight_total else 100
    # A hard penalty on top of the weighted average for bounce activity —
    # bounces are a much stronger deliverability signal than inbox/spam
    # placement alone, and should move the domain score even if
    # individual mailbox health scores haven't caught up yet.
    if bounce_rate > 0.05:
        reputation_score = max(0, reputation_score - 25)
    elif bounce_rate > 0.02:
        reputation_score = max(0, reputation_score - 10)

    return {
        "domain": domain,
        "mailbox_count": len(domain_mailbox_ids),
        "reputation_score": max(0, min(100, reputation_score)),
        "avg_inbox_rate": inbox_rate,
        "avg_spam_rate": spam_rate,
    }


def upsert_domain_reputation(db: Session, domain: str) -> DomainReputation:
    """Atomic upsert (INSERT ... ON CONFLICT DO UPDATE) for both the
    current-snapshot row and today's history row — the same race class
    fixed in statistics_service.py applies here too if domain recompute
    is ever triggered concurrently (scheduled + manual admin trigger,
    for instance)."""
    computed = compute_domain_reputation(db, domain)

    stmt = pg_insert(DomainReputation).values(
        domain=domain,
        mailbox_count=computed["mailbox_count"],
        reputation_score=computed["reputation_score"],
        avg_inbox_rate=computed["avg_inbox_rate"],
        avg_spam_rate=computed["avg_spam_rate"],
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=[DomainReputation.domain],
        set_={
            "mailbox_count": stmt.excluded.mailbox_count,
            "reputation_score": stmt.excluded.reputation_score,
            "avg_inbox_rate": stmt.excluded.avg_inbox_rate,
            "avg_spam_rate": stmt.excluded.avg_spam_rate,
        },
    )
    db.execute(stmt)
    db.commit()

    today = date.today()
    hist_stmt = pg_insert(DomainReputationHistory).values(
        domain=domain,
        date=today,
        mailbox_count=computed["mailbox_count"],
        reputation_score=computed["reputation_score"],
        avg_inbox_rate=computed["avg_inbox_rate"],
        avg_spam_rate=computed["avg_spam_rate"],
    )
    hist_stmt = hist_stmt.on_conflict_do_update(
        index_elements=[DomainReputationHistory.domain, DomainReputationHistory.date],
        set_={
            "mailbox_count": hist_stmt.excluded.mailbox_count,
            "reputation_score": hist_stmt.excluded.reputation_score,
            "avg_inbox_rate": hist_stmt.excluded.avg_inbox_rate,
            "avg_spam_rate": hist_stmt.excluded.avg_spam_rate,
        },
    )
    db.execute(hist_stmt)
    db.commit()

    return db.execute(select(DomainReputation).where(DomainReputation.domain == domain)).scalar_one()


def recompute_all_domain_reputations(db: Session) -> int:
    domains = all_domains(db)
    for domain in domains:
        upsert_domain_reputation(db, domain)
    return len(domains)
