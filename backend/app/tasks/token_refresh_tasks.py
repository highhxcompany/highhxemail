from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.celery_app import celery_app
from app.core.logging import get_logger
from app.db.session import get_sync_db
from app.models.activity_log import ActivityLog
from app.models.mailbox import Mailbox
from app.services.token_service import credentials_from_mailbox

logger = get_logger(__name__)


@celery_app.task(name="app.tasks.token_refresh_tasks.refresh_expiring_tokens", bind=True, max_retries=3)
def refresh_expiring_tokens(self):
    """Proactively refreshes any Gmail access token expiring within the
    next 30 minutes, so warm-up/reply tasks never block on a synchronous
    refresh mid-cycle."""
    db = get_sync_db()
    refreshed, failed = 0, 0
    try:
        mailboxes = db.execute(select(Mailbox).where(Mailbox.is_active.is_(True))).scalars().all()
        soon = datetime.now(timezone.utc) + timedelta(minutes=30)

        for mailbox in mailboxes:
            expires_at = None
            if mailbox.access_token_expires_at:
                try:
                    expires_at = datetime.fromisoformat(mailbox.access_token_expires_at)
                except ValueError:
                    expires_at = None

            if expires_at is not None and expires_at > soon:
                continue  # not expiring soon, skip

            try:
                credentials_from_mailbox(mailbox)  # refreshes + mutates in place
                db.commit()
                refreshed += 1
                db.add(ActivityLog(
                    mailbox_id=mailbox.id, actor="token_refresh_tasks", action="oauth.refresh",
                    status="success", detail="proactive refresh",
                ))
                db.commit()
            except Exception as exc:  # noqa: BLE001
                failed += 1
                logger.exception("Failed to refresh token for %s", mailbox.email_address)
                db.add(ActivityLog(
                    mailbox_id=mailbox.id, actor="token_refresh_tasks", action="oauth.refresh",
                    status="failure", detail=str(exc)[:2000],
                ))
                db.commit()

        logger.info("refresh_expiring_tokens: refreshed=%s failed=%s", refreshed, failed)
        return {"refreshed": refreshed, "failed": failed}
    finally:
        db.close()
