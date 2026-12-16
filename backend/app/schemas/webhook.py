import uuid

from pydantic import BaseModel, ConfigDict, HttpUrl


class WebhookEndpointCreate(BaseModel):
    url: HttpUrl
    events: list[str] = ["*"]  # WebhookEvent values, or ["*"] for all


class WebhookEndpointRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    url: str
    subscribed_events: str
    is_active: bool
    signing_secret: str  # only ever returned on creation — see router docstring


class WebhookEndpointReadPublic(BaseModel):
    """What list/get returns — signing_secret omitted after creation,
    same pattern as an API key you only see once."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    url: str
    subscribed_events: str
    is_active: bool


class WebhookDeliveryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    event: str
    status: str
    response_status_code: int | None
    attempt_count: int
    last_error: str | None
