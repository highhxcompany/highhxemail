from __future__ import annotations

from app.celery_app import celery_app
from app.core.logging import get_logger
from app.db.session import get_sync_db

logger = get_logger(__name__)


@celery_app.task(name="app.tasks.domain_reputation_tasks.recompute_domain_reputations", bind=True, max_retries=3)
def recompute_domain_reputations(self):
    """Hourly: recomputes DomainReputation + writes today's
    DomainReputationHistory snapshot for every domain with at least one
    active mailbox. See services.domain_reputation_service for the
    aggregation logic."""
    from app.services.domain_reputation_service import recompute_all_domain_reputations

    db = get_sync_db()
    try:
        touched = recompute_all_domain_reputations(db)
        logger.info("recompute_domain_reputations: touched=%s", touched)
        return {"touched": touched}
    finally:
        db.close()
