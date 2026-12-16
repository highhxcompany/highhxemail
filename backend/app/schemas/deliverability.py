import uuid

from pydantic import BaseModel, ConfigDict


class DeliverabilityCheckRequest(BaseModel):
    mailbox_id: uuid.UUID
    dkim_selector: str | None = None


class DeliverabilityCheckRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    mailbox_id: uuid.UUID
    domain: str
    spf_found: bool
    spf_record: str | None
    spf_valid: bool
    dkim_found: bool
    dkim_selector: str | None
    dkim_record: str | None
    dmarc_found: bool
    dmarc_record: str | None
    dmarc_policy: str | None
    is_blacklisted: bool
    overall_score: int
