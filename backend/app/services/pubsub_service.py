"""
Handles Gmail's push-notification side of inbox sync: given a mailbox and
a historyId from a Pub/Sub push notification, fetches what changed since
our last known historyId and routes any newly-labelled/moved messages we
already track (Message.gmail_message_id) into the same inbox_manager
pipeline that used to be driven by polling.

This *replaces* process_inbox_management's need to poll on a fixed
interval for mailboxes with an active watch(); process_inbox_management
still runs as a safety-net fallback (see its beat schedule) in case a
watch lapsed or a push notification was dropped — Pub/Sub push is
at-least-once but not guaranteed, so a slow-poll fallback is deliberate,
not redundant.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models.activity_log import ActivityLog
from app.models.mailbox import Mailbox
from app.models.message import Message
from app.services import inbox_manager
from app.services.gmail_service import GmailService
from app.services.token_service import credentials_from_mailbox

logger = get_logger(__name__)


def _log(db: Session, mailbox_id, action: str, status: str, detail: str = ""):
    db.add(ActivityLog(mailbox_id=mailbox_id, actor="pubsub_service", action=action, status=status, detail=detail[:2000]))
    db.commit()


def handle_push_notification(db: Session, email_address: str, new_history_id: str) -> int:
    """Returns the number of tracked messages re-processed as a result of
    this notification."""
    mailbox = db.execute(select(Mailbox).where(Mailbox.email_address == email_address)).scalar_one_or_none()
    if mailbox is None:
        logger.warning("Push notification for unknown mailbox %s", email_address)
        return 0

    if not mailbox.watch_history_id:
        # First notification since watch() was established — nothing to
        # diff against yet, just record the baseline.
        mailbox.watch_history_id = new_history_id
        db.commit()
        return 0

    try:
        creds = credentials_from_mailbox(mailbox)
        db.commit()
        gmail = GmailService(mailbox, creds)
        history = gmail.list_history(mailbox.watch_history_id)
    except Exception as exc:  # noqa: BLE001
        _log(db, mailbox.id, "pubsub.list_history", "failure", str(exc))
        logger.exception("Failed to list history for %s", email_address)
        return 0

    changed_gmail_ids: set[str] = set()
    for record in history:
        for key in ("labelsAdded", "labelsRemoved", "messagesAdded"):
            for entry in record.get(key, []):
                msg = entry.get("message", entry)
                gmail_id = msg.get("id")
                if gmail_id:
                    changed_gmail_ids.add(gmail_id)

    processed = 0
    if changed_gmail_ids:
        tracked = db.execute(
            select(Message).where(Message.gmail_message_id.in_(changed_gmail_ids), Message.to_mailbox_id == mailbox.id)
        ).scalars().all()
        for message in tracked:
            inbox_manager.process_inbound_message(db, message)
            processed += 1

    mailbox.watch_history_id = new_history_id
    db.commit()
    _log(db, mailbox.id, "pubsub.handle_notification", "success", f"processed={processed}")
    return processed
