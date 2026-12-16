import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.mailbox import WarmupStatus


class MailboxRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email_address: str
    provider: str
    workspace_id: uuid.UUID | None = None
    warmup_status: WarmupStatus
    daily_send_limit: int
    ramp_up_day: int
    health_score: int
    is_active: bool
    auto_paused: bool = False
    last_ramp_reason: str | None = None
    created_at: datetime


class MailboxUpdate(BaseModel):
    daily_send_limit: int | None = None
    is_active: bool | None = None


class WarmupJobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    mailbox_id: uuid.UUID
    status: str
    emails_sent_total: int
    target_daily_volume: int
