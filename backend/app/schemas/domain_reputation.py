import datetime
import uuid

from pydantic import BaseModel, ConfigDict


class DomainReputationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    domain: str
    reputation_score: int
    mailbox_count: int
    avg_inbox_rate: float
    avg_spam_rate: float


class DomainReputationHistoryPoint(BaseModel):
    date: datetime.date
    reputation_score: int
    mailbox_count: int
    avg_inbox_rate: float
    avg_spam_rate: float
