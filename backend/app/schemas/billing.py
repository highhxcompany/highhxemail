import uuid

from pydantic import BaseModel, ConfigDict

from app.models.plan import BillingInterval, PlanTier, SubscriptionStatus


class PlanRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tier: PlanTier
    name: str
    tagline: str
    monthly_price_usd: float
    included_mailboxes: int
    extra_mailbox_price_usd: float
    deliverability_test_credits: int
    ai_insight_credits: int
    priority_support: bool
    api_access: bool


class SubscriptionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    plan: PlanRead
    billing_interval: BillingInterval
    status: SubscriptionStatus
    extra_mailboxes_purchased: int


class SubscribeRequest(BaseModel):
    tier: PlanTier
    billing_interval: BillingInterval = BillingInterval.MONTHLY


class CheckoutRequest(BaseModel):
    tier: PlanTier
    billing_interval: BillingInterval = BillingInterval.MONTHLY


class CheckoutResponse(BaseModel):
    checkout_url: str


class UsageRead(BaseModel):
    mailbox_limit: int
    mailboxes_used: int
    mailboxes_remaining: int
    plan_tier: PlanTier | None
