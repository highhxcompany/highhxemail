"""
Idempotency note: every task below claims its rows with
`SELECT ... FOR UPDATE SKIP LOCKED` inside the same transaction it acts on
them in. If two workers (or an overlapping beat tick after a restart) pick
up the same tick, the second one simply skips rows the first already has
locked — so a thread can't get two replies sent for the same due window,
and a message can't get processed by inbox management twice. The lock is
held for the duration of the Gmail API call, which trades a little
throughput for correctness; if that becomes a bottleneck at scale, shard
by mailbox_id % N across N workers/queues instead of widening the lock.
"""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.celery_app import celery_app
from app.core.logging import get_logger
from app.db.session import get_sync_db
from app.models.mailbox import Mailbox
from app.models.message import Message, MessageFolder
from app.models.thread import Thread, ThreadStatus
from app.services import inbox_manager, warmup_engine

logger = get_logger(__name__)


@celery_app.task(name="app.tasks.warmup_tasks.run_warmup_cycle", bind=True, max_retries=3)
def run_warmup_cycle(self):
    """Beat tick: for each running mailbox, maybe start a brand-new
    warm-up conversation with a randomly chosen peer mailbox. Locks the
    sender mailbox row for the duration of the send so two overlapping
    ticks can't both start a conversation from the same mailbox in the
    same window."""
    db = get_sync_db()
    started = 0
    try:
        senders = warmup_engine.eligible_sender_mailboxes(db)
        random.shuffle(senders)
        for sender in senders:
            if random.random() > 0.6:
                continue

            locked = db.execute(
                select(Mailbox).where(Mailbox.id == sender.id).with_for_update(skip_locked=True)
            ).scalar_one_or_none()
            if locked is None:
                continue  # another worker already has this mailbox locked this tick

            receiver = warmup_engine.pick_receiver(db, locked)
            if receiver is None:
                db.commit()  # release lock
                continue
            thread = warmup_engine.start_new_conversation(db, locked, receiver)
            if thread is not None:
                started += 1
            db.commit()  # release lock regardless of outcome
        logger.info("run_warmup_cycle: started %s new threads", started)
        return {"started": started}
    finally:
        db.close()


@celery_app.task(name="app.tasks.warmup_tasks.process_due_replies", bind=True, max_retries=3)
def process_due_replies(self):
    """Beat tick (every minute): find OPEN threads whose last message is
    older than a randomized reply delay, and send the next reply. Also
    archives threads that have completed their planned reply count.
    Claims each thread with FOR UPDATE SKIP LOCKED before acting on it."""
    db = get_sync_db()
    replied, archived = 0, 0
    try:
        candidate_ids = db.execute(
            select(Thread.id).where(Thread.status.in_([ThreadStatus.OPEN, ThreadStatus.ARCHIVING]))
        ).scalars().all()

        for thread_id in candidate_ids:
            thread = db.execute(
                select(Thread).where(Thread.id == thread_id).with_for_update(skip_locked=True)
            ).scalar_one_or_none()
            if thread is None:
                continue  # locked by another worker this tick, skip

            last_message = db.execute(
                select(Message).where(Message.thread_id == thread.id).order_by(Message.created_at.desc())
            ).scalars().first()
            if last_message is None:
                db.commit()
                continue

            age = datetime.now(timezone.utc) - last_message.created_at.replace(tzinfo=timezone.utc)

            if thread.status == ThreadStatus.ARCHIVING:
                if age >= timedelta(minutes=5):
                    warmup_engine.archive_thread(db, thread)
                    archived += 1
                else:
                    db.commit()
                continue

            delay = warmup_engine.next_reply_delay()
            if age >= delay:
                message = warmup_engine.send_reply(db, thread)
                if message is not None:
                    replied += 1
            else:
                db.commit()  # nothing to do, release lock

        logger.info("process_due_replies: replied=%s archived=%s", replied, archived)
        return {"replied": replied, "archived": archived}
    finally:
        db.close()


@celery_app.task(name="app.tasks.warmup_tasks.process_inbox_management", bind=True, max_retries=3)
def process_inbox_management(self):
    """Beat tick: run spam-detection/rescue + read/star/important on any
    inbound messages that haven't been classified yet. Claims each message
    row before processing so a redelivered task can't double-tag / double
    count the same message."""
    db = get_sync_db()
    processed = 0
    try:
        candidate_ids = db.execute(
            select(Message.id).where(Message.folder == MessageFolder.UNKNOWN)
        ).scalars().all()

        for message_id in candidate_ids:
            message = db.execute(
                select(Message).where(Message.id == message_id).with_for_update(skip_locked=True)
            ).scalar_one_or_none()
            if message is None:
                continue

            age = datetime.now(timezone.utc) - message.created_at.replace(tzinfo=timezone.utc)
            if age < timedelta(seconds=30):
                db.commit()
                continue

            inbox_manager.process_inbound_message(db, message)
            processed += 1

        logger.info("process_inbox_management: processed=%s", processed)
        return {"processed": processed}
    finally:
        db.close()
