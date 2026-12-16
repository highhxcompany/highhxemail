from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.domain_reputation import DomainReputation, DomainReputationHistory
from app.models.mailbox import Mailbox
from app.models.user import User
from app.schemas.domain_reputation import DomainReputationHistoryPoint, DomainReputationRead
from app.services.domain_reputation_service import extract_domain

router = APIRouter(prefix="/domain-reputation", tags=["Domain Reputation"])


async def _owned_domains(current_user: User, db: AsyncSession) -> set[str]:
    addresses = (await db.execute(select(Mailbox.email_address).where(Mailbox.owner_id == current_user.id))).scalars().all()
    return {extract_domain(addr) for addr in addresses}


@router.get("", response_model=list[DomainReputationRead])
async def list_domain_reputations(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    domains = await _owned_domains(current_user, db)
    if not domains:
        return []
    result = await db.execute(select(DomainReputation).where(DomainReputation.domain.in_(domains)))
    return result.scalars().all()


@router.get("/{domain}/history", response_model=list[DomainReputationHistoryPoint])
async def domain_reputation_history(domain: str, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    owned = await _owned_domains(current_user, db)
    if domain.lower() not in owned:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Domain not found in your account")

    result = await db.execute(
        select(DomainReputationHistory).where(DomainReputationHistory.domain == domain.lower()).order_by(DomainReputationHistory.date)
    )
    return result.scalars().all()
