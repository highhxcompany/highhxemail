import datetime
import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.mailbox import Mailbox
from app.models.statistic import Statistic
from app.models.user import User
from app.models.warmup_job import JobStatus, WarmupJob
from app.schemas.stats import DailyStatPoint, DashboardSummary, MailboxStatsSummary

router = APIRouter(prefix="/statistics", tags=["Statistics"])


def _rate(numerator: int, denominator: int) -> float:
    return round((numerator / denominator) * 100, 1) if denominator else 0.0


async def _mailbox_summary(mailbox: Mailbox, db: AsyncSession) -> MailboxStatsSummary:
    since = datetime.date.today() - datetime.timedelta(days=7)
    result = await db.execute(
        select(Statistic).where(Statistic.mailbox_id == mailbox.id, Statistic.date >= since).order_by(Statistic.date)
    )
    rows = result.scalars().all()

    today = datetime.date.today()
    today_row = next((r for r in rows if r.date == today), None)

    total_landed = sum(r.landed_inbox + r.landed_spam for r in rows)
    total_inbox = sum(r.landed_inbox for r in rows)
    total_spam = sum(r.landed_spam for r in rows)
    total_sent = sum(r.emails_sent for r in rows)
    total_replies = sum(r.replies_received for r in rows)

    series = [
        DailyStatPoint(
            date=r.date,
            emails_sent=r.emails_sent,
            emails_received=r.emails_received,
            replies_received=r.replies_received,
            landed_inbox=r.landed_inbox,
            landed_spam=r.landed_spam,
            inbox_rate=_rate(r.landed_inbox, r.landed_inbox + r.landed_spam),
            spam_rate=_rate(r.landed_spam, r.landed_inbox + r.landed_spam),
        )
        for r in rows
    ]

    return MailboxStatsSummary(
        mailbox_id=mailbox.id,
        email_address=mailbox.email_address,
        emails_sent_today=today_row.emails_sent if today_row else 0,
        replies_received_today=today_row.replies_received if today_row else 0,
        inbox_rate_7d=_rate(total_inbox, total_landed),
        spam_rate_7d=_rate(total_spam, total_landed),
        reply_rate_7d=_rate(total_replies, total_sent),
        health_score=mailbox.health_score,
        daily_series=series,
    )


@router.get("/dashboard", response_model=DashboardSummary)
async def dashboard_summary(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Mailbox).where(Mailbox.owner_id == current_user.id))
    mailboxes = result.scalars().all()

    summaries = [await _mailbox_summary(mb, db) for mb in mailboxes]

    active_jobs_result = await db.execute(
        select(WarmupJob).join(Mailbox, Mailbox.id == WarmupJob.mailbox_id).where(
            Mailbox.owner_id == current_user.id, WarmupJob.status == JobStatus.ACTIVE
        )
    )
    active_jobs = active_jobs_result.scalars().all()

    inbox_rates = [s.inbox_rate_7d for s in summaries if s.inbox_rate_7d or s.spam_rate_7d]
    spam_rates = [s.spam_rate_7d for s in summaries if s.inbox_rate_7d or s.spam_rate_7d]

    return DashboardSummary(
        total_mailboxes=len(mailboxes),
        active_warmup_jobs=len(active_jobs),
        emails_sent_today=sum(s.emails_sent_today for s in summaries),
        replies_received_today=sum(s.replies_received_today for s in summaries),
        inbox_rate_7d=round(sum(inbox_rates) / len(inbox_rates), 1) if inbox_rates else 0.0,
        spam_rate_7d=round(sum(spam_rates) / len(spam_rates), 1) if spam_rates else 0.0,
        mailboxes=summaries,
    )


@router.get("/mailboxes/{mailbox_id}", response_model=MailboxStatsSummary)
async def mailbox_statistics(mailbox_id: uuid.UUID, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Mailbox).where(Mailbox.id == mailbox_id, Mailbox.owner_id == current_user.id))
    mailbox = result.scalar_one()
    return await _mailbox_summary(mailbox, db)
