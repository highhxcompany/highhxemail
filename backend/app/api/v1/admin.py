from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_admin
from app.core.config import settings
from app.db.session import get_db
from app.models.activity_log import ActivityLog
from app.models.dead_letter_job import DeadLetterJob
from app.models.mailbox import Mailbox, WarmupStatus
from app.models.plan import Plan
from app.models.user import User
from app.models.warmup_job import JobStatus, WarmupJob

router = APIRouter(prefix="/admin", tags=["Admin"])


@router.get("/overview")
async def admin_overview(current_admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    total_users = (await db.execute(select(func.count()).select_from(User))).scalar_one()
    total_mailboxes = (await db.execute(select(func.count()).select_from(Mailbox))).scalar_one()
    running_mailboxes = (
        await db.execute(select(func.count()).select_from(Mailbox).where(Mailbox.warmup_status == WarmupStatus.RUNNING))
    ).scalar_one()
    active_jobs = (
        await db.execute(select(func.count()).select_from(WarmupJob).where(WarmupJob.status == JobStatus.ACTIVE))
    ).scalar_one()

    return {
        "total_users": total_users,
        "total_mailboxes": total_mailboxes,
        "running_mailboxes": running_mailboxes,
        "active_warmup_jobs": active_jobs,
    }


@router.get("/users")
async def list_users(current_admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(User))
    return [
        {"id": str(u.id), "email": u.email, "is_active": u.is_active, "is_admin": u.is_admin}
        for u in result.scalars().all()
    ]


@router.get("/logs")
async def recent_activity_logs(
    limit: int = 100,
    current_admin: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(ActivityLog).order_by(ActivityLog.created_at.desc()).limit(limit))
    return [
        {
            "id": str(log.id),
            "mailbox_id": str(log.mailbox_id) if log.mailbox_id else None,
            "actor": log.actor,
            "action": log.action,
            "status": log.status,
            "detail": log.detail,
            "created_at": log.created_at.isoformat(),
        }
        for log in result.scalars().all()
    ]


@router.get("/billing/config-check")
async def billing_config_check(current_admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    """Verifies the Lemon Squeezy deployment is actually ready to take
    payments, instead of finding out from a customer's failed checkout.
    Checks three independent things:
      1. API key + store id authenticate against the real Lemon Squeezy API.
      2. A webhook signing secret is set (checkout works without one, but
         subscriptions would never activate — silently broken).
      3. Every active Plan has a variant id configured for every billing
         interval it's sold at (monthly/quarterly/yearly), so a customer
         picking any combination on the pricing page can actually check out.
    """
    from app.services.lemonsqueezy_service import check_config

    api_check = check_config()

    plans = (await db.execute(select(Plan).where(Plan.is_active.is_(True)))).scalars().all()
    missing_variants = []
    for plan in plans:
        for interval, variant_id in (
            ("monthly", plan.lemonsqueezy_monthly_variant_id),
            ("quarterly", plan.lemonsqueezy_quarterly_variant_id),
            ("yearly", plan.lemonsqueezy_yearly_variant_id),
        ):
            if not variant_id:
                missing_variants.append(f"{plan.tier.value}/{interval}")

    ready = api_check["configured"] and bool(settings.LEMONSQUEEZY_WEBHOOK_SECRET) and not missing_variants

    return {
        "ready_for_production": ready,
        "api_connection": api_check,
        "webhook_secret_configured": bool(settings.LEMONSQUEEZY_WEBHOOK_SECRET),
        "missing_variant_ids": missing_variants,
        "checkout_success_redirect": f"{settings.FRONTEND_URL}/mailboxes?checkout=success",
    }


@router.get("/dead-letters")
async def list_dead_letters(
    resolved: bool = False,
    limit: int = 100,
    current_admin: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    """Operator worklist of permanently-failed pipeline operations (see
    services/dead_letter_service.py). Defaults to unresolved only."""
    result = await db.execute(
        select(DeadLetterJob).where(DeadLetterJob.resolved.is_(resolved)).order_by(DeadLetterJob.created_at.desc()).limit(limit)
    )
    return [
        {
            "id": str(job.id),
            "task_name": job.task_name,
            "mailbox_id": str(job.mailbox_id) if job.mailbox_id else None,
            "payload": job.payload,
            "error": job.error,
            "attempt_count": job.attempt_count,
            "resolved": job.resolved,
            "created_at": job.created_at.isoformat(),
        }
        for job in result.scalars().all()
    ]


@router.post("/dead-letters/{job_id}/resolve")
async def resolve_dead_letter(job_id: str, current_admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    job = await db.get(DeadLetterJob, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dead letter job not found")
    job.resolved = True
    job.resolved_at = datetime.now(timezone.utc)
    await db.commit()
    return {"status": "resolved"}
