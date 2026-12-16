"""
Two halves of one loop:
  1. detect_and_auto_pause — called from inbox_manager's health-score
     recompute whenever it drops sharply or crosses the floor; marks
     `auto_paused=True` so the recovery sweep knows this mailbox is its
     responsibility (never touches a mailbox a human paused deliberately).
  2. attempt_recovery — scheduled sweep (see tasks/scheduler_tasks.py)
     that resumes auto-paused mailboxes after a cooldown, at a reduced
     volume rather than snapping back to wherever they left off — the
     mailbox re-earns its way up the ramp curve instead of immediately
     retrying whatever volume got it paused in the first place.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models.activity_log import ActivityLog
from app.models.mailbox import Mailbox, WarmupStatus
from app.models.user import User
from app.models.webhook import WebhookEvent

logger = get_logger(__name__)

RECOVERY_COOLDOWN_HOURS = 48
# Mailbox resumes at whichever is smaller: half its pre-pause limit, or
# the day-1 curve floor — re-entering the ramp conservatively rather than
# picking up where the trouble started.
RECOVERY_VOLUME_FLOOR = 3
# Walk the ramp curve back by this many days so the mailbox re-earns
# volume gradually instead of being handed its old ramp_up_day for free.
RECOVERY_RAMP_DAY_ROLLBACK = 10


def _log(db: Session, mailbox_id, action: str, status: str, detail: str = ""):
    db.add(ActivityLog(mailbox_id=mailbox_id, actor="anomaly_service", action=action, status=status, detail=detail[:2000]))
    db.commit()


def detect_and_auto_pause(db: Session, mailbox: Mailbox, floor: int) -> bool:
    """Called with the mailbox's just-recomputed health_score already
    set. Returns True if this call paused the mailbox."""
    if mailbox.health_score >= floor or mailbox.warmup_status != WarmupStatus.RUNNING:
        return False

    mailbox.warmup_status = WarmupStatus.PAUSED
    mailbox.auto_paused = True
    mailbox.auto_paused_at = datetime.now(timezone.utc)
    db.add(mailbox)
    db.commit()

    _log(db, mailbox.id, "auto_pause", "triggered", f"health_score={mailbox.health_score} floor={floor}")

    owner = db.get(User, mailbox.owner_id)
    if owner:
        from app.services.webhook_service import enqueue_event
        enqueue_event(db, owner.id, WebhookEvent.MAILBOX_AUTO_PAUSED, {
            "mailbox_id": str(mailbox.id),
            "email_address": mailbox.email_address,
            "health_score": mailbox.health_score,
            "reason": f"health score fell below {floor}",
        })
    return True


def attempt_recovery(db: Session) -> int:
    """Scheduled sweep: resumes any auto-paused mailbox whose cooldown
    has elapsed, at a reduced, conservative volume. Never touches a
    mailbox that's paused/stopped for any other reason (auto_paused is
    only ever set by detect_and_auto_pause and only ever cleared here or
    by a manual start — see mailboxes.py's start_warmup endpoint)."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=RECOVERY_COOLDOWN_HOURS)
    candidates = db.execute(
        select(Mailbox).where(
            Mailbox.auto_paused.is_(True),
            Mailbox.warmup_status == WarmupStatus.PAUSED,
            Mailbox.auto_paused_at.is_not(None),
            Mailbox.auto_paused_at <= cutoff,
        )
    ).scalars().all()

    recovered = 0
    for mailbox in candidates:
        pre_pause_limit = mailbox.daily_send_limit
        mailbox.daily_send_limit = max(RECOVERY_VOLUME_FLOOR, round(pre_pause_limit * 0.5))
        mailbox.ramp_up_day = max(1, mailbox.ramp_up_day - RECOVERY_RAMP_DAY_ROLLBACK)
        mailbox.warmup_status = WarmupStatus.RUNNING
        mailbox.auto_paused = False
        mailbox.auto_paused_at = None
        mailbox.last_ramp_reason = (
            f"Automatically resumed after a {RECOVERY_COOLDOWN_HOURS}h cooldown, "
            f"restarting at {mailbox.daily_send_limit}/day (down from {pre_pause_limit}) "
            f"and rewound to ramp day {mailbox.ramp_up_day} rather than picking up "
            f"where it left off."
        )
        db.add(mailbox)
        db.commit()

        _log(db, mailbox.id, "auto_recovery", "resumed",
             f"pre_pause_limit={pre_pause_limit} new_limit={mailbox.daily_send_limit} ramp_day={mailbox.ramp_up_day}")

        owner = db.get(User, mailbox.owner_id)
        if owner:
            from app.services.webhook_service import enqueue_event
            enqueue_event(db, owner.id, WebhookEvent.MAILBOX_AUTO_RESUMED, {
                "mailbox_id": str(mailbox.id),
                "email_address": mailbox.email_address,
                "new_daily_send_limit": mailbox.daily_send_limit,
            })
        recovered += 1

    return recovered
