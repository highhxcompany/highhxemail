"""add gmail watch columns to mailboxes

Revision ID: 0003_gmail_watch
Revises: 0002_plans
Create Date: 2026-08-06

"""
from alembic import op
import sqlalchemy as sa

revision = "0003_gmail_watch"
down_revision = "0002_plans"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("mailboxes", sa.Column("watch_history_id", sa.String(64), nullable=True))
    op.add_column("mailboxes", sa.Column("watch_expires_at", sa.String(64), nullable=True))


def downgrade() -> None:
    op.drop_column("mailboxes", "watch_expires_at")
    op.drop_column("mailboxes", "watch_history_id")
