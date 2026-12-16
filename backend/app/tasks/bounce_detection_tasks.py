from __future__ import annotations

from sqlalchemy import select

from app.celery_app import celery_app
from app.core.logging import get_logger
from app.db.session import get_sync_db
from app.models.activity_log import ActivityLog
from app.models.mailbox import Mailbox, WarmupStatus
from app.services.gmail_service import GmailService
from app.services.token_service import credentials_from_mailbox

logger = get_logger(__name__)

_DSN_QUERY = 'from:mailer-daemon OR from:postmaster OR subject:"Delivery Status Notification" OR subject:"Undelivered Mail"'


@celery_app.task(name="app.tasks.bounce_detection_tasks.detect_bounces", bind=True, max_retries=3)
def detect_bounces(self):
    """Every 30 minutes: scans each running mailbox's own inbox for
    delivery-status-notification messages from the last day and matches
    them against our tracked outbound messages — see
    services/bounce_detection_service.py for the matching logic itself."""
    from app.services.bounce_detection_service import process_bounce_candidates

    db = get_sync_db()
    total_recorded = 0
    try:
        mailboxes = db.execute(
            select(Mailbox).where(Mailbox.warmup_status == WarmupStatus.RUNNING, Mailbox.is_active.is_(True))
        ).scalars().all()

        for mailbox in mailboxes:
            try:
                creds = credentials_from_mailbox(mailbox)
                db.commit()
                gmail = GmailService(mailbox, creds)
                candidates = gmail.list_recent_messages(query=_DSN_QUERY, max_results=20)
                full_messages = [gmail.get_message(c["id"]) for c in candidates]
                recorded = process_bounce_candidates(db, mailbox.id, full_messages)
                total_recorded += recorded
                if recorded:
                    db.add(ActivityLog(mailbox_id=mailbox.id, actor="bounce_detection_tasks",
                                        action="bounce.recorded", status="success", detail=f"count={recorded}"))
                    db.commit()
            except Exception as exc:  # noqa: BLE001
                logger.exception("Bounce detection failed for %s", mailbox.email_address)
                db.add(ActivityLog(mailbox_id=mailbox.id, actor="bounce_detection_tasks",
                                    action="bounce.scan", status="failure", detail=str(exc)[:2000]))
                db.commit()

        logger.info("detect_bounces: recorded=%s", total_recorded)
        return {"recorded": total_recorded}
    finally:
        db.close()
