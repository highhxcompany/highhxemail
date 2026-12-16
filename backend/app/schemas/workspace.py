import uuid

from pydantic import BaseModel, ConfigDict


class WorkspaceCreate(BaseModel):
    name: str
    client_label: str | None = None
    notes: str | None = None


class WorkspaceUpdate(BaseModel):
    name: str | None = None
    client_label: str | None = None
    notes: str | None = None


class WorkspaceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    client_label: str | None
    notes: str | None


class WorkspaceMailboxAssign(BaseModel):
    mailbox_id: uuid.UUID
