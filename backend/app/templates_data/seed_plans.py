"""
Seeds the three sellable plan tiers. Run with:
    python -m app.templates_data.seed_plans

Idempotent: upserts by tier. Lemon Squeezy variant IDs are read from env
vars so the same seed script works across environments (test store vs
live store) without code changes — set these once you've created the
corresponding Products/Variants in the Lemon Squeezy dashboard:

    LS_STARTER_MONTHLY_VARIANT_ID / LS_STARTER_QUARTERLY_VARIANT_ID / LS_STARTER_YEARLY_VARIANT_ID
    LS_GROWTH_MONTHLY_VARIANT_ID  / LS_GROWTH_QUARTERLY_VARIANT_ID  / LS_GROWTH_YEARLY_VARIANT_ID
    LS_PRO_MONTHLY_VARIANT_ID     / LS_PRO_QUARTERLY_VARIANT_ID     / LS_PRO_YEARLY_VARIANT_ID

Left unset, plans seed with no variant IDs — /billing/checkout will
return 503 for that plan/interval until they're configured, while
/billing/subscribe (the dev bypass) keeps working regardless.
"""
from __future__ import annotations

import os
import sys

from app.db.session import get_sync_db
from app.models.plan import Plan, PlanTier


def _variant_ids(prefix: str) -> dict[str, str | None]:
    return {
        "lemonsqueezy_monthly_variant_id": os.environ.get(f"LS_{prefix}_MONTHLY_VARIANT_ID") or None,
        "lemonsqueezy_quarterly_variant_id": os.environ.get(f"LS_{prefix}_QUARTERLY_VARIANT_ID") or None,
        "lemonsqueezy_yearly_variant_id": os.environ.get(f"LS_{prefix}_YEARLY_VARIANT_ID") or None,
    }


PLAN_SEED = [
    dict(
        tier=PlanTier.STARTER,
        name="Starter",
        tagline="Best for freelancers and solo senders getting started",
        monthly_price_usd=39,
        included_mailboxes=10,
        extra_mailbox_price_usd=3.50,
        deliverability_test_credits=3,
        ai_insight_credits=3,
        priority_support=False,
        api_access=False,
        **_variant_ids("STARTER"),
    ),
    dict(
        tier=PlanTier.GROWTH,
        name="Growth",
        tagline="Best for small teams and mid-size outbound programs",
        monthly_price_usd=99,
        included_mailboxes=30,
        extra_mailbox_price_usd=3.25,
        deliverability_test_credits=10,
        ai_insight_credits=10,
        priority_support=False,
        api_access=False,
        **_variant_ids("GROWTH"),
    ),
    dict(
        tier=PlanTier.PRO,
        name="Pro",
        tagline="Best for agencies running warm-up across many clients",
        monthly_price_usd=299,
        included_mailboxes=100,
        extra_mailbox_price_usd=3.00,
        deliverability_test_credits=30,
        ai_insight_credits=30,
        priority_support=True,
        api_access=True,
        **_variant_ids("PRO"),
    ),
]


def main() -> None:
    db = get_sync_db()
    try:
        for row in PLAN_SEED:
            existing = db.query(Plan).filter(Plan.tier == row["tier"]).one_or_none()
            if existing:
                for k, v in row.items():
                    setattr(existing, k, v)
            else:
                db.add(Plan(**row))
        db.commit()
        print(f"Seeded {len(PLAN_SEED)} plans.")
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
