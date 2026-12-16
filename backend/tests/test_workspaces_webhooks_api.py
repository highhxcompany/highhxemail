import pytest

from tests.conftest import unique_email

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _register_and_login(client, email: str) -> str:
    await client.post("/api/v1/auth/register", json={
        "email": email, "password": "correct-horse-battery", "full_name": "Test",
    })
    login = await client.post("/api/v1/auth/login", json={"email": email, "password": "correct-horse-battery"})
    return login.json()["access_token"]


async def test_create_and_list_workspace(client):
    token = await _register_and_login(client, unique_email())
    headers = {"Authorization": f"Bearer {token}"}

    resp = await client.post("/api/v1/workspaces", json={"name": "Client A", "client_label": "Acme"}, headers=headers)
    assert resp.status_code == 201, resp.text
    workspace_id = resp.json()["id"]

    resp = await client.get("/api/v1/workspaces", headers=headers)
    assert resp.status_code == 200
    assert any(w["id"] == workspace_id for w in resp.json())


async def test_workspace_isolated_per_user(client):
    token_a = await _register_and_login(client, unique_email())
    token_b = await _register_and_login(client, unique_email())

    await client.post("/api/v1/workspaces", json={"name": "A's workspace"}, headers={"Authorization": f"Bearer {token_a}"})

    resp = await client.get("/api/v1/workspaces", headers={"Authorization": f"Bearer {token_b}"})
    assert resp.status_code == 200
    assert resp.json() == []


async def test_webhook_endpoint_lifecycle(client):
    token = await _register_and_login(client, unique_email())
    headers = {"Authorization": f"Bearer {token}"}

    resp = await client.post(
        "/api/v1/webhooks/endpoints",
        json={"url": "https://example.com/hook", "events": ["warmup.started"]},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["signing_secret"].startswith("whsec_")
    endpoint_id = body["id"]

    # GET (list) must never expose the signing secret
    resp = await client.get("/api/v1/webhooks/endpoints", headers=headers)
    assert resp.status_code == 200
    assert all("signing_secret" not in e for e in resp.json())

    resp = await client.delete(f"/api/v1/webhooks/endpoints/{endpoint_id}", headers=headers)
    assert resp.status_code == 204


async def test_webhook_endpoint_rejects_unknown_event(client):
    token = await _register_and_login(client, unique_email())
    resp = await client.post(
        "/api/v1/webhooks/endpoints",
        json={"url": "https://example.com/hook", "events": ["not.a.real.event"]},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 400


async def test_webhook_events_endpoint_is_public(client):
    resp = await client.get("/api/v1/webhooks/events")
    assert resp.status_code == 200
    events = resp.json()
    assert "warmup.started" in events
    assert "mailbox.auto_paused" in events
