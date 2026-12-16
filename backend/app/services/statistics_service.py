"""
Centralizes every write to the Statistic table behind a single atomic
INSERT ... ON CONFLICT DO UPDATE, instead of the check-then-insert
pattern ("SELECT ... ; if None: INSERT") that used to live separately in
warmup_engine.py and inbox_manager.py.

Why this matters: the Celery worker topology runs multiple concurrent
task instances (default concurrency=4 per queue — see
docker-compose.yml's celery_worker_sending/inbox/housekeeping). Two task
instances touching the same mailbox's stat row for the same day is a
completely normal occurrence (e.g. start_new_conversation bumping the
sender's emails_sent at the same moment process_inbox_management is
bumping that same mailbox's landed_inbox as a receiver). Under
check-then-insert, both can see "no row yet", both attempt INSERT, and
the second one raises IntegrityError against the (mailbox_id, date)
unique constraint — a real crash under real concurrency, not a
theoretical one. A single atomic upsert statement removes the race
window entirely; Postgres serializes conflicting inserts at the row
level instead of the application racing on a read-then-write.
"""
from __future__ import annotations

from datetime import date

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models.statistic import Statistic

_INCREMENTABLE_FIELDS = {
    "emails_sent", "emails_received", "replies_received",
    "landed_inbox", "landed_spam", "moved_from_spam",
    "landed_promotions", "bounced",
}


def bump_statistic(db: Session, mailbox_id, target_date: date | None = None, **increments: int) -> None:
    """Atomically adds `increments` to today's (or target_date's) row for
    mailbox_id, creating the row first if it doesn't exist yet — all in
    one statement, so there's no window where two callers can both
    decide "the row doesn't exist" and both try to create it."""
    if not increments:
        return
    unknown = set(increments) - _INCREMENTABLE_FIELDS
    if unknown:
        raise ValueError(f"bump_statistic: not incrementable fields: {unknown}")

    target_date = target_date or date.today()

    stmt = pg_insert(Statistic).values(mailbox_id=mailbox_id, date=target_date, **increments)
    stmt = stmt.on_conflict_do_update(
        index_elements=[Statistic.mailbox_id, Statistic.date],
        set_={field: Statistic.__table__.c[field] + stmt.excluded[field] for field in increments},
    )
    db.execute(stmt)
    db.commit()


def upsert_statistic_snapshot(db: Session, mailbox_id, target_date: date | None = None, **fields) -> None:
    """Atomically sets (last-write-wins, not incremented) fields on
    today's row for mailbox_id, creating it first if needed — used for
    non-cumulative fields like health_score_snapshot."""
    if not fields:
        return
    target_date = target_date or date.today()

    stmt = pg_insert(Statistic).values(mailbox_id=mailbox_id, date=target_date, **fields)
    stmt = stmt.on_conflict_do_update(
        index_elements=[Statistic.mailbox_id, Statistic.date],
        set_={field: stmt.excluded[field] for field in fields},
    )
    db.execute(stmt)
    db.commit()
