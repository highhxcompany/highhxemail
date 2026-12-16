import uuid

from pydantic import BaseModel, ConfigDict


class EmailTemplateRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    category: str
    body: str
    tone: str
    language: str
    is_active: bool


class EmailTemplateCreate(BaseModel):
    category: str
    body: str
    tone: str = "neutral"
    language: str = "en"


class GeneratedEmailPreview(BaseModel):
    subject: str
    body: str
