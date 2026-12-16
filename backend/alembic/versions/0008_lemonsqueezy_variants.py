"""lemonsqueezy variant ids on plans

Revision ID: 0008_lemonsqueezy_variants
Revises: 0007_check_constraints
Create Date: 2026-08-13

"""
from alembic import op
import sqlalchemy as sa

revision = "0008_lemonsqueezy_variants"
down_revision = "0007_check_constraints"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("plans", sa.Column("lemonsqueezy_monthly_variant_id", sa.String(64), nullable=True))
    op.add_column("plans", sa.Column("lemonsqueezy_quarterly_variant_id", sa.String(64), nullable=True))
    op.add_column("plans", sa.Column("lemonsqueezy_yearly_variant_id", sa.String(64), nullable=True))


def downgrade() -> None:
    op.drop_column("plans", "lemonsqueezy_yearly_variant_id")
    op.drop_column("plans", "lemonsqueezy_quarterly_variant_id")
    op.drop_column("plans", "lemonsqueezy_monthly_variant_id")
