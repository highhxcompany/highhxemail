"""
Fires webhook events to customer-configured endpoints. Signing follows
the standard pattern (Stripe/GitHub-style): HMAC-SHA256 over the raw JSON
body using the endpoint's per-endpoint secret, sent as
`X-Warmup-Signature`. Receivers verify by recomputing the same HMAC over
the exact bytes they received and comparing with `hmac.compare_digest`.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from datetime import datetime, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models.webhook import WebhookDelivery, WebhookEndpoint, WebhookEvent

logger = get_logger(__name__)


def generate_signing_secret() -> str:
    return "whsec_" + secrets.token_urlsafe(32)


def sign_payload(secret: str, raw_body: bytes) -> str:
    return hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()


def _matches_subscription(endpoint: WebhookEndpoint, event: WebhookEvent) -> bool:
    subscribed = [e.strip() for e in endpoint.subscribed_events.split(",")]
    return "*" in subscribed or event.value in subscribed


def enqueue_event(db: Session, user_id, event: WebhookEvent, data: dict) -> int:
    """Creates a pending WebhookDelivery row for every active, subscribed
    endpoint owned by user_id. Returns the number enqueued. Actual HTTP
    delivery happens in tasks/webhook_tasks.py (async, retried on
    failure) — this function only ever touches the DB, so it's safe to
    call from inside request handlers or other Celery tasks without
    blocking on network I/O."""
    endpoints = db.execute(
        select(WebhookEndpoint).where(WebhookEndpoint.user_id == user_id, WebhookEndpoint.is_active.is_(True))
    ).scalars().all()

    payload = {
        "event": event.value,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "data": data,
    }

    enqueued = 0
    for endpoint in endpoints:
        if not _matches_subscription(endpoint, event):
            continue
        db.add(WebhookDelivery(
            endpoint_id=endpoint.id,
            event=event.value,
            payload=json.dumps(payload),
            status="pending",
        ))
        enqueued += 1
    if enqueued:
        db.commit()
    return enqueued


def deliver(db: Session, delivery: WebhookDelivery) -> bool:
    """Attempts one HTTP delivery. Returns True on 2xx response."""
    endpoint = db.get(WebhookEndpoint, delivery.endpoint_id)
    if endpoint is None or not endpoint.is_active:
        delivery.status = "failed"
        delivery.last_error = "endpoint no longer exists or is inactive"
        db.add(delivery)
        db.commit()
        return False

    raw_body = delivery.payload.encode()
    signature = sign_payload(endpoint.signing_secret, raw_body)

    delivery.attempt_count += 1
    try:
        resp = httpx.post(
            endpoint.url,
            content=raw_body,
            headers={
                "Content-Type": "application/json",
                "X-Warmup-Signature": signature,
                "X-Warmup-Event": delivery.event,
            },
            timeout=10.0,
        )
        delivery.response_status_code = resp.status_code
        if 200 <= resp.status_code < 300:
            delivery.status = "success"
            delivery.last_error = None
            db.add(delivery)
            db.commit()
            return True
        delivery.status = "failed"
        delivery.last_error = f"HTTP {resp.status_code}: {resp.text[:500]}"
    except httpx.HTTPError as exc:
        delivery.status = "failed"
        delivery.last_error = str(exc)[:500]

    db.add(delivery)
    db.commit()
    return False
