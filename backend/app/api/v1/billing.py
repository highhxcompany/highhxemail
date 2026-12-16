import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.rate_limit import limiter
from app.db.session import get_db
from app.models.billing_audit_log import BillingAuditLog
from app.models.mailbox import Mailbox
from app.models.plan import Plan, Subscription, SubscriptionStatus
from app.models.user import User
from app.models.webhook import WebhookEvent
from app.schemas.billing import (
    CheckoutRequest,
    CheckoutResponse,
    PlanRead,
    SubscribeRequest,
    SubscriptionRead,
    UsageRead,
)

router = APIRouter(prefix="/billing", tags=["Billing"])

_LEMONSQUEEZY_STATUS_MAP = {
    "on_trial": SubscriptionStatus.TRIALING,
    "active": SubscriptionStatus.ACTIVE,
    "past_due": SubscriptionStatus.PAST_DUE,
    "unpaid": SubscriptionStatus.PAST_DUE,
    "paused": SubscriptionStatus.PAST_DUE,
    "cancelled": SubscriptionStatus.CANCELED,
    "expired": SubscriptionStatus.CANCELED,
}


def _fire_webhook_sync(user_id, event: WebhookEvent, data: dict) -> None:
    from app.db.session import get_sync_db
    from app.services.webhook_service import enqueue_event

    sync_db = get_sync_db()
    try:
        enqueue_event(sync_db, user_id, event, data)
    finally:
        sync_db.close()


@router.get("/plans", response_model=list[PlanRead])
async def list_plans(db: AsyncSession = Depends(get_db)):
    """Public — powers the marketing pricing page, no auth required."""
    result = await db.execute(select(Plan).where(Plan.is_active.is_(True)).order_by(Plan.monthly_price_usd))
    return result.scalars().all()


@router.get("/subscription", response_model=SubscriptionRead | None)
async def get_my_subscription(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Subscription)
        .where(Subscription.user_id == current_user.id, Subscription.status != SubscriptionStatus.CANCELED)
        .order_by(Subscription.created_at.desc())
    )
    return result.scalars().first()


@router.post("/checkout", response_model=CheckoutResponse)
@limiter.limit("10/minute")
async def create_checkout(
    request: Request,
    payload: CheckoutRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Real payment path: creates a Lemon Squeezy hosted checkout session
    and returns its URL for the frontend to redirect to. The
    subscription is NOT activated here — only the signature-verified
    /billing/webhooks/lemonsqueezy handler activates it, once Lemon
    Squeezy confirms payment actually succeeded."""
    if not settings.LEMONSQUEEZY_API_KEY or not settings.LEMONSQUEEZY_STORE_ID:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Payments are not configured on this deployment (LEMONSQUEEZY_API_KEY/STORE_ID unset).",
        )

    plan = (await db.execute(select(Plan).where(Plan.tier == payload.tier, Plan.is_active.is_(True)))).scalar_one_or_none()
    if plan is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plan not found")

    variant_id = {
        "monthly": plan.lemonsqueezy_monthly_variant_id,
        "quarterly": plan.lemonsqueezy_quarterly_variant_id,
        "yearly": plan.lemonsqueezy_yearly_variant_id,
    }[payload.billing_interval.value]

    if not variant_id:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"No Lemon Squeezy variant configured for {plan.tier.value}/{payload.billing_interval.value}.",
        )

    from app.services.lemonsqueezy_service import LemonSqueezyError, create_checkout, get_checkout_url

    try:
        checkout = create_checkout(
            variant_id=variant_id,
            user_id=str(current_user.id),
            user_email=current_user.email,
            success_redirect_url=f"{settings.FRONTEND_URL}/mailboxes?checkout=success",
        )
    except LemonSqueezyError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))

    return CheckoutResponse(checkout_url=get_checkout_url(checkout))


@router.post("/webhooks/lemonsqueezy", include_in_schema=False)
async def lemonsqueezy_webhook(request: Request, db: AsyncSession = Depends(get_db)):
    """Receives Lemon Squeezy's subscription_* webhook events. Signature
    verification is mandatory — this endpoint has no auth dependency
    (Lemon Squeezy calls it unauthenticated), so the HMAC check IS the
    authentication. See lemonsqueezy_service.verify_webhook_signature for
    why it must run against the raw body bytes, not re-serialized JSON."""
    raw_body = await request.body()
    signature = request.headers.get("X-Signature")

    from app.services.lemonsqueezy_service import extract_subscription_event, verify_webhook_signature

    if not verify_webhook_signature(raw_body, signature):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid webhook signature")

    import json
    payload = json.loads(raw_body)
    event = extract_subscription_event(payload)

    if not event["event_name"].startswith("subscription_"):
        return {"status": "ignored", "reason": "not a subscription event"}
    if not event["user_id"]:
        return {"status": "ignored", "reason": "no user_id in custom_data"}

    try:
        user_id = uuid.UUID(event["user_id"])
    except ValueError:
        return {"status": "ignored", "reason": "malformed user_id"}

    plan = (
        await db.execute(select(Plan).where(
            (Plan.lemonsqueezy_monthly_variant_id == event["variant_id"])
            | (Plan.lemonsqueezy_quarterly_variant_id == event["variant_id"])
            | (Plan.lemonsqueezy_yearly_variant_id == event["variant_id"])
        ))
    ).scalar_one_or_none()

    mapped_status = _LEMONSQUEEZY_STATUS_MAP.get(event["status"], SubscriptionStatus.PAST_DUE)

    existing = (
        await db.execute(select(Subscription).where(Subscription.user_id == user_id, Subscription.status != SubscriptionStatus.CANCELED))
    ).scalar_one_or_none()

    if existing is None:
        if plan is None:
            return {"status": "ignored", "reason": "unknown variant_id, no plan matched"}
        subscription = Subscription(
            user_id=user_id,
            plan_id=plan.id,
            status=mapped_status,
            external_customer_id=event["lemonsqueezy_customer_id"],
            external_subscription_id=event["lemonsqueezy_subscription_id"],
        )
        db.add(subscription)
        audit_action = "subscribe"
        previous_tier = None
    else:
        previous_tier_obj = (await db.execute(select(Plan).where(Plan.id == existing.plan_id))).scalar_one_or_none()
        previous_tier = previous_tier_obj.tier.value if previous_tier_obj else None
        if plan is not None:
            existing.plan_id = plan.id
        existing.status = mapped_status
        existing.external_customer_id = event["lemonsqueezy_customer_id"] or existing.external_customer_id
        existing.external_subscription_id = event["lemonsqueezy_subscription_id"] or existing.external_subscription_id
        subscription = existing
        audit_action = "webhook_status_update"

    await db.flush()
    db.add(BillingAuditLog(
        user_id=user_id,
        subscription_id=subscription.id,
        action=audit_action,
        from_tier=previous_tier,
        to_tier=plan.tier.value if plan else previous_tier,
        detail=f"lemonsqueezy_event={event['event_name']} status={event['status']}",
    ))
    await db.commit()

    _fire_webhook_sync(user_id, WebhookEvent.SUBSCRIPTION_CHANGED, {
        "action": audit_action, "source": "lemonsqueezy", "status": mapped_status.value,
    })
    return {"status": "processed"}


@router.post("/subscribe", response_model=SubscriptionRead, status_code=status.HTTP_201_CREATED)
async def subscribe(
    payload: SubscribeRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Dev/test-only bypass: activates a subscription immediately without
    any payment. Real production checkout is POST /billing/checkout,
    which redirects to Lemon Squeezy and only activates via the
    signature-verified /billing/webhooks/lemonsqueezy handler. This
    endpoint stays available so local dev and the integration test suite
    don't require a live Lemon Squeezy store to exercise plan-gated
    behavior (mailbox limits, credits, etc.) — it should not be exposed
    to real users once checkout is live; consider gating it behind
    `current_user.is_admin` or removing it entirely at that point.
    """
    plan_result = await db.execute(select(Plan).where(Plan.tier == payload.tier, Plan.is_active.is_(True)))
    plan = plan_result.scalar_one_or_none()
    if plan is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plan not found")

    existing_result = await db.execute(
        select(Subscription).where(Subscription.user_id == current_user.id, Subscription.status != SubscriptionStatus.CANCELED)
    )
    subscription = existing_result.scalar_one_or_none()
    previous_tier = None

    if subscription is None:
        subscription = Subscription(
            user_id=current_user.id,
            plan_id=plan.id,
            billing_interval=payload.billing_interval,
            status=SubscriptionStatus.ACTIVE,
        )
        db.add(subscription)
        audit_action = "subscribe"
    else:
        prev_plan = (await db.execute(select(Plan).where(Plan.id == subscription.plan_id))).scalar_one_or_none()
        previous_tier = prev_plan.tier.value if prev_plan else None
        subscription.plan_id = plan.id
        subscription.billing_interval = payload.billing_interval
        subscription.status = SubscriptionStatus.ACTIVE
        audit_action = "upgrade" if prev_plan and plan.monthly_price_usd > prev_plan.monthly_price_usd else "downgrade"

    await db.flush()  # ensure subscription.id is populated for the audit FK
    db.add(BillingAuditLog(
        user_id=current_user.id,
        subscription_id=subscription.id,
        action=audit_action,
        from_tier=previous_tier,
        to_tier=plan.tier.value,
        detail=f"billing_interval={payload.billing_interval.value}",
    ))

    await db.commit()
    await db.refresh(subscription, attribute_names=["plan"])
    _fire_webhook_sync(current_user.id, WebhookEvent.SUBSCRIPTION_CHANGED, {
        "action": audit_action, "from_tier": previous_tier, "to_tier": plan.tier.value,
    })
    return subscription


@router.post("/cancel", status_code=status.HTTP_200_OK)
async def cancel_subscription(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Subscription).where(Subscription.user_id == current_user.id, Subscription.status == SubscriptionStatus.ACTIVE)
    )
    subscription = result.scalar_one_or_none()
    if subscription is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No active subscription")

    plan = (await db.execute(select(Plan).where(Plan.id == subscription.plan_id))).scalar_one_or_none()
    subscription.status = SubscriptionStatus.CANCELED

    db.add(BillingAuditLog(
        user_id=current_user.id,
        subscription_id=subscription.id,
        action="cancel",
        from_tier=plan.tier.value if plan else None,
        to_tier=None,
    ))

    await db.commit()
    _fire_webhook_sync(current_user.id, WebhookEvent.SUBSCRIPTION_CHANGED, {
        "action": "cancel", "from_tier": plan.tier.value if plan else None, "to_tier": None,
    })
    return {"status": "canceled"}


@router.get("/audit-log")
async def billing_audit_log(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(BillingAuditLog).where(BillingAuditLog.user_id == current_user.id).order_by(BillingAuditLog.created_at.desc())
    )
    return [
        {
            "id": str(log.id),
            "action": log.action,
            "from_tier": log.from_tier,
            "to_tier": log.to_tier,
            "detail": log.detail,
            "created_at": log.created_at.isoformat(),
        }
        for log in result.scalars().all()
    ]


@router.get("/usage", response_model=UsageRead)
async def get_usage(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Drives the 'connect mailbox' limit check: included_mailboxes (from
    plan) + extra_mailboxes_purchased vs. mailboxes actually connected."""
    sub_result = await db.execute(
        select(Subscription).where(Subscription.user_id == current_user.id, Subscription.status == SubscriptionStatus.ACTIVE)
    )
    subscription = sub_result.scalar_one_or_none()

    mailbox_count_result = await db.execute(
        select(func.count()).select_from(Mailbox).where(Mailbox.owner_id == current_user.id)
    )
    mailboxes_used = mailbox_count_result.scalar_one()

    if subscription is None:
        limit = 0
        tier = None
    else:
        plan_result = await db.execute(select(Plan).where(Plan.id == subscription.plan_id))
        plan = plan_result.scalar_one()
        limit = plan.included_mailboxes + subscription.extra_mailboxes_purchased
        tier = plan.tier

    return UsageRead(
        mailbox_limit=limit,
        mailboxes_used=mailboxes_used,
        mailboxes_remaining=max(0, limit - mailboxes_used),
        plan_tier=tier,
    )
