"""
Runs against every *authorized receiver* mailbox for a pending inbound
message: checks whether Gmail placed the message in Inbox or Spam
(rescuing it from Spam if needed), detects which category tab (if any)
it landed under, then marks it read/starred/important and records the
outcome onto the Message + rolls it into daily Statistics.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models.activity_log import ActivityLog
from app.models.mailbox import Mailbox
from app.models.message import Message, MessageFolder
from app.services.gmail_service import GmailService
from app.services.token_service import credentials_from_mailbox

logger = get_logger(__name__)

# Gmail's inbox-category labels (the tabs: Primary/Social/Promotions/
# Updates/Forums). A message can carry INBOX plus one of these
# simultaneously — the tab is a filtered view, not a separate folder.
_CATEGORY_LABELS = {
    "CATEGORY_PERSONAL": "primary",
    "CATEGORY_SOCIAL": "social",
    "CATEGORY_PROMOTIONS": "promotions",
    "CATEGORY_UPDATES": "updates",
    "CATEGORY_FORUMS": "forums",
}


def _log(db: Session, mailbox_id, action: str, status: str, detail: str = ""):
    db.add(ActivityLog(mailbox_id=mailbox_id, actor="inbox_manager", action=action, status=status, detail=detail[:2000]))
    db.commit()


def _extract_category(label_ids: list[str]) -> str | None:
    for label, category in _CATEGORY_LABELS.items():
        if label in label_ids:
            return category
    return None


def process_inbound_message(db: Session, message: Message) -> None:
    if not message.gmail_message_id:
        return

    receiver = db.get(Mailbox, message.to_mailbox_id)
    if receiver is None:
        return

    try:
        creds = credentials_from_mailbox(receiver)
        db.commit()
        gmail = GmailService(receiver, creds)
    except Exception as exc:  # noqa: BLE001
        _log(db, receiver.id, "credentials.refresh", "failure", str(exc))
        logger.exception("Could not build Gmail client for %s", receiver.email_address)
        return

    try:
        label_ids = gmail.get_label_ids(message.gmail_message_id)
    except Exception as exc:  # noqa: BLE001
        _log(db, receiver.id, "gmail.check_folder", "failure", str(exc))
        logger.exception("Could not check folder for message %s", message.gmail_message_id)
        return

    in_spam = "SPAM" in label_ids
    if in_spam:
        try:
            gmail.move_to_inbox(message.gmail_message_id)
            message.folder = MessageFolder.INBOX
            message.moved_from_spam = True
            # Rescued into INBOX with no category label yet applied by
            # Gmail's classifier — re-checking would cost another read
            # call for a value that will settle on its own; leave
            # category unset for a rescued message rather than guessing.
            _log(db, receiver.id, "gmail.move_to_inbox", "success", f"message={message.gmail_message_id}")
        except Exception as exc:  # noqa: BLE001
            message.folder = MessageFolder.SPAM
            _log(db, receiver.id, "gmail.move_to_inbox", "failure", str(exc))
            logger.exception("Could not rescue message %s from spam", message.gmail_message_id)
    else:
        message.folder = MessageFolder.INBOX
        message.gmail_category = _extract_category(label_ids)

    try:
        gmail.mark_as_read(message.gmail_message_id)
        message.is_read = True
        gmail.star(message.gmail_message_id)
        message.is_starred = True
        gmail.mark_important(message.gmail_message_id)
        message.is_important = True
        _log(db, receiver.id, "gmail.tag_message", "success", f"message={message.gmail_message_id}")
    except Exception as exc:  # noqa: BLE001
        _log(db, receiver.id, "gmail.tag_message", "failure", str(exc))
        logger.exception("Could not tag message %s", message.gmail_message_id)

    db.add(message)
    db.commit()

    _roll_up_folder_stat(db, receiver.id, message)
    _recompute_health_score(db, receiver)


def _roll_up_folder_stat(db: Session, mailbox_id, message: Message) -> None:
    """Race-free: builds the increments dict, then delegates to the
    atomic upsert in statistics_service instead of a check-then-insert
    (see that module's docstring — this exact call site, running
    concurrently with warmup_engine's stat bumps for the same mailbox on
    the same day, is precisely the scenario that used to crash)."""
    from app.services.statistics_service import bump_statistic

    increments: dict[str, int] = {}
    if message.folder == MessageFolder.INBOX:
        increments["landed_inbox"] = 1
        if message.moved_from_spam:
            increments["moved_from_spam"] = 1
        if message.gmail_category == "promotions":
            increments["landed_promotions"] = 1
    elif message.folder == MessageFolder.SPAM:
        increments["landed_spam"] = 1

    if increments:
        bump_statistic(db, mailbox_id, **increments)


def _recompute_health_score(db: Session, mailbox: Mailbox) -> None:
    """Heuristic 0-100 score: inbox placement rate over the trailing 7 days,
    penalized for spam landings and Promotions-tab placement, bonused for
    reply activity. This is a documented heuristic, not an official
    Gmail/Google metric.

    Anomaly detection (sharp-drop webhook + auto-pause below a hard
    floor) is delegated to services.anomaly_service, which also owns the
    automatic-recovery half of the same loop — see that module."""
    from datetime import date, timedelta

    from sqlalchemy import select

    from app.models.statistic import Statistic
    from app.models.user import User
    from app.models.webhook import WebhookEvent
    from app.services.anomaly_service import detect_and_auto_pause
    from app.services.webhook_service import enqueue_event

    since = date.today() - timedelta(days=7)
    stats = db.execute(
        select(Statistic).where(Statistic.mailbox_id == mailbox.id, Statistic.date >= since)
    ).scalars().all()

    total_landed = sum(s.landed_inbox + s.landed_spam for s in stats)
    total_replies = sum(s.replies_received for s in stats)
    total_promotions = sum(s.landed_promotions for s in stats)

    if total_landed == 0:
        score = 100
    else:
        inbox_rate = sum(s.landed_inbox for s in stats) / total_landed
        promotions_penalty = min(15, round(10 * total_promotions / total_landed))
        reply_bonus = min(10, total_replies)
        score = round(inbox_rate * 90 + reply_bonus) - promotions_penalty
        score = max(0, min(100, score))

    previous_score = mailbox.health_score
    mailbox.health_score = score
    db.add(mailbox)
    db.commit()

    ANOMALY_DROP_THRESHOLD = 25   # points dropped in one recompute
    AUTO_PAUSE_FLOOR = 30          # score below which we stop sending entirely

    score_dropped_sharply = (previous_score - score) >= ANOMALY_DROP_THRESHOLD
    owner = db.get(User, mailbox.owner_id)

    if score_dropped_sharply and owner:
        enqueue_event(db, owner.id, WebhookEvent.MAILBOX_HEALTH_DROPPED, {
            "mailbox_id": str(mailbox.id),
            "email_address": mailbox.email_address,
            "previous_score": previous_score,
            "new_score": score,
        })
        _log(db, mailbox.id, "anomaly_detection", "detected",
             f"health score dropped {previous_score}->{score}")

    detect_and_auto_pause(db, mailbox, AUTO_PAUSE_FLOOR)
