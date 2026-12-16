"""
Core warm-up business logic, called from Celery tasks (tasks/warmup_tasks.py).
Kept framework-agnostic (plain SQLAlchemy Session) so it's unit-testable
without spinning up Celery.
"""
from __future__ import annotations

import hashlib
import random
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.logging import get_logger
from app.models.activity_log import ActivityLog
from app.models.mailbox import Mailbox, WarmupStatus
from app.models.message import Message, MessageDirection, MessageFolder
from app.models.statistic import Statistic
from app.models.thread import Thread, ThreadStatus
from app.services import template_engine
from app.services.gmail_service import GmailService
from app.services.token_service import credentials_from_mailbox

logger = get_logger(__name__)


def _log(db: Session, mailbox_id, actor: str, action: str, status: str, detail: str = ""):
    db.add(ActivityLog(mailbox_id=mailbox_id, actor=actor, action=action, status=status, detail=detail[:2000]))
    db.commit()


def _mailbox_window_offset_hours(mailbox_id) -> float:
    """Deterministic per-mailbox jitter (derived from the mailbox's own
    UUID, not randomized per call) so every mailbox doesn't share the
    exact same working-hour window — real senders don't all start their
    day at the same minute. Stable across calls/restarts since it's a
    pure function of the id, not stored state."""
    jitter_range = settings.WARMUP_PER_MAILBOX_WINDOW_JITTER_HOURS
    if jitter_range <= 0:
        return 0.0
    # Stable, cheap hash -> [-jitter_range, +jitter_range)
    h = int(hashlib.sha256(str(mailbox_id).encode()).hexdigest(), 16)
    fraction = (h % 10_000) / 10_000  # deterministic float in [0, 1)
    return (fraction * 2 - 1) * jitter_range


def is_within_working_window(mailbox: Mailbox | None = None, now: datetime | None = None) -> bool:
    """Randomized-but-bounded working hours + reduced weekend activity,
    shifted by a small deterministic per-mailbox offset so a pool of
    mailboxes doesn't all wake up and go quiet at the exact same minute."""
    now = now or datetime.now(timezone.utc)
    offset = _mailbox_window_offset_hours(mailbox.id) if mailbox is not None else 0.0
    hour_with_offset = now.hour + now.minute / 60.0 - offset
    hour_ok = settings.WARMUP_WORKING_HOUR_START <= hour_with_offset < settings.WARMUP_WORKING_HOUR_END
    if not hour_ok:
        return False
    if now.weekday() >= 5:  # Sat/Sun
        return random.random() < settings.WARMUP_WEEKEND_ACTIVITY_FACTOR
    return True


def eligible_sender_mailboxes(db: Session) -> list[Mailbox]:
    return list(
        db.execute(
            select(Mailbox).where(Mailbox.warmup_status == WarmupStatus.RUNNING, Mailbox.is_active.is_(True))
        ).scalars().all()
    )


def _recently_paired_receiver_ids(db: Session, sender_id) -> set:
    """Mailbox ids `sender` has already started a new thread with inside
    the anti-repeat window — excluded from receiver selection so warm-up
    conversations don't obviously ping-pong between the same two boxes."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=settings.WARMUP_MIN_HOURS_BETWEEN_SAME_PAIR)
    rows = db.execute(
        select(Thread.receiver_mailbox_id).where(Thread.sender_mailbox_id == sender_id, Thread.created_at >= cutoff)
    ).scalars().all()
    return set(rows)


def pick_receiver(db: Session, sender: Mailbox) -> Mailbox | None:
    all_candidates = list(
        db.execute(
            select(Mailbox).where(
                Mailbox.id != sender.id,
                Mailbox.warmup_status == WarmupStatus.RUNNING,
                Mailbox.is_active.is_(True),
            )
        ).scalars().all()
    )
    if not all_candidates:
        return None

    recently_paired = _recently_paired_receiver_ids(db, sender.id)
    fresh_candidates = [m for m in all_candidates if m.id not in recently_paired]

    # If everyone's been paired recently (small mailbox pool), fall back
    # to the full list rather than stalling warm-up entirely — some
    # repetition is better than zero activity.
    pool = fresh_candidates or all_candidates
    return random.choice(pool)


def _today_sent_count(db: Session, mailbox_id) -> int:
    today = date.today()
    stat = db.execute(
        select(Statistic).where(Statistic.mailbox_id == mailbox_id, Statistic.date == today)
    ).scalar_one_or_none()
    return stat.emails_sent if stat else 0


def _bump_stat(db: Session, mailbox_id, **increments):
    """Thin wrapper kept for call-site readability — delegates to the
    race-free atomic upsert in statistics_service (see that module's
    docstring for why check-then-insert was unsafe here)."""
    from app.services.statistics_service import bump_statistic
    bump_statistic(db, mailbox_id, **increments)


def start_new_conversation(db: Session, sender: Mailbox, receiver: Mailbox) -> Thread | None:
    """Send the first message of a brand-new warm-up thread, mailbox-to-mailbox."""
    if not is_within_working_window(sender):
        logger.debug("Outside working window, skipping cycle for %s", sender.email_address)
        return None

    sent_today = _today_sent_count(db, sender.id)
    if sent_today >= sender.daily_send_limit:
        logger.info("Mailbox %s hit its daily limit (%s)", sender.email_address, sender.daily_send_limit)
        return None

    subject, body = template_engine.generate_email(db)

    try:
        creds = credentials_from_mailbox(sender)
        db.commit()  # persist any refreshed access token
        gmail = GmailService(sender, creds)
        result = gmail.send_message(receiver.email_address, subject, body)
    except Exception as exc:  # noqa: BLE001
        _log(db, sender.id, "warmup_engine.start_new_conversation", "gmail.send", "failure", str(exc))
        logger.exception("Failed to send warm-up email from %s", sender.email_address)
        # GmailService already exhausted its internal retry/backoff (see
        # gmail_service.py's tenacity decorator) — by the time we're
        # here, nothing more automatic retrying will accomplish. Record
        # it as a dead letter instead of letting it silently vanish.
        from app.services.dead_letter_service import record_dead_letter
        record_dead_letter(
            db, "warmup_engine.start_new_conversation", sender.id, str(exc),
            payload={"receiver_mailbox_id": str(receiver.id), "subject": subject},
        )
        return None

    thread = Thread(
        sender_mailbox_id=sender.id,
        receiver_mailbox_id=receiver.id,
        gmail_thread_id=result.get("threadId"),
        subject=subject,
        status=ThreadStatus.OPEN,
        planned_reply_count=random.randint(settings.WARMUP_MIN_REPLIES, settings.WARMUP_MAX_REPLIES),
    )
    db.add(thread)
    db.flush()

    db.add(Message(
        thread_id=thread.id,
        from_mailbox_id=sender.id,
        to_mailbox_id=receiver.id,
        gmail_message_id=result.get("id"),
        direction=MessageDirection.OUTBOUND,
        subject=subject,
        body=body,
        folder=MessageFolder.UNKNOWN,
    ))
    db.commit()

    _bump_stat(db, sender.id, emails_sent=1)
    _log(db, sender.id, "warmup_engine.start_new_conversation", "gmail.send", "success",
         f"thread={thread.id} to={receiver.email_address}")

    return thread


def send_reply(db: Session, thread: Thread) -> Message | None:
    """Send the next reply in an existing thread, alternating direction."""
    last_message = db.execute(
        select(Message).where(Message.thread_id == thread.id).order_by(Message.created_at.desc())
    ).scalars().first()
    if last_message is None:
        return None

    replier_id = last_message.to_mailbox_id
    recipient_id = last_message.from_mailbox_id
    replier = db.get(Mailbox, replier_id)
    recipient = db.get(Mailbox, recipient_id)
    if replier is None or recipient is None:
        return None

    subject, body = template_engine.generate_reply(db, thread.subject)

    try:
        creds = credentials_from_mailbox(replier)
        db.commit()
        gmail = GmailService(replier, creds)
        result = gmail.send_message(
            recipient.email_address, subject, body,
            thread_gmail_id=thread.gmail_thread_id,
            in_reply_to_message_id=last_message.gmail_message_id,
        )
    except Exception as exc:  # noqa: BLE001
        _log(db, replier.id, "warmup_engine.send_reply", "gmail.send_reply", "failure", str(exc))
        logger.exception("Failed to send reply from %s", replier.email_address)
        from app.services.dead_letter_service import record_dead_letter
        record_dead_letter(
            db, "warmup_engine.send_reply", replier.id, str(exc),
            payload={"thread_id": str(thread.id), "recipient_mailbox_id": str(recipient.id)},
        )
        return None

    message = Message(
        thread_id=thread.id,
        from_mailbox_id=replier.id,
        to_mailbox_id=recipient.id,
        gmail_message_id=result.get("id"),
        direction=MessageDirection.INBOUND if last_message.direction == MessageDirection.OUTBOUND else MessageDirection.OUTBOUND,
        subject=subject,
        body=body,
        folder=MessageFolder.UNKNOWN,
    )
    db.add(message)
    thread.replies_so_far += 1
    if thread.replies_so_far >= thread.planned_reply_count:
        thread.status = ThreadStatus.ARCHIVING
    db.commit()

    _bump_stat(db, replier.id, emails_sent=1)
    _bump_stat(db, recipient.id, emails_received=1, replies_received=1)
    _log(db, replier.id, "warmup_engine.send_reply", "gmail.send_reply", "success", f"thread={thread.id}")

    return message


def archive_thread(db: Session, thread: Thread) -> None:
    for mailbox_id in (thread.sender_mailbox_id, thread.receiver_mailbox_id):
        mailbox = db.get(Mailbox, mailbox_id)
        if mailbox is None:
            continue
        try:
            creds = credentials_from_mailbox(mailbox)
            db.commit()
            gmail = GmailService(mailbox, creds)
            if thread.gmail_thread_id:
                gmail.archive_thread(thread.gmail_thread_id)
            _log(db, mailbox.id, "warmup_engine.archive_thread", "gmail.archive", "success", f"thread={thread.id}")
        except Exception as exc:  # noqa: BLE001
            _log(db, mailbox.id, "warmup_engine.archive_thread", "gmail.archive", "failure", str(exc))
            logger.exception("Failed to archive thread %s for %s", thread.id, mailbox.email_address)

    thread.status = ThreadStatus.ARCHIVED
    db.commit()


def _trailing_signals(db: Session, mailbox_id, days: int = 4) -> dict:
    """Trailing-window bounce rate and reply-rate trend used by the
    adaptive ramp logic — separate from health_score, which is itself
    only recomputed on inbound-message events (see inbox_manager.py) and
    can lag a fast-moving bounce spike by hours. Reading Statistics
    directly here means a same-day bounce spike affects tomorrow's ramp
    decision even before health_score has caught up.

    Window split: explicit newer-N-days / older-N-days date sets rather
    than a single computed midpoint — a midpoint-based split (since +
    days//2) is deceptively easy to get wrong at the boundary (a stat
    dated exactly on the midpoint can silently end up double-counted
    into "newer" while "older" stays empty, producing a spurious trend
    from as little as two data points). Explicit date sets have no such
    ambiguity: every date in the window is unambiguously in exactly one
    half.
    """
    today = date.today()
    half = max(1, days // 2)
    newer_dates = {today - timedelta(days=i) for i in range(half)}
    older_dates = {today - timedelta(days=i) for i in range(half, days)}
    since = today - timedelta(days=days - 1)

    stats = db.execute(
        select(Statistic).where(Statistic.mailbox_id == mailbox_id, Statistic.date >= since)
    ).scalars().all()

    total_sent = sum(s.emails_sent for s in stats)
    total_bounced = sum(s.bounced for s in stats)
    total_received_as_recipient = sum(s.emails_received for s in stats)
    total_replies = sum(s.replies_received for s in stats)

    bounce_rate = (total_bounced / total_sent) if total_sent else 0.0
    reply_rate = (total_replies / total_received_as_recipient) if total_received_as_recipient else 0.0

    # Trend: compare the newer half of the window against the older half
    # so a reply-rate that's genuinely climbing (not just noisy) gets
    # rewarded — a flat or single-day spike shouldn't move the ramp.
    older = [s for s in stats if s.date in older_dates]
    newer = [s for s in stats if s.date in newer_dates]

    def _reply_rate(rows):
        sent_recv = sum(r.emails_received for r in rows)
        repl = sum(r.replies_received for r in rows)
        return (repl / sent_recv) if sent_recv else 0.0

    reply_rate_trend = _reply_rate(newer) - _reply_rate(older)

    return {"bounce_rate": bounce_rate, "reply_rate": reply_rate, "reply_rate_trend": reply_rate_trend}


def maybe_ramp_up_daily_limit(mailbox: Mailbox, db: Session) -> None:
    """Adaptive, health-and-behavior-aware, curve-based ramp-up — the
    actual core of what makes this a *warm-up* engine rather than just a
    scheduled email sender.

    The target daily volume follows a documented step curve (below),
    matching how real warm-up practice describes ramping — days 1-3 very
    low, doubling roughly weekly, plateauing around 4-6 weeks:

        day  1- 2 ->  3/day
        day  3- 6 ->  5/day
        day  7-13 -> 10/day
        day 14-20 -> 20/day
        day 21-29 -> 30/day
        day 30+   -> WARMUP_RAMP_CEILING (default 50/day)

    But the curve is a *ceiling*, not a guarantee — actual movement each
    day is adaptively gated by real behavior signals, in priority order:

      1. Bounce rate (trailing 3 days) is the hardest signal — a bounce
         means Gmail's own infrastructure rejected delivery, a much
         stronger signal than inbox-vs-spam placement. > 5% bounce rate
         throttles regardless of what health_score currently shows;
         > 2% throttles more gently.
      2. Health score gates the curve as before: below FREEZE_THRESHOLD
         holds steady; below THROTTLE_THRESHOLD steps down 20%.
      3. Reply-rate trend can *accelerate* the ramp above the curve's
         normal step size — a mailbox that's healthy AND seeing rising
         genuine engagement is rewarded with a bigger step, not just
         held to the same pace as a merely-adequate one.

    Every decision writes a plain-English reason to
    mailbox.last_ramp_reason (see services.recommendation_service) so
    "why did my volume change" never requires a log dive.
    """
    from app.services.recommendation_service import explain_ramp_decision

    mailbox.ramp_up_day += 1
    curve_target = _ramp_curve_target(mailbox.ramp_up_day)
    signals = _trailing_signals(db, mailbox.id)
    previous_limit = mailbox.daily_send_limit

    if signals["bounce_rate"] > 0.05:
        mailbox.daily_send_limit = max(1, round(previous_limit * 0.6))
        reason_code = "bounce_throttle"
    elif signals["bounce_rate"] > 0.02:
        mailbox.daily_send_limit = max(1, round(previous_limit * 0.8))
        reason_code = "bounce_throttle"
    elif mailbox.health_score < settings.WARMUP_HEALTH_THROTTLE_THRESHOLD:
        mailbox.daily_send_limit = max(1, round(previous_limit * 0.8))
        reason_code = "health_throttle"
    elif mailbox.health_score < settings.WARMUP_HEALTH_RAMP_FREEZE_THRESHOLD:
        reason_code = "health_freeze"
    else:
        step = _ramp_step_size(previous_limit)
        if signals["reply_rate_trend"] > 0.05:
            # Rising genuine engagement + good health: reward with a
            # bigger step AND permission to exceed the current bracket's
            # curve target (up to the overall ceiling) — that's the
            # actual point of "faster than the base curve"; capping it
            # at the same curve_target as a normal step would make the
            # boost meaningless whenever the mailbox has already reached
            # its current bracket's ceiling.
            step = round(step * 1.5)
            reason_code = "reply_boosted"
            cap = settings.WARMUP_RAMP_CEILING
        else:
            reason_code = "curve_step"
            cap = curve_target
        if previous_limit < cap:
            mailbox.daily_send_limit = min(cap, previous_limit + step)

    mailbox.last_ramp_reason = explain_ramp_decision(
        previous_limit=previous_limit,
        new_limit=mailbox.daily_send_limit,
        health_score=mailbox.health_score,
        bounce_rate=signals["bounce_rate"],
        reply_rate_trend=signals["reply_rate_trend"],
        reason_code=reason_code,
    )

    db.add(mailbox)
    db.commit()
    _log(db, mailbox.id, "warmup_engine.maybe_ramp_up_daily_limit", "ramp_adjustment", "success",
         f"day={mailbox.ramp_up_day} health={mailbox.health_score} bounce_rate={signals['bounce_rate']:.3f} "
         f"reply_trend={signals['reply_rate_trend']:.3f} new_limit={mailbox.daily_send_limit} reason={reason_code}")


_RAMP_CURVE = [
    (2, 3),
    (6, 5),
    (13, 10),
    (20, 20),
    (29, 30),
]


def _ramp_curve_target(ramp_up_day: int) -> int:
    for day_threshold, target in _RAMP_CURVE:
        if ramp_up_day <= day_threshold:
            return target
    return settings.WARMUP_RAMP_CEILING


def _ramp_step_size(current_limit: int) -> int:
    """Bigger absolute steps early (low numbers can jump further in
    relative terms without looking suspicious), smaller steps as volume
    grows — avoids a mailbox jumping from 28/day to 50/day in one hop."""
    if current_limit < 10:
        return 2
    if current_limit < 25:
        return 3
    return 5


def next_reply_delay() -> timedelta:
    minutes = random.randint(settings.WARMUP_REPLY_DELAY_MIN_MINUTES, settings.WARMUP_REPLY_DELAY_MAX_MINUTES)
    return timedelta(minutes=minutes)


def next_open_delay() -> timedelta:
    minutes = random.randint(settings.WARMUP_OPEN_DELAY_MIN_MINUTES, settings.WARMUP_OPEN_DELAY_MAX_MINUTES)
    return timedelta(minutes=minutes)
