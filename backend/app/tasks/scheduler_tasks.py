from __future__ import annotations

from datetime import date

from sqlalchemy import select

from app.celery_app import celery_app
from app.core.logging import get_logger
from app.db.session import get_sync_db
from app.models.mailbox import Mailbox, WarmupStatus
from app.models.statistic import Statistic
from app.services import warmup_engine

logger = get_logger(__name__)


@celery_app.task(name="app.tasks.scheduler_tasks.rollup_daily_statistics", bind=True, max_retries=3)
def rollup_daily_statistics(self):
    """Hourly: ensure every active mailbox has a Statistics row for today
    (creates an empty one if no activity yet) and snapshots the current
    health_score onto it. Actual counters are incremented in real time by
    warmup_engine/inbox_manager; this task just guarantees a row exists
    and keeps the snapshot fresh for the analytics endpoints/graphs.

    Uses the atomic upsert in statistics_service rather than
    check-then-insert: this task runs against every active mailbox
    while the sending/inbox worker queues are concurrently bumping
    counters on those same rows, so a plain SELECT-then-INSERT here
    would race against them exactly like it used to in
    warmup_engine/inbox_manager before those were fixed."""
    from app.services.statistics_service import upsert_statistic_snapshot

    db = get_sync_db()
    touched = 0
    try:
        mailboxes = db.execute(select(Mailbox).where(Mailbox.is_active.is_(True))).scalars().all()
        for mailbox in mailboxes:
            upsert_statistic_snapshot(db, mailbox.id, health_score_snapshot=mailbox.health_score)
            touched += 1
        logger.info("rollup_daily_statistics: touched=%s", touched)
        return {"touched": touched}
    finally:
        db.close()


@celery_app.task(name="app.tasks.scheduler_tasks.ramp_up_daily_limits", bind=True, max_retries=3)
def ramp_up_daily_limits(self):
    """Daily: nudge each running mailbox's daily send cap upward, per the
    standard warm-up 'ramp-up' pattern (start low, increase gradually)."""
    db = get_sync_db()
    ramped = 0
    try:
        mailboxes = db.execute(
            select(Mailbox).where(Mailbox.warmup_status == WarmupStatus.RUNNING, Mailbox.is_active.is_(True))
        ).scalars().all()
        for mailbox in mailboxes:
            warmup_engine.maybe_ramp_up_daily_limit(mailbox, db)
            ramped += 1
        logger.info("ramp_up_daily_limits: ramped=%s", ramped)
        return {"ramped": ramped}
    finally:
        db.close()


@celery_app.task(name="app.tasks.scheduler_tasks.purge_soft_deleted_users", bind=True, max_retries=3)
def purge_soft_deleted_users(self):
    """Daily: hard-deletes any user account past its 30-day GDPR
    soft-delete grace period. Cascades remove all owned mailboxes,
    threads, messages, statistics, and warm-up jobs."""
    from app.services.gdpr_service import purge_soft_deleted_users as _purge

    db = get_sync_db()
    try:
        purged = _purge(db)
        logger.info("purge_soft_deleted_users: purged=%s", purged)
        return {"purged": purged}
    finally:
        db.close()


@celery_app.task(name="app.tasks.scheduler_tasks.attempt_mailbox_recovery", bind=True, max_retries=3)
def attempt_mailbox_recovery(self):
    """Hourly: resumes any auto-paused mailbox whose cooldown has
    elapsed, at reduced volume. See services.anomaly_service for the
    full recovery policy — never touches a mailbox paused deliberately."""
    from app.services.anomaly_service import attempt_recovery

    db = get_sync_db()
    try:
        recovered = attempt_recovery(db)
        logger.info("attempt_mailbox_recovery: recovered=%s", recovered)
        return {"recovered": recovered}
    finally:
        db.close()
