from datetime import date, datetime, timedelta, timezone

from app.core.security import encrypt_secret, hash_password
from app.models.mailbox import Mailbox, WarmupStatus
from app.models.statistic import Statistic
from app.models.user import User
from app.services.anomaly_service import RECOVERY_COOLDOWN_HOURS, attempt_recovery, detect_and_auto_pause
from app.services.bounce_detection_service import (
    extract_referenced_message_id,
    is_dsn_message,
    match_bounce_to_message,
    process_bounce_candidates,
)
from app.services.dead_letter_service import record_dead_letter
from app.services.domain_reputation_service import compute_domain_reputation, upsert_domain_reputation
from app.services.recommendation_service import explain_ramp_decision
from app.services.warmup_engine import _trailing_signals, maybe_ramp_up_daily_limit
from tests.conftest import unique_email


def _mk_user(sync_db):
    user = User(email=unique_email(), hashed_password=hash_password("x"), full_name="Test")
    sync_db.add(user)
    sync_db.commit()
    sync_db.refresh(user)
    return user


def _mk_mailbox(sync_db, owner_id, **overrides):
    defaults = dict(
        owner_id=owner_id,
        email_address=unique_email(),
        encrypted_refresh_token=encrypt_secret("fake-refresh-token"),
        warmup_status=WarmupStatus.RUNNING,
    )
    defaults.update(overrides)
    mailbox = Mailbox(**defaults)
    sync_db.add(mailbox)
    sync_db.commit()
    sync_db.refresh(mailbox)
    return mailbox


# --- Adaptive ramp: the boundary bug regression test ---

def test_trailing_signals_flat_reply_rate_has_no_spurious_trend():
    """Regression test: two data points exactly 2 days apart with an
    identical reply rate used to produce a spurious positive trend due
    to a midpoint-boundary bug in the older/newer split. Fixed by using
    explicit date sets instead of a computed midpoint."""
    from app.db.session import get_sync_db

    db = get_sync_db()
    try:
        user = _mk_user(db)
        mailbox = _mk_mailbox(db, user.id)
        db.add(Statistic(mailbox_id=mailbox.id, date=date.today() - timedelta(days=2), emails_received=10, replies_received=1))
        db.add(Statistic(mailbox_id=mailbox.id, date=date.today(), emails_received=10, replies_received=1))
        db.commit()

        signals = _trailing_signals(db, mailbox.id)
        assert abs(signals["reply_rate_trend"]) < 0.001
    finally:
        db.close()


def test_adaptive_ramp_boosts_on_genuine_reply_trend_past_bracket_ceiling():
    from app.db.session import get_sync_db

    db = get_sync_db()
    try:
        user = _mk_user(db)
        mailbox = _mk_mailbox(db, user.id, health_score=95, daily_send_limit=10, ramp_up_day=10)
        db.add(Statistic(mailbox_id=mailbox.id, date=date.today() - timedelta(days=2), emails_received=10, replies_received=1))
        db.add(Statistic(mailbox_id=mailbox.id, date=date.today(), emails_received=10, replies_received=8))
        db.commit()

        maybe_ramp_up_daily_limit(mailbox, db)
        db.refresh(mailbox)
        # curve target for the resulting ramp_up_day is 10 (same bracket) —
        # boost must be able to exceed that, not just match it.
        assert mailbox.daily_send_limit > 10
        assert "trending up" in mailbox.last_ramp_reason.lower()
    finally:
        db.close()


def test_adaptive_ramp_throttles_on_bounce_rate():
    from app.db.session import get_sync_db

    db = get_sync_db()
    try:
        user = _mk_user(db)
        mailbox = _mk_mailbox(db, user.id, health_score=85, daily_send_limit=20, ramp_up_day=20)
        db.add(Statistic(mailbox_id=mailbox.id, date=date.today(), emails_sent=20, bounced=2))
        db.commit()

        maybe_ramp_up_daily_limit(mailbox, db)
        db.refresh(mailbox)
        assert mailbox.daily_send_limit < 20
        assert "bounce" in mailbox.last_ramp_reason.lower()
    finally:
        db.close()


# --- Anomaly detection + automatic recovery ---

def test_auto_pause_and_recovery_cycle():
    from app.db.session import get_sync_db

    db = get_sync_db()
    try:
        user = _mk_user(db)
        mailbox = _mk_mailbox(db, user.id, health_score=15, daily_send_limit=30, ramp_up_day=25)

        paused = detect_and_auto_pause(db, mailbox, floor=30)
        db.refresh(mailbox)
        assert paused is True
        assert mailbox.auto_paused is True
        assert mailbox.warmup_status == WarmupStatus.PAUSED

        # Cooldown not yet elapsed -> no recovery
        assert attempt_recovery(db) == 0
        db.refresh(mailbox)
        assert mailbox.warmup_status == WarmupStatus.PAUSED

        # Backdate past cooldown -> recovers at reduced volume
        mailbox.auto_paused_at = datetime.now(timezone.utc) - timedelta(hours=RECOVERY_COOLDOWN_HOURS + 1)
        db.add(mailbox)
        db.commit()

        assert attempt_recovery(db) == 1
        db.refresh(mailbox)
        assert mailbox.warmup_status == WarmupStatus.RUNNING
        assert mailbox.auto_paused is False
        assert mailbox.daily_send_limit == 15  # 30 * 0.5
        assert mailbox.ramp_up_day == 15  # 25 - 10
    finally:
        db.close()


def test_detect_and_auto_pause_ignores_healthy_mailbox():
    from app.db.session import get_sync_db

    db = get_sync_db()
    try:
        user = _mk_user(db)
        mailbox = _mk_mailbox(db, user.id, health_score=90)
        paused = detect_and_auto_pause(db, mailbox, floor=30)
        assert paused is False
        db.refresh(mailbox)
        assert mailbox.warmup_status == WarmupStatus.RUNNING
    finally:
        db.close()


# --- Domain reputation ---

def test_domain_reputation_is_volume_weighted():
    from app.db.session import get_sync_db

    db = get_sync_db()
    try:
        user = _mk_user(db)
        domain = f"test-{user.id.hex[:8]}.example"
        mb_good = _mk_mailbox(db, user.id, email_address=f"good@{domain}", health_score=95)
        mb_bad = _mk_mailbox(db, user.id, email_address=f"bad@{domain}", health_score=20)

        db.add(Statistic(mailbox_id=mb_good.id, date=date.today(), emails_sent=2, landed_inbox=2))
        db.add(Statistic(mailbox_id=mb_bad.id, date=date.today(), emails_sent=20, landed_inbox=5, landed_spam=15))
        db.commit()

        result = compute_domain_reputation(db, domain)
        assert result["mailbox_count"] == 2
        # Weighted toward the high-volume bad mailbox: should be well
        # below a naive unweighted average of (95+20)/2=57.5
        assert result["reputation_score"] < 50

        row = upsert_domain_reputation(db, domain)
        assert row.mailbox_count == 2

        # Idempotency: re-upserting must not create a duplicate row
        upsert_domain_reputation(db, domain)
        from app.models.domain_reputation import DomainReputation
        count = db.query(DomainReputation).filter(DomainReputation.domain == domain).count()
        assert count == 1
    finally:
        db.close()


# --- Bounce detection (pure logic) ---

def test_is_dsn_message_detects_bounce_senders_and_subjects():
    assert is_dsn_message("Delivery Status Notification (Failure)", "Mail Delivery Subsystem <mailer-daemon@googlemail.com>")
    assert is_dsn_message("Undelivered Mail Returned to Sender", "postmaster@example.com")
    assert not is_dsn_message("Quick question about the project", "Alice <[email protected]>")


def test_extract_referenced_message_id_from_references_header():
    msg = {"payload": {"headers": [{"name": "References", "value": "<CAF+abc123@mail.gmail.com>"}], "body": {}}, "snippet": ""}
    assert extract_referenced_message_id(msg) == "CAF+abc123@mail.gmail.com"


def test_extract_referenced_message_id_falls_back_to_snippet():
    msg = {"payload": {"headers": [], "body": {"data": ""}}, "snippet": "Original Message-ID: <17abc-xyz@mail.gmail.com> could not be delivered"}
    assert extract_referenced_message_id(msg) == "17abc-xyz@mail.gmail.com"


def test_process_bounce_candidates_marks_matching_message():
    from app.db.session import get_sync_db
    from app.models.mailbox import Mailbox as MailboxModel
    from app.models.thread import Thread, ThreadStatus
    from app.models.message import Message, MessageDirection, MessageFolder

    db = get_sync_db()
    try:
        user = _mk_user(db)
        sender = _mk_mailbox(db, user.id)
        receiver = _mk_mailbox(db, user.id)

        thread = Thread(sender_mailbox_id=sender.id, receiver_mailbox_id=receiver.id, subject="test", status=ThreadStatus.OPEN)
        db.add(thread)
        db.commit()
        db.refresh(thread)

        message = Message(
            thread_id=thread.id, from_mailbox_id=sender.id, to_mailbox_id=receiver.id,
            gmail_message_id="gm_outbound_123", direction=MessageDirection.OUTBOUND,
            subject="Quick question", body="hi", folder=MessageFolder.UNKNOWN,
        )
        db.add(message)
        db.commit()

        dsn_candidates = [{
            "payload": {
                "headers": [
                    {"name": "Subject", "value": "Delivery Status Notification (Failure)"},
                    {"name": "From", "value": "Mail Delivery Subsystem <mailer-daemon@googlemail.com>"},
                    {"name": "References", "value": "<gm_outbound_123>"},
                ],
                "body": {},
            },
            "snippet": "",
        }]

        recorded = process_bounce_candidates(db, sender.id, dsn_candidates)
        assert recorded == 1

        db.refresh(message)
        assert message.bounced is True

        stat = db.query(Statistic).filter(Statistic.mailbox_id == sender.id).one()
        assert stat.bounced == 1

        # Re-processing the same DSN must not double-count
        recorded_again = process_bounce_candidates(db, sender.id, dsn_candidates)
        assert recorded_again == 1  # still "matched", but record_bounce no-ops on already-bounced
        stat2 = db.query(Statistic).filter(Statistic.mailbox_id == sender.id).one()
        assert stat2.bounced == 1  # not double-incremented
    finally:
        db.close()


# --- Dead letter queue ---

def test_record_dead_letter():
    from app.db.session import get_sync_db
    from app.models.dead_letter_job import DeadLetterJob

    db = get_sync_db()
    try:
        user = _mk_user(db)
        mailbox = _mk_mailbox(db, user.id)

        job = record_dead_letter(db, "warmup_engine.start_new_conversation", mailbox.id, "HttpError 403: forbidden",
                                  payload={"receiver_mailbox_id": "abc"})
        assert job.resolved is False
        assert job.attempt_count == 1

        fetched = db.get(DeadLetterJob, job.id)
        assert fetched.task_name == "warmup_engine.start_new_conversation"
        assert "403" in fetched.error
    finally:
        db.close()


# --- Recommendation text ---

def test_explain_ramp_decision_covers_all_reason_codes():
    for code in ("bounce_throttle", "health_throttle", "health_freeze", "reply_boosted", "curve_step"):
        text = explain_ramp_decision(
            previous_limit=10, new_limit=12, health_score=80,
            bounce_rate=0.01, reply_rate_trend=0.02, reason_code=code,
        )
        assert isinstance(text, str) and len(text) > 0
