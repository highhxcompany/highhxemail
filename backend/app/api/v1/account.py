from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db, get_sync_db
from app.models.user import User

router = APIRouter(prefix="/account", tags=["Account"])


@router.get("/export")
async def export_my_data(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """GDPR Article 15 — full export of everything stored about the caller."""
    from app.services.gdpr_service import export_user_data

    # Reuses the sync-session implementation for one straightforward
    # reason: the export walks several relations that are easiest to
    # express with plain `.scalars().all()` calls without juggling
    # `await` on every join — safe here since it's read-only and scoped
    # to a single request.
    sync_db = get_sync_db()
    try:
        user = sync_db.get(User, current_user.id)
        data = export_user_data(sync_db, user)
    finally:
        sync_db.close()

    return JSONResponse(
        content=data,
        headers={"Content-Disposition": f'attachment; filename="warmup-data-export-{current_user.id}.json"'},
    )


@router.delete("/me", status_code=202)
async def delete_my_account(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """GDPR Article 17 — soft-deletes immediately (deactivates mailboxes,
    stops Gmail watches, anonymizes email); hard-delete follows after a
    30-day grace period via the scheduled purge task."""
    from app.services.gdpr_service import soft_delete_user

    sync_db = get_sync_db()
    try:
        user = sync_db.get(User, current_user.id)
        soft_delete_user(sync_db, user)
    finally:
        sync_db.close()

    return {"status": "scheduled_for_deletion", "grace_period_days": 30}
