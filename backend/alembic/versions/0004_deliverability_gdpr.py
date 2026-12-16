"""deliverability checks, billing audit, credits, soft-delete

Revision ID: 0004_deliverability_gdpr
Revises: 0003_gmail_watch
Create Date: 2026-08-06

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0004_deliverability_gdpr"
down_revision = "0003_gmail_watch"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))

    op.add_column("subscriptions", sa.Column("deliverability_credits_used", sa.Integer(), server_default="0"))
    op.add_column("subscriptions", sa.Column("ai_credits_used", sa.Integer(), server_default="0"))
    op.add_column("subscriptions", sa.Column("credits_period_start", sa.String(32), nullable=True))

    op.create_table(
        "deliverability_checks",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("mailbox_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("mailboxes.id", ondelete="CASCADE")),
        sa.Column("domain", sa.String(255), nullable=False),
        sa.Column("spf_found", sa.Boolean(), server_default=sa.false()),
        sa.Column("spf_record", sa.Text(), nullable=True),
        sa.Column("spf_valid", sa.Boolean(), server_default=sa.false()),
        sa.Column("dkim_found", sa.Boolean(), server_default=sa.false()),
        sa.Column("dkim_selector", sa.String(64), nullable=True),
        sa.Column("dkim_record", sa.Text(), nullable=True),
        sa.Column("dmarc_found", sa.Boolean(), server_default=sa.false()),
        sa.Column("dmarc_record", sa.Text(), nullable=True),
        sa.Column("dmarc_policy", sa.String(32), nullable=True),
        sa.Column("overall_score", sa.Integer(), server_default="0"),
    )
    op.create_index("ix_deliverability_checks_mailbox_id", "deliverability_checks", ["mailbox_id"])

    op.create_table(
        "billing_audit_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE")),
        sa.Column("subscription_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("subscriptions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("from_tier", sa.String(32), nullable=True),
        sa.Column("to_tier", sa.String(32), nullable=True),
        sa.Column("detail", sa.Text(), nullable=True),
    )
    op.create_index("ix_billing_audit_logs_user_id", "billing_audit_logs", ["user_id"])


def downgrade() -> None:
    op.drop_table("billing_audit_logs")
    op.drop_table("deliverability_checks")
    op.drop_column("subscriptions", "credits_period_start")
    op.drop_column("subscriptions", "ai_credits_used")
    op.drop_column("subscriptions", "deliverability_credits_used")
    op.drop_column("users", "deleted_at")
