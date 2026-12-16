"""add plans and subscriptions

Revision ID: 0002_plans
Revises: 0001_initial
Create Date: 2026-08-05

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0002_plans"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    plan_tier_enum = postgresql.ENUM("starter", "growth", "pro", name="plan_tier")

    op.create_table(
        "plans",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("tier", plan_tier_enum, nullable=False),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("tagline", sa.String(255), nullable=False),
        sa.Column("monthly_price_usd", sa.Numeric(10, 2), nullable=False),
        sa.Column("included_mailboxes", sa.Integer(), nullable=False),
        sa.Column("extra_mailbox_price_usd", sa.Numeric(10, 2), nullable=False),
        sa.Column("deliverability_test_credits", sa.Integer(), server_default="0"),
        sa.Column("ai_insight_credits", sa.Integer(), server_default="0"),
        sa.Column("priority_support", sa.Boolean(), server_default=sa.false()),
        sa.Column("api_access", sa.Boolean(), server_default=sa.false()),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true()),
        sa.UniqueConstraint("tier", name="uq_plans_tier"),
    )

    billing_interval_enum = postgresql.ENUM("monthly", "quarterly", "yearly", name="billing_interval")
    subscription_status_enum = postgresql.ENUM("active", "past_due", "canceled", "trialing", name="subscription_status")

    op.create_table(
        "subscriptions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE")),
        sa.Column("plan_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("plans.id")),
        sa.Column("billing_interval", billing_interval_enum, server_default="monthly"),
        sa.Column("status", subscription_status_enum, server_default="trialing"),
        sa.Column("extra_mailboxes_purchased", sa.Integer(), server_default="0"),
        sa.Column("external_customer_id", sa.String(128), nullable=True),
        sa.Column("external_subscription_id", sa.String(128), nullable=True),
    )
    op.create_index("ix_subscriptions_user_id", "subscriptions", ["user_id"])


def downgrade() -> None:
    op.drop_table("subscriptions")
    op.drop_table("plans")
    for enum_name in ("subscription_status", "billing_interval", "plan_tier"):
        postgresql.ENUM(name=enum_name).drop(op.get_bind(), checkfirst=True)
