import pytest

from app.core.security import encrypt_secret, hash_password
from app.models.mailbox import Mailbox, WarmupStatus
from app.models.thread import Thread, ThreadStatus
from app.models.user import User
from app.services.spam_word_checker import is_safe_to_send, score_spam_risk
from app.services.warmup_engine import (
    _ramp_curve_target,
    maybe_ramp_up_daily_limit,
    pick_receiver,
)

pytest_asyncio_marker = pytest.mark.asyncio(loop_scope="session")


def _new_user(email: str) -> User:
    return User(email=email, hashed_password=hash_password("x"), full_name="Test")


def _new_mailbox(owner_id, email: str, **overrides) -> Mailbox:
    defaults = dict(
        owner_id=owner_id,
        email_address=email,
        encrypted_refresh_token=encrypt_secret("fake-refresh-token"),
        warmup_status=WarmupStatus.RUNNING,
    )
    defaults.update(overrides)
    return Mailbox(**defaults)


# --- Ramp curve shape (pure function, no DB needed) ---

def test_ramp_curve_matches_documented_shape():
    assert _ramp_curve_target(1) == 3
    assert _ramp_curve_target(2) == 3
    assert _ramp_curve_target(3) == 5
    assert _ramp_curve_target(7) == 10
    assert _ramp_curve_target(14) == 20
    assert _ramp_curve_target(21) == 30
    assert _ramp_curve_target(30) == 50  # ceiling
    assert _ramp_curve_target(1000) == 50  # stays at ceiling, never exceeds it


# --- Health-aware gating (needs a real DB row since it commits) ---

@pytest_asyncio_marker
async def test_ramp_up_proceeds_when_healthy(db_session):
    from tests.conftest import unique_email

    user = _new_user(unique_email())
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)

    from app.db.session import get_sync_db
    sync_db = get_sync_db()
    try:
        mailbox = _new_mailbox(user.id, unique_email(), daily_send_limit=3, ramp_up_day=1, health_score=95)
        sync_db.add(mailbox)
        sync_db.commit()
        sync_db.refresh(mailbox)

        before = mailbox.daily_send_limit
        maybe_ramp_up_daily_limit(mailbox, sync_db)
        sync_db.refresh(mailbox)
        assert mailbox.daily_send_limit >= before
        assert mailbox.ramp_up_day == 2
    finally:
        sync_db.close()


@pytest_asyncio_marker
async def test_ramp_up_throttles_down_when_unhealthy(db_session):
    from tests.conftest import unique_email
    from app.db.session import get_sync_db

    user = _new_user(unique_email())
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)

    sync_db = get_sync_db()
    try:
        mailbox = _new_mailbox(user.id, unique_email(), daily_send_limit=30, ramp_up_day=20, health_score=35)
        sync_db.add(mailbox)
        sync_db.commit()
        sync_db.refresh(mailbox)

        before = mailbox.daily_send_limit
        maybe_ramp_up_daily_limit(mailbox, sync_db)
        sync_db.refresh(mailbox)
        assert mailbox.daily_send_limit < before  # throttled down, not up
    finally:
        sync_db.close()


@pytest_asyncio_marker
async def test_ramp_up_freezes_at_mediocre_health(db_session):
    from tests.conftest import unique_email
    from app.db.session import get_sync_db

    user = _new_user(unique_email())
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)

    sync_db = get_sync_db()
    try:
        mailbox = _new_mailbox(user.id, unique_email(), daily_send_limit=10, ramp_up_day=10, health_score=60)
        sync_db.add(mailbox)
        sync_db.commit()
        sync_db.refresh(mailbox)

        before = mailbox.daily_send_limit
        maybe_ramp_up_daily_limit(mailbox, sync_db)
        sync_db.refresh(mailbox)
        assert mailbox.daily_send_limit == before  # frozen, unchanged
    finally:
        sync_db.close()


# --- Anti-repeat pair selection ---

@pytest_asyncio_marker
async def test_pick_receiver_excludes_recently_paired_mailbox(db_session):
    from tests.conftest import unique_email
    from app.db.session import get_sync_db

    user = _new_user(unique_email())
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)

    sync_db = get_sync_db()
    try:
        sender = _new_mailbox(user.id, unique_email())
        recently_paired = _new_mailbox(user.id, unique_email())
        fresh = _new_mailbox(user.id, unique_email())
        sync_db.add_all([sender, recently_paired, fresh])
        sync_db.commit()
        for m in (sender, recently_paired, fresh):
            sync_db.refresh(m)

        sync_db.add(Thread(
            sender_mailbox_id=sender.id, receiver_mailbox_id=recently_paired.id,
            subject="prior thread", status=ThreadStatus.OPEN,
        ))
        sync_db.commit()

        picks = {pick_receiver(sync_db, sender).email_address for _ in range(20)}
        # The real invariant: the recently-paired mailbox must never be
        # picked. Other tests in this session-scoped DB may have created
        # additional eligible mailboxes in the pool — pick_receiver
        # correctly considers the whole running-mailbox pool (that's real
        # production behavior), so we assert on exclusion, not on an
        # exact set match against only the mailboxes this test created.
        assert recently_paired.email_address not in picks
        assert fresh.email_address in picks
    finally:
        sync_db.close()


# --- Spam-trigger content filtering ---

def test_spam_checker_flags_spammy_content():
    result = score_spam_risk("ACT NOW GUARANTEED CASH BONUS", "Click here now, risk free, no obligation!!!")
    assert result["score"] >= 30
    assert len(result["flags"]) > 0
    assert not is_safe_to_send("ACT NOW GUARANTEED CASH BONUS", "Click here now")


def test_spam_checker_passes_normal_warmup_content():
    subject = "Quick question about the project update"
    body = "Hi there,\n\nJust checking in on the timeline. Let me know your thoughts.\n\nThanks,\nBest"
    result = score_spam_risk(subject, body)
    assert result["score"] == 0
    assert is_safe_to_send(subject, body)
