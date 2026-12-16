import datetime
import uuid

from pydantic import BaseModel


class DailyStatPoint(BaseModel):
    date: datetime.date
    emails_sent: int
    emails_received: int
    replies_received: int
    landed_inbox: int
    landed_spam: int
    inbox_rate: float
    spam_rate: float


class MailboxStatsSummary(BaseModel):
    mailbox_id: uuid.UUID
    email_address: str
    emails_sent_today: int
    replies_received_today: int
    inbox_rate_7d: float
    spam_rate_7d: float
    reply_rate_7d: float
    health_score: int
    daily_series: list[DailyStatPoint]


class DashboardSummary(BaseModel):
    total_mailboxes: int
    active_warmup_jobs: int
    emails_sent_today: int
    replies_received_today: int
    inbox_rate_7d: float
    spam_rate_7d: float
    mailboxes: list[MailboxStatsSummary]
