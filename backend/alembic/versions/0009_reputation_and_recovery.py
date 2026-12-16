"""domain reputation, bounce/category tracking, dead letters, auto-recovery

Revision ID: 0009_reputation_and_recovery
Revises: 0008_lemonsqueezy_variants
Create Date: 2026-08-18

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0009_reputation_and_recovery"
down_revision = "0008_lemonsqueezy_variants"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # --- Mailbox: auto-pause / recovery state + explainable recommendations ---
    op.add_column("mailboxes", sa.Column("auto_paused", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("mailboxes", sa.Column("auto_paused_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("mailboxes", sa.Column("last_ramp_reason", sa.Text(), nullable=True))

    # --- Message: bounce + inbox-category tracking ---
    op.add_column("messages", sa.Column("gmail_category", sa.String(32), nullable=True))
    op.add_column("messages", sa.Column("bounced", sa.Boolean(), server_default=sa.false(), nullable=False))

    # --- Statistic: bounce + promotions-tab counts ---
    op.add_column("statistics", sa.Column("landed_promotions", sa.Integer(), server_default="0", nullable=False))
    op.add_column("statistics", sa.Column("bounced", sa.Integer(), server_default="0", nullable=False))
    op.create_check_constraint("ck_statistics_landed_promotions_non_negative", "statistics", "landed_promotions >= 0")
    op.create_check_constraint("ck_statistics_bounced_non_negative", "statistics", "bounced >= 0")

    # --- Domain reputation ---
    op.create_table(
        "domain_reputations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("domain", sa.String(255), nullable=False),
        sa.Column("reputation_score", sa.Integer(), server_default="100", nullable=False),
        sa.Column("mailbox_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("avg_inbox_rate", sa.Numeric(5, 2), server_default="0", nullable=False),
        sa.Column("avg_spam_rate", sa.Numeric(5, 2), server_default="0", nullable=False),
        sa.UniqueConstraint("domain", name="uq_domain_reputations_domain"),
        sa.CheckConstraint("reputation_score >= 0 AND reputation_score <= 100", name="ck_domain_reputations_score_range"),
        sa.CheckConstraint("mailbox_count >= 0", name="ck_domain_reputations_mailbox_count_non_negative"),
    )
    op.create_index("ix_domain_reputations_domain", "domain_reputations", ["domain"])

    op.create_table(
        "domain_reputation_history",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("domain", sa.String(255), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("reputation_score", sa.Integer(), server_default="100", nullable=False),
        sa.Column("mailbox_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("avg_inbox_rate", sa.Numeric(5, 2), server_default="0", nullable=False),
        sa.Column("avg_spam_rate", sa.Numeric(5, 2), server_default="0", nullable=False),
        sa.UniqueConstraint("domain", "date", name="uq_domain_reputation_history_domain_date"),
        sa.CheckConstraint("reputation_score >= 0 AND reputation_score <= 100", name="ck_domain_reputation_history_score_range"),
    )
    op.create_index("ix_domain_reputation_history_domain", "domain_reputation_history", ["domain"])
    op.create_index("ix_domain_reputation_history_date", "domain_reputation_history", ["date"])

    # --- Dead letter queue ---
    op.create_table(
        "dead_letter_jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("task_name", sa.String(128), nullable=False),
        sa.Column("mailbox_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("mailboxes.id", ondelete="SET NULL"), nullable=True),
        sa.Column("payload", sa.Text(), nullable=True),
        sa.Column("error", sa.Text(), nullable=False),
        sa.Column("attempt_count", sa.Integer(), server_default="1", nullable=False),
        sa.Column("resolved", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("attempt_count >= 0", name="ck_dead_letter_jobs_attempt_count_non_negative"),
    )
    op.create_index("ix_dead_letter_jobs_mailbox_id", "dead_letter_jobs", ["mailbox_id"])


def downgrade() -> None:
    op.drop_table("dead_letter_jobs")
    op.drop_table("domain_reputation_history")
    op.drop_table("domain_reputations")

    op.drop_constraint("ck_statistics_bounced_non_negative", "statistics", type_="check")
    op.drop_constraint("ck_statistics_landed_promotions_non_negative", "statistics", type_="check")
    op.drop_column("statistics", "bounced")
    op.drop_column("statistics", "landed_promotions")

    op.drop_column("messages", "bounced")
    op.drop_column("messages", "gmail_category")

    op.drop_column("mailboxes", "last_ramp_reason")
    op.drop_column("mailboxes", "auto_paused_at")
    op.drop_column("mailboxes", "auto_paused")
