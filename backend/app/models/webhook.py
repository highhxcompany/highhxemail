from __future__ import annotations

import enum
import uuid

from sqlalchemy import Boolean, CheckConstraint, Enum, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPkMixin


class WebhookEvent(str, enum.Enum):
    WARMUP_STARTED = "warmup.started"
    WARMUP_PAUSED = "warmup.paused"
    MAILBOX_HEALTH_DROPPED = "mailbox.health_dropped"
    MAILBOX_AUTO_PAUSED = "mailbox.auto_paused"
    MAILBOX_AUTO_RESUMED = "mailbox.auto_resumed"
    DELIVERABILITY_CHECK_COMPLETED = "deliverability.check_completed"
    SUBSCRIPTION_CHANGED = "subscription.changed"


class WebhookEndpoint(Base, UUIDPkMixin, TimestampMixin):
    """A customer-configured HTTPS endpoint that receives event payloads.
    Deliveries are signed with HMAC-SHA256 over the raw body using
    `signing_secret`, sent as the `X-Warmup-Signature` header — the
    standard pattern (Stripe/GitHub-style) so receivers can verify
    authenticity without a shared TLS client cert."""
    __tablename__ = "webhook_endpoints"

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    url: Mapped[str] = mapped_column(String(2048))
    signing_secret: Mapped[str] = mapped_column(String(128))
    subscribed_events: Mapped[str] = mapped_column(Text)  # comma-separated WebhookEvent values, "*" = all
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    deliveries: Mapped[list["WebhookDelivery"]] = relationship(back_populates="endpoint", cascade="all, delete-orphan")


class WebhookDelivery(Base, UUIDPkMixin, TimestampMixin):
    """One attempted delivery of one event to one endpoint. Kept even on
    success, for customer-facing delivery logs / retry visibility."""
    __tablename__ = "webhook_deliveries"
    __table_args__ = (
        CheckConstraint("attempt_count >= 0", name="ck_webhook_deliveries_attempt_count_non_negative"),
    )

    endpoint_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("webhook_endpoints.id", ondelete="CASCADE"), index=True)
    event: Mapped[str] = mapped_column(String(64))
    payload: Mapped[str] = mapped_column(Text)  # JSON-encoded
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending|success|failed
    response_status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    endpoint: Mapped["WebhookEndpoint"] = relationship(back_populates="deliveries")
