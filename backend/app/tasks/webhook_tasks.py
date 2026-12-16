from __future__ import annotations

from sqlalchemy import select

from app.celery_app import celery_app
from app.core.logging import get_logger
from app.db.session import get_sync_db
from app.models.webhook import WebhookDelivery
from app.services.webhook_service import deliver

logger = get_logger(__name__)

MAX_ATTEMPTS = 5


@celery_app.task(name="app.tasks.webhook_tasks.deliver_pending_webhooks", bind=True, max_retries=3)
def deliver_pending_webhooks(self):
    """Beat tick: attempts delivery of every pending/retryable
    WebhookDelivery. Rows past MAX_ATTEMPTS are left as permanently
    'failed' rather than retried forever."""
    db = get_sync_db()
    delivered, failed = 0, 0
    try:
        candidates = db.execute(
            select(WebhookDelivery.id).where(
                WebhookDelivery.status.in_(["pending", "failed"]),
                WebhookDelivery.attempt_count < MAX_ATTEMPTS,
            )
        ).scalars().all()

        for delivery_id in candidates:
            delivery = db.execute(
                select(WebhookDelivery).where(WebhookDelivery.id == delivery_id).with_for_update(skip_locked=True)
            ).scalar_one_or_none()
            if delivery is None:
                continue  # claimed by another worker this tick
            ok = deliver(db, delivery)
            if ok:
                delivered += 1
            else:
                failed += 1

        logger.info("deliver_pending_webhooks: delivered=%s failed=%s", delivered, failed)
        return {"delivered": delivered, "failed": failed}
    finally:
        db.close()
