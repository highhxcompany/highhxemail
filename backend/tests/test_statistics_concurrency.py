"""
Regression test for a real concurrency bug: the old check-then-insert
pattern for Statistic rows (SELECT ...; if None: INSERT) would raise
IntegrityError under genuine concurrent access to the same
(mailbox_id, date) — a completely normal occurrence given the multi-
worker Celery topology (see docker-compose.yml's celery_worker_sending/
inbox/housekeeping, each with concurrency=4+). Fixed by
app/services/statistics_service.py using a single atomic
INSERT ... ON CONFLICT DO UPDATE. This test forces genuine concurrent
overlap with a threading.Barrier (rather than hoping timing produces a
race) and asserts both "no errors" and "no lost updates" — a naive fix
that just swallows the IntegrityError without atomicity could pass a
weaker "no errors" check while still silently dropping increments.
"""
import threading

from sqlalchemy import select

from app.core.security import encrypt_secret, hash_password
from app.db.session import get_sync_db
from app.models.mailbox import Mailbox, WarmupStatus
from app.models.statistic import Statistic
from app.models.user import User
from app.services.statistics_service import bump_statistic
from tests.conftest import unique_email


def test_concurrent_bump_statistic_has_no_races_or_lost_updates():
    setup_db = get_sync_db()
    try:
        user = User(email=unique_email(), hashed_password=hash_password("x"), full_name="Concurrency Test")
        setup_db.add(user)
        setup_db.commit()
        setup_db.refresh(user)

        mailbox = Mailbox(
            owner_id=user.id,
            email_address=unique_email(),
            encrypted_refresh_token=encrypt_secret("fake-refresh-token"),
            warmup_status=WarmupStatus.RUNNING,
        )
        setup_db.add(mailbox)
        setup_db.commit()
        setup_db.refresh(mailbox)
        mailbox_id = mailbox.id
    finally:
        setup_db.close()

    concurrency = 40
    barrier = threading.Barrier(concurrency)
    errors: list[str | None] = [None] * concurrency

    def worker(index: int):
        thread_db = get_sync_db()
        try:
            barrier.wait()  # force every thread to attempt its upsert at the same instant
            bump_statistic(thread_db, mailbox_id, emails_sent=1)
        except Exception as exc:  # noqa: BLE001
            thread_db.rollback()
            errors[index] = f"{type(exc).__name__}: {exc}"
        finally:
            thread_db.close()

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(concurrency)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    failures = [e for e in errors if e is not None]
    assert not failures, f"expected zero errors under concurrent upsert, got: {failures[:3]}"

    verify_db = get_sync_db()
    try:
        stat = verify_db.execute(select(Statistic).where(Statistic.mailbox_id == mailbox_id)).scalar_one()
        assert stat.emails_sent == concurrency, (
            f"lost update detected: expected emails_sent={concurrency}, got {stat.emails_sent}"
        )
    finally:
        verify_db.close()
