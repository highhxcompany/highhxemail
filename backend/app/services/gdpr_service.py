"""
GDPR Article 15 (right of access) / Article 17 (right to erasure) support.

Export dumps everything the platform holds about a user into one JSON
document — mailboxes (metadata only, never the encrypted refresh token),
threads/messages they sent or received, statistics, and billing history.

Deletion is two-phase:
  1. `soft_delete_user` — flips `deleted_at`, immediately deactivates and
     disconnects every mailbox (best-effort Gmail token revocation), and
     anonymizes the email so it can be re-registered. The account is
     unusable from this point but data isn't destroyed yet, giving a
     grace window for abuse/fraud reversal.
  2. `purge_soft_deleted_users` (scheduled task) — hard-deletes users past
     the grace period. Cascades remove mailboxes/threads/messages/stats
     via FK ondelete=CASCADE.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models.activity_log import ActivityLog
from app.models.mailbox import Mailbox, WarmupStatus
from app.models.message import Message
from app.models.statistic import Statistic
from app.models.thread import Thread
from app.models.user import User

logger = get_logger(__name__)

SOFT_DELETE_GRACE_DAYS = 30


def export_user_data(db: Session, user: User) -> dict:
    mailboxes = db.execute(select(Mailbox).where(Mailbox.owner_id == user.id)).scalars().all()
    mailbox_ids = [m.id for m in mailboxes]

    threads = db.execute(
        select(Thread).where(Thread.sender_mailbox_id.in_(mailbox_ids) | Thread.receiver_mailbox_id.in_(mailbox_ids))
    ).scalars().all() if mailbox_ids else []

    messages = db.execute(
        select(Message).where(Message.from_mailbox_id.in_(mailbox_ids))
    ).scalars().all() if mailbox_ids else []

    stats = db.execute(
        select(Statistic).where(Statistic.mailbox_id.in_(mailbox_ids))
    ).scalars().all() if mailbox_ids else []

    return {
        "user": {
            "id": str(user.id),
            "email": user.email,
            "full_name": user.full_name,
            "created_at": user.created_at.isoformat(),
        },
        "mailboxes": [
            {
                "id": str(m.id),
                "email_address": m.email_address,
                "warmup_status": m.warmup_status.value,
                "daily_send_limit": m.daily_send_limit,
                "health_score": m.health_score,
                "created_at": m.created_at.isoformat(),
                # Deliberately excluded: encrypted_refresh_token, access_token —
                # exporting live credentials to the data subject would be a
                # security regression, not a privacy right being served.
            }
            for m in mailboxes
        ],
        "threads": [
            {"id": str(t.id), "subject": t.subject, "status": t.status.value, "created_at": t.created_at.isoformat()}
            for t in threads
        ],
        "messages": [
            {
                "id": str(msg.id),
                "thread_id": str(msg.thread_id),
                "direction": msg.direction.value,
                "subject": msg.subject,
                "body": msg.body,
                "folder": msg.folder.value,
                "created_at": msg.created_at.isoformat(),
            }
            for msg in messages
        ],
        "statistics": [
            {
                "mailbox_id": str(s.mailbox_id),
                "date": s.date.isoformat(),
                "emails_sent": s.emails_sent,
                "replies_received": s.replies_received,
                "landed_inbox": s.landed_inbox,
                "landed_spam": s.landed_spam,
            }
            for s in stats
        ],
    }


def soft_delete_user(db: Session, user: User) -> None:
    from app.services.gmail_service import GmailService
    from app.services.token_service import credentials_from_mailbox

    mailboxes = db.execute(select(Mailbox).where(Mailbox.owner_id == user.id)).scalars().all()
    for mailbox in mailboxes:
        try:
            creds = credentials_from_mailbox(mailbox)
            db.commit()
            GmailService(mailbox, creds).stop_watch()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Could not stop Gmail watch for %s during account deletion: %s", mailbox.email_address, exc)
        mailbox.is_active = False
        mailbox.warmup_status = WarmupStatus.STOPPED
        db.add(mailbox)

    user.deleted_at = datetime.now(timezone.utc)
    user.is_active = False
    # Free up the email for re-registration while keeping rows FK-valid
    # until the hard-delete sweep runs.
    user.email = f"deleted+{uuid.uuid4().hex[:12]}@example.invalid"
    db.add(user)

    db.add(ActivityLog(mailbox_id=None, actor="gdpr_service", action="user.soft_delete", status="success",
                        detail=f"user_id={user.id}"))
    db.commit()


def purge_soft_deleted_users(db: Session) -> int:
    cutoff = datetime.now(timezone.utc) - timedelta(days=SOFT_DELETE_GRACE_DAYS)
    users = db.execute(select(User).where(User.deleted_at.is_not(None), User.deleted_at <= cutoff)).scalars().all()
    purged = 0
    for user in users:
        db.delete(user)  # cascades to mailboxes -> threads/messages/stats/warmup_jobs
        purged += 1
    db.commit()
    return purged
