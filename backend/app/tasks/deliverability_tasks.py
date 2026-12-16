from __future__ import annotations

import json

from sqlalchemy import select

from app.celery_app import celery_app
from app.core.logging import get_logger
from app.db.session import get_sync_db
from app.models.deliverability_check import DeliverabilityCheck
from app.models.mailbox import Mailbox
from app.services.deliverability_service import run_full_check

logger = get_logger(__name__)


@celery_app.task(name="app.tasks.deliverability_tasks.run_check", bind=True, max_retries=2)
def run_check(self, mailbox_id: str, dkim_selector: str | None = None):
    """Runs a real SPF/DKIM/DMARC/blacklist DNS check for the given
    mailbox's sending domain and persists the result. Credit consumption
    is handled by the caller (the API endpoint) before enqueueing this
    task, so a failed/slow DNS lookup never leaves a credit silently
    un-debited."""
    db = get_sync_db()
    try:
        mailbox = db.get(Mailbox, mailbox_id)
        if mailbox is None:
            logger.warning("run_check: mailbox %s not found", mailbox_id)
            return None

        domain = mailbox.email_address.split("@", 1)[-1]
        result = run_full_check(domain, dkim_selector)

        check = DeliverabilityCheck(
            mailbox_id=mailbox.id,
            domain=domain,
            spf_found=result["spf"]["found"],
            spf_record=result["spf"]["record"],
            spf_valid=result["spf"]["valid"],
            dkim_found=result["dkim"]["found"],
            dkim_selector=result["dkim"]["selector"],
            dkim_record=result["dkim"]["record"],
            dmarc_found=result["dmarc"]["found"],
            dmarc_record=result["dmarc"]["record"],
            dmarc_policy=result["dmarc"]["policy"],
            is_blacklisted=result["any_blacklisted"],
            blacklist_detail=json.dumps(result["blacklists"]),
            overall_score=result["score"],
        )
        db.add(check)
        db.commit()
        db.refresh(check)
        logger.info("Deliverability check for %s scored %s", domain, result["score"])
        return str(check.id)
    finally:
        db.close()
