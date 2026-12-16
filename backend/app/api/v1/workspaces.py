import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.mailbox import Mailbox
from app.models.user import User
from app.models.workspace import Workspace
from app.schemas.workspace import WorkspaceCreate, WorkspaceMailboxAssign, WorkspaceRead, WorkspaceUpdate

router = APIRouter(prefix="/workspaces", tags=["Workspaces"])


async def _get_owned_workspace(workspace_id: uuid.UUID, current_user: User, db: AsyncSession) -> Workspace:
    result = await db.execute(select(Workspace).where(Workspace.id == workspace_id, Workspace.owner_id == current_user.id))
    workspace = result.scalar_one_or_none()
    if workspace is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found")
    return workspace


@router.get("", response_model=list[WorkspaceRead])
async def list_workspaces(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Workspace).where(Workspace.owner_id == current_user.id))
    return result.scalars().all()


@router.post("", response_model=WorkspaceRead, status_code=status.HTTP_201_CREATED)
async def create_workspace(payload: WorkspaceCreate, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    workspace = Workspace(owner_id=current_user.id, **payload.model_dump())
    db.add(workspace)
    await db.commit()
    await db.refresh(workspace)
    return workspace


@router.patch("/{workspace_id}", response_model=WorkspaceRead)
async def update_workspace(
    workspace_id: uuid.UUID,
    payload: WorkspaceUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    workspace = await _get_owned_workspace(workspace_id, current_user, db)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(workspace, field, value)
    await db.commit()
    await db.refresh(workspace)
    return workspace


@router.delete("/{workspace_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_workspace(workspace_id: uuid.UUID, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    workspace = await _get_owned_workspace(workspace_id, current_user, db)
    # Mailboxes aren't deleted — FK is ondelete=SET NULL, they just become
    # ungrouped, same as a mailbox that was never assigned to a workspace.
    await db.delete(workspace)
    await db.commit()


@router.post("/{workspace_id}/mailboxes", response_model=WorkspaceRead)
async def assign_mailbox(
    workspace_id: uuid.UUID,
    payload: WorkspaceMailboxAssign,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    workspace = await _get_owned_workspace(workspace_id, current_user, db)
    mailbox = (
        await db.execute(select(Mailbox).where(Mailbox.id == payload.mailbox_id, Mailbox.owner_id == current_user.id))
    ).scalar_one_or_none()
    if mailbox is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mailbox not found")

    mailbox.workspace_id = workspace.id
    db.add(mailbox)
    await db.commit()
    await db.refresh(workspace)
    return workspace


@router.delete("/{workspace_id}/mailboxes/{mailbox_id}", status_code=status.HTTP_204_NO_CONTENT)
async def unassign_mailbox(
    workspace_id: uuid.UUID,
    mailbox_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _get_owned_workspace(workspace_id, current_user, db)  # ownership check
    mailbox = (
        await db.execute(select(Mailbox).where(Mailbox.id == mailbox_id, Mailbox.owner_id == current_user.id, Mailbox.workspace_id == workspace_id))
    ).scalar_one_or_none()
    if mailbox is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mailbox not found in this workspace")
    mailbox.workspace_id = None
    db.add(mailbox)
    await db.commit()
