"""check constraints for value-range integrity

Revision ID: 0007_check_constraints
Revises: 0006_integrity_hardening
Create Date: 2026-08-13

Adds database-level CHECK constraints for every numeric column with a
known valid range that was previously enforced only by application code
(clamping in inbox_manager._recompute_health_score, the ramp curve in
warmup_engine.py, etc.). Application-level clamping is necessary but not
sufficient for "the database can't hold nonsense" — a future bug, an
admin script, a bulk import, or a raw SQL statement run outside the ORM
would otherwise be able to insert e.g. health_score = -50 or
daily_send_limit = -10 without the database objecting at all. These
constraints make that structurally impossible regardless of which code
path writes the row.

Deliberately NOT constrained: `threads.planned_reply_count` (kept to a
loose >= 0 rather than mirroring WARMUP_MIN/MAX_REPLIES from config,
since those are tunable application settings, not schema-level facts —
baking a specific 2-5 range into the database would make a future config
change require a migration for no real integrity benefit).
"""
from alembic import op

revision = "0007_check_constraints"
down_revision = "0006_integrity_hardening"
branch_labels = None
depends_on = None


CONSTRAINTS = [
    ("ck_mailboxes_health_score_range", "mailboxes", "health_score >= 0 AND health_score <= 100"),
    ("ck_mailboxes_daily_send_limit_non_negative", "mailboxes", "daily_send_limit >= 0"),
    ("ck_mailboxes_ramp_up_day_positive", "mailboxes", "ramp_up_day >= 1"),

    ("ck_statistics_health_score_snapshot_range", "statistics", "health_score_snapshot >= 0 AND health_score_snapshot <= 100"),
    ("ck_statistics_emails_sent_non_negative", "statistics", "emails_sent >= 0"),
    ("ck_statistics_emails_received_non_negative", "statistics", "emails_received >= 0"),
    ("ck_statistics_replies_received_non_negative", "statistics", "replies_received >= 0"),
    ("ck_statistics_landed_inbox_non_negative", "statistics", "landed_inbox >= 0"),
    ("ck_statistics_landed_spam_non_negative", "statistics", "landed_spam >= 0"),
    ("ck_statistics_moved_from_spam_non_negative", "statistics", "moved_from_spam >= 0"),

    ("ck_deliverability_checks_overall_score_range", "deliverability_checks", "overall_score >= 0 AND overall_score <= 100"),

    ("ck_warmup_jobs_emails_sent_total_non_negative", "warmup_jobs", "emails_sent_total >= 0"),
    ("ck_warmup_jobs_target_daily_volume_non_negative", "warmup_jobs", "target_daily_volume >= 0"),

    ("ck_threads_planned_reply_count_non_negative", "threads", "planned_reply_count >= 0"),
    ("ck_threads_replies_so_far_non_negative", "threads", "replies_so_far >= 0"),

    ("ck_plans_monthly_price_non_negative", "plans", "monthly_price_usd >= 0"),
    ("ck_plans_included_mailboxes_non_negative", "plans", "included_mailboxes >= 0"),
    ("ck_plans_extra_mailbox_price_non_negative", "plans", "extra_mailbox_price_usd >= 0"),
    ("ck_plans_deliverability_credits_non_negative", "plans", "deliverability_test_credits >= 0"),
    ("ck_plans_ai_credits_non_negative", "plans", "ai_insight_credits >= 0"),

    ("ck_subscriptions_extra_mailboxes_non_negative", "subscriptions", "extra_mailboxes_purchased >= 0"),
    ("ck_subscriptions_deliverability_credits_used_non_negative", "subscriptions", "deliverability_credits_used >= 0"),
    ("ck_subscriptions_ai_credits_used_non_negative", "subscriptions", "ai_credits_used >= 0"),

    ("ck_webhook_deliveries_attempt_count_non_negative", "webhook_deliveries", "attempt_count >= 0"),
]


def upgrade() -> None:
    for name, table, condition in CONSTRAINTS:
        op.create_check_constraint(name, table, condition)


def downgrade() -> None:
    for name, table, _ in reversed(CONSTRAINTS):
        op.drop_constraint(name, table, type_="check")
