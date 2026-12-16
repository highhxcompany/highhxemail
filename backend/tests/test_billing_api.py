import pytest

from tests.conftest import unique_email

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _register_and_login(client, email: str) -> str:
    await client.post("/api/v1/auth/register", json={
        "email": email, "password": "correct-horse-battery", "full_name": "Test",
    })
    login = await client.post("/api/v1/auth/login", json={"email": email, "password": "correct-horse-battery"})
    return login.json()["access_token"]


async def test_public_plans_list_requires_no_auth(client, seeded_plan):
    resp = await client.get("/api/v1/billing/plans")
    assert resp.status_code == 200
    tiers = [p["tier"] for p in resp.json()]
    assert "growth" in tiers


async def test_usage_with_no_subscription_is_zero_limit(client):
    token = await _register_and_login(client, unique_email())
    resp = await client.get("/api/v1/billing/usage", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["mailbox_limit"] == 0
    assert body["plan_tier"] is None


async def test_subscribe_then_usage_reflects_plan_limit(client, seeded_plan):
    token = await _register_and_login(client, unique_email())
    headers = {"Authorization": f"Bearer {token}"}

    resp = await client.post("/api/v1/billing/subscribe", json={"tier": "growth", "billing_interval": "monthly"}, headers=headers)
    assert resp.status_code == 201, resp.text
    assert resp.json()["status"] == "active"

    usage = await client.get("/api/v1/billing/usage", headers=headers)
    assert usage.status_code == 200
    body = usage.json()
    assert body["mailbox_limit"] == seeded_plan.included_mailboxes
    assert body["mailboxes_used"] == 0
    assert body["plan_tier"] == "growth"


async def test_subscribe_writes_billing_audit_log(client, seeded_plan):
    token = await _register_and_login(client, unique_email())
    headers = {"Authorization": f"Bearer {token}"}

    await client.post("/api/v1/billing/subscribe", json={"tier": "growth", "billing_interval": "monthly"}, headers=headers)
    logs = await client.get("/api/v1/billing/audit-log", headers=headers)
    assert logs.status_code == 200
    entries = logs.json()
    assert len(entries) == 1
    assert entries[0]["action"] == "subscribe"
    assert entries[0]["to_tier"] == "growth"


async def test_cancel_subscription(client, seeded_plan):
    token = await _register_and_login(client, unique_email())
    headers = {"Authorization": f"Bearer {token}"}

    await client.post("/api/v1/billing/subscribe", json={"tier": "growth", "billing_interval": "monthly"}, headers=headers)
    resp = await client.post("/api/v1/billing/cancel", headers=headers)
    assert resp.status_code == 200

    usage = await client.get("/api/v1/billing/usage", headers=headers)
    assert usage.json()["mailbox_limit"] == 0  # no active subscription anymore


async def test_gmail_oauth_start_requires_auth(client):
    resp = await client.get("/api/v1/gmail/oauth/start")
    assert resp.status_code == 401
