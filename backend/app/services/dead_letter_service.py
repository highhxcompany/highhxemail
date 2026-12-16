"""
Records permanently-failed pipeline operations. "Permanently failed"
means the retryable-error path in GmailService (tenacity, 5 attempts
with exponential backoff — see services/gmail_service.py) already ran
its course and still failed, or the failure was a non-retryable class to
begin with (e.g. a 403 permission error from a de-authorized mailbox).
Either way, by the time this is called there is nothing more automatic
retrying can do — an operator needs to look at it.
"""
from __future__ import annotations

import json

from sqlalchemy.orm import Session

from app.models.dead_letter_job import DeadLetterJob


def record_dead_letter(db: Session, task_name: str, mailbox_id, error: str, payload: dict | None = None, attempt_count: int = 1) -> DeadLetterJob:
    job = DeadLetterJob(
        task_name=task_name,
        mailbox_id=mailbox_id,
        payload=json.dumps(payload) if payload is not None else None,
        error=str(error)[:4000],
        attempt_count=attempt_count,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job
