"""
Lemon Squeezy integration: creates hosted checkout sessions and verifies
inbound webhook signatures. No subscription state is ever activated
locally on the strength of the client-side redirect alone — only a
signature-verified webhook event flips a Subscription to ACTIVE (see
api/v1/billing.py's /billing/webhooks/lemonsqueezy handler). This is the
correct trust boundary for any hosted-checkout payment processor: the
browser redirect can be spoofed or abandoned, the webhook (HMAC-signed
with a secret only Lemon Squeezy and this server know) cannot.
"""
from __future__ import annotations

import hashlib
import hmac
from typing import Any

import httpx

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class LemonSqueezyError(RuntimeError):
    pass


def _headers() -> dict[str, str]:
    return {
        "Accept": "application/vnd.api+json",
        "Content-Type": "application/vnd.api+json",
        "Authorization": f"Bearer {settings.LEMONSQUEEZY_API_KEY}",
    }


def create_checkout(
    variant_id: str,
    user_id: str,
    user_email: str,
    success_redirect_url: str,
) -> dict[str, Any]:
    """Creates a hosted checkout session for the given variant. Returns
    the raw Lemon Squeezy checkout resource; caller reads
    `data.attributes.url` for the redirect. `user_id` is embedded as
    checkout custom data so the webhook handler can attribute the
    resulting order/subscription back to a local user without relying on
    email matching (emails can differ between the account and the
    card/billing details)."""
    payload = {
        "data": {
            "type": "checkouts",
            "attributes": {
                "checkout_data": {
                    "email": user_email,
                    "custom": {"user_id": user_id},
                },
                "product_options": {
                    "redirect_url": success_redirect_url,
                },
            },
            "relationships": {
                "store": {"data": {"type": "stores", "id": settings.LEMONSQUEEZY_STORE_ID}},
                "variant": {"data": {"type": "variants", "id": variant_id}},
            },
        }
    }

    resp = httpx.post(f"{settings.LEMONSQUEEZY_API_BASE_URL}/checkouts", json=payload, headers=_headers(), timeout=15.0)
    if resp.status_code >= 400:
        logger.error("Lemon Squeezy checkout creation failed: %s %s", resp.status_code, resp.text[:500])
        raise LemonSqueezyError(f"Lemon Squeezy API error {resp.status_code}: {resp.text[:300]}")
    return resp.json()


def get_checkout_url(checkout_response: dict[str, Any]) -> str:
    return checkout_response["data"]["attributes"]["url"]


def check_config() -> dict[str, Any]:
    """Verifies the configured API key/store actually authenticate
    against Lemon Squeezy, without creating anything — used by
    GET /admin/billing/config-check so a misconfigured deployment is
    caught by a health check instead of discovered at a customer's
    checkout attempt."""
    if not settings.LEMONSQUEEZY_API_KEY or not settings.LEMONSQUEEZY_STORE_ID:
        return {"configured": False, "reason": "LEMONSQUEEZY_API_KEY or LEMONSQUEEZY_STORE_ID not set"}

    try:
        resp = httpx.get(
            f"{settings.LEMONSQUEEZY_API_BASE_URL}/stores/{settings.LEMONSQUEEZY_STORE_ID}",
            headers=_headers(),
            timeout=10.0,
        )
    except httpx.HTTPError as exc:
        return {"configured": False, "reason": f"network error reaching Lemon Squeezy: {exc}"}

    if resp.status_code == 401:
        return {"configured": False, "reason": "API key rejected (401) — check LEMONSQUEEZY_API_KEY"}
    if resp.status_code == 404:
        return {"configured": False, "reason": f"store id {settings.LEMONSQUEEZY_STORE_ID} not found (404) — check LEMONSQUEEZY_STORE_ID"}
    if resp.status_code >= 400:
        return {"configured": False, "reason": f"Lemon Squeezy API error {resp.status_code}: {resp.text[:200]}"}

    store_name = resp.json().get("data", {}).get("attributes", {}).get("name")
    return {"configured": True, "store_name": store_name, "webhook_secret_set": bool(settings.LEMONSQUEEZY_WEBHOOK_SECRET)}


def verify_webhook_signature(raw_body: bytes, signature_header: str | None) -> bool:
    """Lemon Squeezy signs webhook payloads as HMAC-SHA256 hex over the
    raw request body, sent in the X-Signature header. Must be checked
    against the exact bytes received — re-serializing parsed JSON before
    verifying (a common mistake) can change whitespace/key order and
    make a legitimate webhook fail verification."""
    if not signature_header or not settings.LEMONSQUEEZY_WEBHOOK_SECRET:
        return False
    expected = hmac.new(settings.LEMONSQUEEZY_WEBHOOK_SECRET.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header)


def extract_subscription_event(payload: dict[str, Any]) -> dict[str, Any]:
    """Normalizes the fields billing.py's webhook handler needs out of a
    Lemon Squeezy webhook payload, regardless of which subscription.*
    event name it is — they all share this attribute shape."""
    meta = payload.get("meta", {})
    event_name = meta.get("event_name", "")
    custom_data = meta.get("custom_data", {}) or {}

    data = payload.get("data", {})
    attributes = data.get("attributes", {}) or {}

    return {
        "event_name": event_name,
        "user_id": custom_data.get("user_id"),
        "lemonsqueezy_subscription_id": data.get("id"),
        "lemonsqueezy_customer_id": str(attributes.get("customer_id")) if attributes.get("customer_id") else None,
        "status": attributes.get("status"),  # active|on_trial|paused|past_due|unpaid|cancelled|expired
        "variant_id": str(attributes.get("variant_id")) if attributes.get("variant_id") else None,
        "renews_at": attributes.get("renews_at"),
        "ends_at": attributes.get("ends_at"),
    }
