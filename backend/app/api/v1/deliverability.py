import json
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.billing_audit_log import BillingAuditLog
from app.models.deliverability_check import DeliverabilityCheck
from app.models.mailbox import Mailbox
from app.models.plan import Plan, Subscription, SubscriptionStatus
from app.models.user import User
from app.models.webhook import WebhookEvent
from app.schemas.deliverability import DeliverabilityCheckRead, DeliverabilityCheckRequest
from app.services import credits_service
from app.services.deliverability_service import run_full_check

router = APIRouter(prefix="/deliverability", tags=["Deliverability"])


def _fire_webhook_sync(user_id, event: WebhookEvent, data: dict) -> None:
    from app.db.session import get_sync_db
    from app.services.webhook_service import enqueue_event

    sync_db = get_sync_db()
    try:
        enqueue_event(sync_db, user_id, event, data)
    finally:
        sync_db.close()


@router.post("/checks", response_model=DeliverabilityCheckRead, status_code=status.HTTP_201_CREATED)
async def create_check(
    payload: DeliverabilityCheckRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    mailbox = (
        await db.execute(select(Mailbox).where(Mailbox.id == payload.mailbox_id, Mailbox.owner_id == current_user.id))
    ).scalar_one_or_none()
    if mailbox is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mailbox not found")

    subscription = (
        await db.execute(
            select(Subscription).where(Subscription.user_id == current_user.id, Subscription.status == SubscriptionStatus.ACTIVE)
        )
    ).scalar_one_or_none()
    if subscription is None:
        raise HTTPException(status_code=status.HTTP_402_PAYMENT_REQUIRED, detail="No active subscription")

    plan = (await db.execute(select(Plan).where(Plan.id == subscription.plan_id))).scalar_one()

    credits_service.ensure_current_period(subscription)
    if credits_service.deliverability_credits_remaining(subscription, plan) <= 0:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail="No deliverability test credits remaining this period. Upgrade your plan for more.",
        )

    domain = mailbox.email_address.split("@", 1)[-1]
    result = run_full_check(domain, payload.dkim_selector)

    check = DeliverabilityCheck(
        mailbox_id=mailbox.id,
        domain=domain,
        spf_found=result["spf"]["found"],
        spf_record=result["spf"]["record"],
        spf_valid=result["spf"]["valid"],
        dkim_found=result["dkim"]["found"],
        dkim_selector=result["dkim"]["selector"],
        dkim_record=result["dkim"]["record"],
        dmarc_found=result["dmarc"]["found"],
        dmarc_record=result["dmarc"]["record"],
        dmarc_policy=result["dmarc"]["policy"],
        is_blacklisted=result["any_blacklisted"],
        blacklist_detail=json.dumps(result["blacklists"]),
        overall_score=result["score"],
    )
    db.add(check)

    credits_service.consume_deliverability_credit(subscription)
    db.add(subscription)

    db.add(BillingAuditLog(
        user_id=current_user.id,
        subscription_id=subscription.id,
        action="credit_consumed",
        detail=f"deliverability check for {domain}, score={result['score']}",
    ))

    await db.commit()
    await db.refresh(check)
    _fire_webhook_sync(current_user.id, WebhookEvent.DELIVERABILITY_CHECK_COMPLETED, {
        "mailbox_id": str(mailbox.id), "domain": domain, "score": result["score"],
        "is_blacklisted": result["any_blacklisted"],
    })
    return check


@router.get("/checks/{mailbox_id}", response_model=list[DeliverabilityCheckRead])
async def list_checks(
    mailbox_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    mailbox = (
        await db.execute(select(Mailbox).where(Mailbox.id == mailbox_id, Mailbox.owner_id == current_user.id))
    ).scalar_one_or_none()
    if mailbox is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mailbox not found")

    result = await db.execute(
        select(DeliverabilityCheck).where(DeliverabilityCheck.mailbox_id == mailbox_id).order_by(DeliverabilityCheck.created_at.desc())
    )
    return result.scalars().all()
