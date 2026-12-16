import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_admin, get_current_user
from app.db.session import get_db
from app.models.template import EmailTemplate
from app.models.user import User
from app.schemas.template import EmailTemplateCreate, EmailTemplateRead, GeneratedEmailPreview

router = APIRouter(prefix="/templates", tags=["Email Templates"])


@router.get("", response_model=list[EmailTemplateRead])
async def list_templates(
    category: str | None = Query(default=None),
    limit: int = Query(default=50, le=200),
    offset: int = 0,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(EmailTemplate)
    if category:
        stmt = stmt.where(EmailTemplate.category == category)
    stmt = stmt.offset(offset).limit(limit)
    result = await db.execute(stmt)
    return result.scalars().all()


@router.get("/count")
async def count_templates(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(EmailTemplate.category, func.count()).group_by(EmailTemplate.category))
    breakdown = {category: count for category, count in result.all()}
    return {"total": sum(breakdown.values()), "by_category": breakdown}


@router.post("", response_model=EmailTemplateRead, status_code=201)
async def create_template(
    payload: EmailTemplateCreate,
    current_admin: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    template = EmailTemplate(**payload.model_dump())
    db.add(template)
    await db.commit()
    await db.refresh(template)
    return template


@router.delete("/{template_id}", status_code=204)
async def delete_template(
    template_id: uuid.UUID,
    current_admin: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    template = await db.get(EmailTemplate, template_id)
    if template is not None:
        await db.delete(template)
        await db.commit()


@router.get("/preview", response_model=GeneratedEmailPreview)
async def preview_generated_email(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Synchronous preview of what the combinatorial engine would send —
    uses the sync engine under the hood via a throwaway session since the
    template_engine module is written against a plain Session interface."""
    from app.db.session import get_sync_db
    from app.services import template_engine

    sync_db = get_sync_db()
    try:
        subject, body = template_engine.generate_email(sync_db)
    finally:
        sync_db.close()
    return GeneratedEmailPreview(subject=subject, body=body)
