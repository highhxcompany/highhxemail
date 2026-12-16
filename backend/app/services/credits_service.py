"""
Tracks per-billing-period usage of the two credit pools each Plan grants
(deliverability_test_credits, ai_insight_credits). Kept intentionally
simple: a rolling 30-day window from `credits_period_start`, reset lazily
the next time usage is checked (no separate cron needed, though
scheduler_tasks.rollup_daily_statistics touching every active mailbox
daily means a stale period is caught quickly regardless).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.models.plan import Plan, Subscription

PERIOD_LENGTH_DAYS = 30


def ensure_current_period(subscription: Subscription) -> bool:
    """Resets usage counters if the current period has elapsed. Returns
    True if a reset happened (caller should persist the change)."""
    now = datetime.now(timezone.utc)
    if subscription.credits_period_start is None:
        subscription.credits_period_start = now.isoformat()
        subscription.deliverability_credits_used = 0
        subscription.ai_credits_used = 0
        return True

    try:
        period_start = datetime.fromisoformat(subscription.credits_period_start)
    except ValueError:
        period_start = now

    if now - period_start >= timedelta(days=PERIOD_LENGTH_DAYS):
        subscription.credits_period_start = now.isoformat()
        subscription.deliverability_credits_used = 0
        subscription.ai_credits_used = 0
        return True
    return False


def deliverability_credits_remaining(subscription: Subscription, plan: Plan) -> int:
    return max(0, plan.deliverability_test_credits - subscription.deliverability_credits_used)


def ai_credits_remaining(subscription: Subscription, plan: Plan) -> int:
    return max(0, plan.ai_insight_credits - subscription.ai_credits_used)


def consume_deliverability_credit(subscription: Subscription) -> None:
    subscription.deliverability_credits_used += 1


def consume_ai_credit(subscription: Subscription) -> None:
    subscription.ai_credits_used += 1
