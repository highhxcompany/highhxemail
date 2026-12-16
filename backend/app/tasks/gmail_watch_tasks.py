from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.celery_app import celery_app
from app.core.config import settings
from app.core.logging import get_logger
from app.db.session import get_sync_db
from app.models.activity_log import ActivityLog
from app.models.mailbox import Mailbox, WarmupStatus
from app.services.gmail_service import GmailService
from app.services.token_service import credentials_from_mailbox

logger = get_logger(__name__)


def _log(db, mailbox_id, action: str, status: str, detail: str = ""):
    db.add(ActivityLog(mailbox_id=mailbox_id, actor="gmail_watch_tasks", action=action, status=status, detail=detail[:2000]))
    db.commit()


def _start_watch(db, mailbox: Mailbox) -> bool:
    if not settings.GOOGLE_PUBSUB_TOPIC:
        return False  # push notifications not configured; polling fallback covers us
    try:
        creds = credentials_from_mailbox(mailbox)
        db.commit()
        gmail = GmailService(mailbox, creds)
        result = gmail.watch(settings.GOOGLE_PUBSUB_TOPIC, label_filter=["INBOX"])
        mailbox.watch_history_id = str(result.get("historyId"))
        expiration_ms = int(result.get("expiration", 0))
        if expiration_ms:
            mailbox.watch_expires_at = datetime.fromtimestamp(expiration_ms / 1000, tz=timezone.utc).isoformat()
        db.commit()
        _log(db, mailbox.id, "gmail.watch", "success", f"expires={mailbox.watch_expires_at}")
        return True
    except Exception as exc:  # noqa: BLE001
        _log(db, mailbox.id, "gmail.watch", "failure", str(exc))
        logger.exception("Failed to start watch for %s", mailbox.email_address)
        return False


@celery_app.task(name="app.tasks.gmail_watch_tasks.renew_expiring_watches", bind=True, max_retries=3)
def renew_expiring_watches(self):
    """Daily: (re)establish Gmail watch() for every running mailbox whose
    subscription is missing or expiring within 24h. No-ops entirely if
    GOOGLE_PUBSUB_TOPIC isn't configured (polling-only deployments)."""
    if not settings.GOOGLE_PUBSUB_TOPIC:
        logger.info("renew_expiring_watches: GOOGLE_PUBSUB_TOPIC not set, skipping (polling fallback active)")
        return {"renewed": 0, "skipped_no_topic": True}

    db = get_sync_db()
    renewed = 0
    try:
        mailboxes = db.execute(
            select(Mailbox).where(Mailbox.warmup_status == WarmupStatus.RUNNING, Mailbox.is_active.is_(True))
        ).scalars().all()
        soon = datetime.now(timezone.utc) + timedelta(hours=24)

        for mailbox in mailboxes:
            needs_renewal = mailbox.watch_expires_at is None
            if mailbox.watch_expires_at:
                try:
                    expires = datetime.fromisoformat(mailbox.watch_expires_at)
                    needs_renewal = expires <= soon
                except ValueError:
                    needs_renewal = True

            if needs_renewal and _start_watch(db, mailbox):
                renewed += 1

        logger.info("renew_expiring_watches: renewed=%s", renewed)
        return {"renewed": renewed}
    finally:
        db.close()
