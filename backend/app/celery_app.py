from celery import Celery
from celery.schedules import crontab

from app.core.config import settings

celery_app = Celery(
    "email_warmup",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=[
        "app.tasks.warmup_tasks",
        "app.tasks.scheduler_tasks",
        "app.tasks.token_refresh_tasks",
        "app.tasks.deliverability_tasks",
        "app.tasks.gmail_watch_tasks",
        "app.tasks.webhook_tasks",
        "app.tasks.domain_reputation_tasks",
        "app.tasks.bounce_detection_tasks",
    ],
)

from app.core.logging import setup_sentry  # noqa: E402

setup_sentry()

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_default_retry_delay=60,
    broker_connection_retry_on_startup=True,
    task_default_queue="default",
    task_routes={
        # Sending is the highest-value, most quota-sensitive work — its own
        # queue/worker pool so a burst of inbox-management or stats work
        # never delays an in-flight warm-up conversation.
        "app.tasks.warmup_tasks.run_warmup_cycle": {"queue": "sending"},
        "app.tasks.warmup_tasks.process_due_replies": {"queue": "sending"},
        # Inbox management (spam rescue, read/star/important) is its own
        # queue: high call volume, lower urgency than sending.
        "app.tasks.warmup_tasks.process_inbox_management": {"queue": "inbox"},
        "app.tasks.gmail_watch_tasks.*": {"queue": "inbox"},
        "app.tasks.webhook_tasks.*": {"queue": "inbox"},
        "app.tasks.bounce_detection_tasks.*": {"queue": "inbox"},
        # Stats/token refresh/deliverability checks are background
        # housekeeping — fine to starve briefly under load.
        "app.tasks.scheduler_tasks.*": {"queue": "housekeeping"},
        "app.tasks.token_refresh_tasks.*": {"queue": "housekeeping"},
        "app.tasks.deliverability_tasks.*": {"queue": "housekeeping"},
        "app.tasks.domain_reputation_tasks.*": {"queue": "housekeeping"},
    },
    task_queue_max_priority=10,
    task_default_priority=5,
)

celery_app.conf.beat_schedule = {
    # Every 5 minutes: consider starting a new warm-up conversation per
    # eligible mailbox (the task itself enforces daily limits + working
    # hours, so this is a cheap "tick" that fans out work).
    "warmup-cycle-tick": {
        "task": "app.tasks.warmup_tasks.run_warmup_cycle",
        "schedule": 300.0,
    },
    # Every minute: process any replies/archivals whose randomized delay
    # has elapsed.
    "process-due-replies": {
        "task": "app.tasks.warmup_tasks.process_due_replies",
        "schedule": 60.0,
    },
    # Every 2 minutes: run inbox management (spam rescue, read/star/important)
    # for messages that haven't been processed yet.
    "process-inbound-inbox-management": {
        "task": "app.tasks.warmup_tasks.process_inbox_management",
        "schedule": 120.0,
    },
    # Hourly: roll up per-mailbox daily statistics snapshot.
    "rollup-daily-statistics": {
        "task": "app.tasks.scheduler_tasks.rollup_daily_statistics",
        "schedule": crontab(minute=0),
    },
    # Daily at 00:15 UTC: ramp up daily send limits for active mailboxes.
    "ramp-up-daily-limits": {
        "task": "app.tasks.scheduler_tasks.ramp_up_daily_limits",
        "schedule": crontab(hour=0, minute=15),
    },
    # Daily at 02:00 UTC: hard-delete accounts past their GDPR soft-delete
    # grace period.
    "purge-soft-deleted-users": {
        "task": "app.tasks.scheduler_tasks.purge_soft_deleted_users",
        "schedule": crontab(hour=2, minute=0),
    },
    # Every 30 minutes: proactively refresh access tokens nearing expiry.
    "refresh-expiring-tokens": {
        "task": "app.tasks.token_refresh_tasks.refresh_expiring_tokens",
        "schedule": 1800.0,
    },
    # Daily: Gmail watch() subscriptions expire after ~7 days — renew any
    # nearing expiry so push-based inbox sync doesn't silently fall back
    # to nothing.
    "renew-gmail-watches": {
        "task": "app.tasks.gmail_watch_tasks.renew_expiring_watches",
        "schedule": crontab(hour=3, minute=0),
    },
    # Every minute: attempt delivery of any pending/retryable webhook events.
    "deliver-pending-webhooks": {
        "task": "app.tasks.webhook_tasks.deliver_pending_webhooks",
        "schedule": 60.0,
    },
    # Hourly: recompute domain-level reputation aggregates.
    "recompute-domain-reputations": {
        "task": "app.tasks.domain_reputation_tasks.recompute_domain_reputations",
        "schedule": crontab(minute=30),
    },
    # Hourly: resume any auto-paused mailbox whose recovery cooldown has elapsed.
    "attempt-mailbox-recovery": {
        "task": "app.tasks.scheduler_tasks.attempt_mailbox_recovery",
        "schedule": crontab(minute=45),
    },
    # Every 30 minutes: scan for delivery-status-notification bounces.
    "detect-bounces": {
        "task": "app.tasks.bounce_detection_tasks.detect_bounces",
        "schedule": 1800.0,
    },
}
