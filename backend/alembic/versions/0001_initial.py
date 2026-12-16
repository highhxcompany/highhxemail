"""initial schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-08-04

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("hashed_password", sa.String(255), nullable=False),
        sa.Column("full_name", sa.String(255), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true()),
        sa.Column("is_admin", sa.Boolean(), server_default=sa.false()),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    warmup_status_enum = postgresql.ENUM("paused", "running", "stopped", name="warmup_status")

    op.create_table(
        "mailboxes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("owner_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE")),
        sa.Column("email_address", sa.String(255), nullable=False),
        sa.Column("provider", sa.String(50), server_default="gmail"),
        sa.Column("encrypted_refresh_token", sa.Text(), nullable=False),
        sa.Column("access_token", sa.Text(), nullable=True),
        sa.Column("access_token_expires_at", sa.String(64), nullable=True),
        sa.Column("scopes", sa.Text(), nullable=True),
        sa.Column("warmup_status", warmup_status_enum, server_default="paused"),
        sa.Column("daily_send_limit", sa.Integer(), server_default="5"),
        sa.Column("ramp_up_day", sa.Integer(), server_default="1"),
        sa.Column("health_score", sa.Integer(), server_default="100"),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true()),
    )
    op.create_index("ix_mailboxes_email_address", "mailboxes", ["email_address"], unique=True)

    op.create_table(
        "email_templates",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("category", sa.String(32), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("tone", sa.String(32), server_default="neutral"),
        sa.Column("language", sa.String(8), server_default="en"),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true()),
    )
    op.create_index("ix_email_templates_category", "email_templates", ["category"])

    job_status_enum = postgresql.ENUM("active", "paused", "completed", "failed", name="job_status")

    op.create_table(
        "warmup_jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("mailbox_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("mailboxes.id", ondelete="CASCADE")),
        sa.Column("status", job_status_enum, server_default="active"),
        sa.Column("emails_sent_total", sa.Integer(), server_default="0"),
        sa.Column("target_daily_volume", sa.Integer(), server_default="5"),
    )

    thread_status_enum = postgresql.ENUM("open", "archiving", "archived", name="thread_status")

    op.create_table(
        "threads",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("sender_mailbox_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("mailboxes.id", ondelete="CASCADE")),
        sa.Column("receiver_mailbox_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("mailboxes.id", ondelete="CASCADE")),
        sa.Column("gmail_thread_id", sa.String(128), nullable=True),
        sa.Column("subject", sa.String(500)),
        sa.Column("status", thread_status_enum, server_default="open"),
        sa.Column("planned_reply_count", sa.Integer(), server_default="3"),
        sa.Column("replies_so_far", sa.Integer(), server_default="0"),
    )
    op.create_index("ix_threads_gmail_thread_id", "threads", ["gmail_thread_id"])

    message_direction_enum = postgresql.ENUM("outbound", "inbound", name="message_direction")
    message_folder_enum = postgresql.ENUM("inbox", "spam", "unknown", "archived", name="message_folder")

    op.create_table(
        "messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("thread_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("threads.id", ondelete="CASCADE")),
        sa.Column("from_mailbox_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("mailboxes.id", ondelete="CASCADE")),
        sa.Column("to_mailbox_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("mailboxes.id", ondelete="CASCADE")),
        sa.Column("gmail_message_id", sa.String(128), nullable=True),
        sa.Column("direction", message_direction_enum, nullable=False),
        sa.Column("subject", sa.String(500)),
        sa.Column("body", sa.Text()),
        sa.Column("folder", message_folder_enum, server_default="unknown"),
        sa.Column("moved_from_spam", sa.Boolean(), server_default=sa.false()),
        sa.Column("is_read", sa.Boolean(), server_default=sa.false()),
        sa.Column("is_starred", sa.Boolean(), server_default=sa.false()),
        sa.Column("is_important", sa.Boolean(), server_default=sa.false()),
        sa.Column("is_replied", sa.Boolean(), server_default=sa.false()),
    )
    op.create_index("ix_messages_gmail_message_id", "messages", ["gmail_message_id"])

    op.create_table(
        "statistics",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("mailbox_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("mailboxes.id", ondelete="CASCADE")),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("emails_sent", sa.Integer(), server_default="0"),
        sa.Column("emails_received", sa.Integer(), server_default="0"),
        sa.Column("replies_received", sa.Integer(), server_default="0"),
        sa.Column("landed_inbox", sa.Integer(), server_default="0"),
        sa.Column("landed_spam", sa.Integer(), server_default="0"),
        sa.Column("moved_from_spam", sa.Integer(), server_default="0"),
        sa.Column("health_score_snapshot", sa.Integer(), server_default="100"),
        sa.UniqueConstraint("mailbox_id", "date", name="uq_mailbox_date"),
    )
    op.create_index("ix_statistics_date", "statistics", ["date"])

    op.create_table(
        "activity_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("mailbox_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("mailboxes.id", ondelete="SET NULL"), nullable=True),
        sa.Column("actor", sa.String(64)),
        sa.Column("action", sa.String(128)),
        sa.Column("status", sa.String(16)),
        sa.Column("detail", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("activity_logs")
    op.drop_table("statistics")
    op.drop_table("messages")
    op.drop_table("threads")
    op.drop_table("warmup_jobs")
    op.drop_table("email_templates")
    op.drop_table("mailboxes")
    op.drop_table("users")

    for enum_name in (
        "message_folder", "message_direction", "thread_status",
        "job_status", "warmup_status",
    ):
        postgresql.ENUM(name=enum_name).drop(op.get_bind(), checkfirst=True)
