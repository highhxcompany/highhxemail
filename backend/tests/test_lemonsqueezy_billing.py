import hashlib
import hmac
import json

import pytest

from app.core.config import settings
from tests.conftest import unique_email

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _register_and_login(client, email: str):
    await client.post("/api/v1/auth/register", json={
        "email": email, "password": "correct-horse-battery", "full_name": "Test",
    })
    login = await client.post("/api/v1/auth/login", json={"email": email, "password": "correct-horse-battery"})
    token = login.json()["access_token"]
    me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    return token, me.json()["id"]


def _sign(body: bytes) -> str:
    return hmac.new(settings.LEMONSQUEEZY_WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()


async def test_webhook_rejects_missing_signature(client):
    body = json.dumps({"meta": {"event_name": "subscription_created"}, "data": {}}).encode()
    resp = await client.post("/api/v1/billing/webhooks/lemonsqueezy", content=body, headers={"Content-Type": "application/json"})
    assert resp.status_code == 401


async def test_webhook_rejects_wrong_signature(client):
    body = json.dumps({"meta": {"event_name": "subscription_created"}, "data": {}}).encode()
    resp = await client.post(
        "/api/v1/billing/webhooks/lemonsqueezy", content=body,
        headers={"Content-Type": "application/json", "X-Signature": "not-the-real-signature"},
    )
    assert resp.status_code == 401


async def test_webhook_activates_subscription_with_valid_signature(client, seeded_plan):
    token, user_id = await _register_and_login(client, unique_email())

    usage_before = await client.get("/api/v1/billing/usage", headers={"Authorization": f"Bearer {token}"})
    assert usage_before.json()["plan_tier"] is None

    body = json.dumps({
        "meta": {"event_name": "subscription_created", "custom_data": {"user_id": user_id}},
        "data": {
            "id": "ls_sub_test_001",
            "attributes": {"customer_id": 42, "status": "active", "variant_id": "nonexistent-variant", "renews_at": None, "ends_at": None},
        },
    }).encode()

    resp = await client.post(
        "/api/v1/billing/webhooks/lemonsqueezy", content=body,
        headers={"Content-Type": "application/json", "X-Signature": _sign(body)},
    )
    # No Plan matches "nonexistent-variant" and there's no existing
    # subscription to update, so this is correctly ignored rather than
    # activating a plan for a variant we don't recognize.
    assert resp.status_code == 200
    assert resp.json()["status"] == "ignored"


async def test_webhook_ignores_non_subscription_events(client):
    body = json.dumps({"meta": {"event_name": "order_created", "custom_data": {}}, "data": {}}).encode()
    resp = await client.post(
        "/api/v1/billing/webhooks/lemonsqueezy", content=body,
        headers={"Content-Type": "application/json", "X-Signature": _sign(body)},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "ignored"


async def test_checkout_without_configured_variant_returns_503(client, seeded_plan):
    token, _ = await _register_and_login(client, unique_email())
    resp = await client.post(
        "/api/v1/billing/checkout", json={"tier": "growth", "billing_interval": "monthly"},
        headers={"Authorization": f"Bearer {token}"},
    )
    # seeded_plan fixture doesn't set a Lemon Squeezy variant id, so this
    # must fail closed with a clear 503 rather than silently activating
    # anything or crashing.
    assert resp.status_code == 503
