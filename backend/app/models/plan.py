from __future__ import annotations

import enum
import uuid

from sqlalchemy import Boolean, CheckConstraint, Enum, ForeignKey, Integer, Numeric, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPkMixin


class BillingInterval(str, enum.Enum):
    MONTHLY = "monthly"
    QUARTERLY = "quarterly"
    YEARLY = "yearly"


class PlanTier(str, enum.Enum):
    STARTER = "starter"
    GROWTH = "growth"
    PRO = "pro"


class SubscriptionStatus(str, enum.Enum):
    ACTIVE = "active"
    PAST_DUE = "past_due"
    CANCELED = "canceled"
    TRIALING = "trialing"


class Plan(Base, UUIDPkMixin, TimestampMixin):
    """Catalog row for a sellable plan. Seeded once (see
    app.templates_data.seed_plans) — three tiers mirroring the standard
    'included mailboxes + per-extra-mailbox price + feature caps' shape
    used across this product category (Starter / Growth / Pro)."""
    __tablename__ = "plans"
    __table_args__ = (
        CheckConstraint("monthly_price_usd >= 0", name="ck_plans_monthly_price_non_negative"),
        CheckConstraint("included_mailboxes >= 0", name="ck_plans_included_mailboxes_non_negative"),
        CheckConstraint("extra_mailbox_price_usd >= 0", name="ck_plans_extra_mailbox_price_non_negative"),
        CheckConstraint("deliverability_test_credits >= 0", name="ck_plans_deliverability_credits_non_negative"),
        CheckConstraint("ai_insight_credits >= 0", name="ck_plans_ai_credits_non_negative"),
    )

    tier: Mapped[PlanTier] = mapped_column(Enum(PlanTier, name="plan_tier", values_callable=lambda obj: [e.value for e in obj]), unique=True)
    name: Mapped[str] = mapped_column(String(64))
    tagline: Mapped[str] = mapped_column(String(255))
    monthly_price_usd: Mapped[float] = mapped_column(Numeric(10, 2))
    included_mailboxes: Mapped[int] = mapped_column(Integer)
    extra_mailbox_price_usd: Mapped[float] = mapped_column(Numeric(10, 2))
    deliverability_test_credits: Mapped[int] = mapped_column(Integer, default=0)
    ai_insight_credits: Mapped[int] = mapped_column(Integer, default=0)
    priority_support: Mapped[bool] = mapped_column(Boolean, default=False)
    api_access: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    # Lemon Squeezy variant ids — a "variant" in LS is a specific
    # price+interval combination, so each billing interval this plan
    # offers needs its own variant configured in the LS dashboard.
    # Nullable because a freshly-seeded plan may not have LS wired up
    # yet in a given environment (dev/test).
    lemonsqueezy_monthly_variant_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lemonsqueezy_quarterly_variant_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lemonsqueezy_yearly_variant_id: Mapped[str | None] = mapped_column(String(64), nullable=True)

    subscriptions: Mapped[list["Subscription"]] = relationship(back_populates="plan")  # noqa: F821


class Subscription(Base, UUIDPkMixin, TimestampMixin):
    """One active (or historical) billing relationship between a User and
    a Plan. Kept provider-agnostic: `external_customer_id` /
    `external_subscription_id` are where a Stripe (or other PSP) customer
    and subscription id would be stored once real billing is wired in —
    this schema is billing-provider-ready but does not itself call any
    payment API."""
    __tablename__ = "subscriptions"
    __table_args__ = (
        CheckConstraint("extra_mailboxes_purchased >= 0", name="ck_subscriptions_extra_mailboxes_non_negative"),
        CheckConstraint("deliverability_credits_used >= 0", name="ck_subscriptions_deliverability_credits_used_non_negative"),
        CheckConstraint("ai_credits_used >= 0", name="ck_subscriptions_ai_credits_used_non_negative"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    plan_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("plans.id"), index=True)
    billing_interval: Mapped[BillingInterval] = mapped_column(
        Enum(BillingInterval, name="billing_interval", values_callable=lambda obj: [e.value for e in obj]), default=BillingInterval.MONTHLY
    )
    status: Mapped[SubscriptionStatus] = mapped_column(
        Enum(SubscriptionStatus, name="subscription_status", values_callable=lambda obj: [e.value for e in obj]), default=SubscriptionStatus.TRIALING
    )
    extra_mailboxes_purchased: Mapped[int] = mapped_column(Integer, default=0)
    deliverability_credits_used: Mapped[int] = mapped_column(Integer, default=0)
    ai_credits_used: Mapped[int] = mapped_column(Integer, default=0)
    credits_period_start: Mapped[str | None] = mapped_column(String(32), nullable=True)
    external_customer_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    external_subscription_id: Mapped[str | None] = mapped_column(String(128), nullable=True)

    plan: Mapped["Plan"] = relationship(back_populates="subscriptions")
