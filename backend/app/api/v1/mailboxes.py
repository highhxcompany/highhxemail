import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.mailbox import Mailbox, WarmupStatus
from app.models.user import User
from app.models.warmup_job import JobStatus, WarmupJob
from app.models.webhook import WebhookEvent
from app.schemas.mailbox import MailboxRead, MailboxUpdate, WarmupJobRead

router = APIRouter(prefix="/mailboxes", tags=["Mailboxes"])


def _fire_webhook_sync(user_id: uuid.UUID, event: WebhookEvent, data: dict) -> None:
    """Routers use AsyncSession; webhook_service is written against a
    plain sync Session (shared with Celery tasks). Rather than duplicate
    the enqueue logic, open a short-lived sync session here — this is a
    fast, local DB write (no network I/O; actual HTTP delivery happens
    asynchronously via tasks/webhook_tasks.py), so the small sync/async
    mismatch cost is negligible."""
    from app.db.session import get_sync_db
    from app.services.webhook_service import enqueue_event

    sync_db = get_sync_db()
    try:
        enqueue_event(sync_db, user_id, event, data)
    finally:
        sync_db.close()


async def _get_owned_mailbox(mailbox_id: uuid.UUID, current_user: User, db: AsyncSession) -> Mailbox:
    result = await db.execute(select(Mailbox).where(Mailbox.id == mailbox_id, Mailbox.owner_id == current_user.id))
    mailbox = result.scalar_one_or_none()
    if mailbox is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mailbox not found")
    return mailbox


@router.get("", response_model=list[MailboxRead])
async def list_mailboxes(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Mailbox).where(Mailbox.owner_id == current_user.id))
    return result.scalars().all()


@router.get("/{mailbox_id}", response_model=MailboxRead)
async def get_mailbox(mailbox_id: uuid.UUID, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await _get_owned_mailbox(mailbox_id, current_user, db)


@router.patch("/{mailbox_id}", response_model=MailboxRead)
async def update_mailbox(
    mailbox_id: uuid.UUID,
    payload: MailboxUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    mailbox = await _get_owned_mailbox(mailbox_id, current_user, db)
    if payload.daily_send_limit is not None:
        mailbox.daily_send_limit = payload.daily_send_limit
    if payload.is_active is not None:
        mailbox.is_active = payload.is_active
    await db.commit()
    await db.refresh(mailbox)
    return mailbox


@router.delete("/{mailbox_id}", status_code=status.HTTP_204_NO_CONTENT)
async def disconnect_mailbox(mailbox_id: uuid.UUID, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    mailbox = await _get_owned_mailbox(mailbox_id, current_user, db)
    await db.delete(mailbox)
    await db.commit()


@router.post("/{mailbox_id}/warmup/start", response_model=WarmupJobRead)
async def start_warmup(mailbox_id: uuid.UUID, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    mailbox = await _get_owned_mailbox(mailbox_id, current_user, db)
    mailbox.warmup_status = WarmupStatus.RUNNING
    # A deliberate manual start always clears any prior auto-pause state
    # — this is a human overriding the automatic system, which should
    # take precedence over (and reset) whatever the anomaly-detection
    # loop was tracking. See services.anomaly_service.
    mailbox.auto_paused = False
    mailbox.auto_paused_at = None

    result = await db.execute(
        select(WarmupJob).where(WarmupJob.mailbox_id == mailbox.id, WarmupJob.status == JobStatus.ACTIVE)
    )
    job = result.scalar_one_or_none()
    if job is None:
        job = WarmupJob(mailbox_id=mailbox.id, status=JobStatus.ACTIVE, target_daily_volume=mailbox.daily_send_limit)
        db.add(job)
    else:
        job.status = JobStatus.ACTIVE

    await db.commit()
    await db.refresh(job)
    _fire_webhook_sync(current_user.id, WebhookEvent.WARMUP_STARTED, {
        "mailbox_id": str(mailbox.id), "email_address": mailbox.email_address,
    })
    return job


@router.post("/{mailbox_id}/warmup/pause", response_model=WarmupJobRead)
async def pause_warmup(mailbox_id: uuid.UUID, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    mailbox = await _get_owned_mailbox(mailbox_id, current_user, db)
    mailbox.warmup_status = WarmupStatus.PAUSED

    result = await db.execute(
        select(WarmupJob).where(WarmupJob.mailbox_id == mailbox.id, WarmupJob.status == JobStatus.ACTIVE)
    )
    job = result.scalar_one_or_none()
    if job is not None:
        job.status = JobStatus.PAUSED

    await db.commit()
    if job is not None:
        await db.refresh(job)
    _fire_webhook_sync(current_user.id, WebhookEvent.WARMUP_PAUSED, {
        "mailbox_id": str(mailbox.id), "email_address": mailbox.email_address,
    })
    return job


@router.post("/{mailbox_id}/warmup/stop", response_model=WarmupJobRead)
async def stop_warmup(mailbox_id: uuid.UUID, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    mailbox = await _get_owned_mailbox(mailbox_id, current_user, db)
    mailbox.warmup_status = WarmupStatus.STOPPED

    result = await db.execute(
        select(WarmupJob).where(WarmupJob.mailbox_id == mailbox.id, WarmupJob.status == JobStatus.ACTIVE)
    )
    job = result.scalar_one_or_none()
    if job is not None:
        job.status = JobStatus.COMPLETED

    await db.commit()
    if job is not None:
        await db.refresh(job)
    return job
