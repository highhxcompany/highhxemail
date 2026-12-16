"""
Detects bounces by scanning a SENDER mailbox's own inbox for delivery
status notifications (DSNs) — bounces don't arrive as a webhook or a
synchronous send-time error; they show up later as a new message from
Gmail's own mailer-daemon, in the sender's inbox, referencing the
original message. This module is split deliberately into:

  - pure parsing/matching functions (is_dsn_message,
    extract_referenced_message_id, match_bounce_to_message) that take
    already-fetched Gmail message dicts and need no network access —
    fully unit-testable with fixture data.
  - the Gmail-calling task wrapper (tasks/bounce_detection_tasks.py)
    that fetches candidates via GmailService and hands them to the pure
    functions above.
"""
from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.message import Message

_DSN_SENDER_PATTERNS = (
    "mailer-daemon@",
    "postmaster@",
    "mail delivery subsystem",
)
_DSN_SUBJECT_PATTERNS = (
    "delivery status notification",
    "undelivered mail",
    "returned to sender",
    "delivery failure",
    "failure notice",
)

_MESSAGE_ID_RE = re.compile(r"Message-ID:\s*<?([^\s>]+)>?", re.IGNORECASE)


def is_dsn_message(subject: str, from_header: str) -> bool:
    subject_l = (subject or "").lower()
    from_l = (from_header or "").lower()
    return any(p in from_l for p in _DSN_SENDER_PATTERNS) or any(p in subject_l for p in _DSN_SUBJECT_PATTERNS)


def _gmail_header(headers: list[dict], name: str) -> str | None:
    for h in headers:
        if h.get("name", "").lower() == name.lower():
            return h.get("value")
    return None


def extract_referenced_message_id(gmail_message: dict) -> str | None:
    """Pulls the original message's Message-ID out of a DSN. Tries the
    structured References/In-Reply-To headers first (present when Gmail
    threads the bounce against the original), then falls back to
    regex-scanning the DSN body text for an embedded 'Message-ID:' line
    (the RFC 3464 machine-readable part most bounce senders include)."""
    payload = gmail_message.get("payload", {})
    headers = payload.get("headers", [])

    for header_name in ("References", "In-Reply-To"):
        value = _gmail_header(headers, header_name)
        if value:
            return value.strip().strip("<>").split()[0].strip("<>")

    snippet = gmail_message.get("snippet", "")
    body_data = payload.get("body", {}).get("data", "")
    haystack = snippet + " " + body_data
    match = _MESSAGE_ID_RE.search(haystack)
    if match:
        return match.group(1)

    return None


def match_bounce_to_message(db: Session, referenced_message_id: str | None, sender_mailbox_id) -> Message | None:
    """Our stored Message.gmail_message_id is Gmail's internal message
    id (from the send API response), not the RFC822 Message-ID header a
    DSN references — so exact string matching against gmail_message_id
    only works when the DSN quotes Gmail's id directly (common when
    Gmail itself generates the bounce for another Gmail recipient, which
    is the primary case this warm-up product needs to handle since both
    ends are Gmail accounts)."""
    if not referenced_message_id:
        return None
    return db.execute(
        select(Message).where(
            Message.gmail_message_id == referenced_message_id,
            Message.from_mailbox_id == sender_mailbox_id,
        )
    ).scalar_one_or_none()


def record_bounce(db: Session, message: Message) -> None:
    from app.services.statistics_service import bump_statistic

    if message.bounced:
        return  # already recorded, don't double-count
    message.bounced = True
    db.add(message)
    db.commit()
    bump_statistic(db, message.from_mailbox_id, bounced=1)


def process_bounce_candidates(db: Session, sender_mailbox_id, dsn_messages: list[dict]) -> int:
    """Given already-fetched Gmail message dicts (format=full) that
    matched a DSN search query, finds and records any that reference one
    of our tracked outbound messages. Returns the number newly recorded."""
    recorded = 0
    for gmail_msg in dsn_messages:
        payload = gmail_msg.get("payload", {})
        headers = payload.get("headers", [])
        subject = _gmail_header(headers, "Subject") or ""
        from_header = _gmail_header(headers, "From") or ""

        if not is_dsn_message(subject, from_header):
            continue

        referenced_id = extract_referenced_message_id(gmail_msg)
        message = match_bounce_to_message(db, referenced_id, sender_mailbox_id)
        if message is not None:
            record_bounce(db, message)
            recorded += 1

    return recorded
