import pytest

from tests.conftest import unique_email

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_register_then_login(client):
    email = unique_email()
    resp = await client.post("/api/v1/auth/register", json={
        "email": email, "password": "correct-horse-battery", "full_name": "Test",
    })
    assert resp.status_code == 201, resp.text
    assert resp.json()["email"] == email

    resp = await client.post("/api/v1/auth/login", json={"email": email, "password": "correct-horse-battery"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "access_token" in body and "refresh_token" in body


async def test_register_duplicate_email_conflicts(client):
    email = unique_email()
    payload = {"email": email, "password": "correct-horse-battery", "full_name": "Test"}
    resp1 = await client.post("/api/v1/auth/register", json=payload)
    assert resp1.status_code == 201

    resp2 = await client.post("/api/v1/auth/register", json=payload)
    assert resp2.status_code == 409


async def test_login_wrong_password_rejected(client):
    email = unique_email()
    await client.post("/api/v1/auth/register", json={
        "email": email, "password": "correct-horse-battery", "full_name": "Test",
    })
    resp = await client.post("/api/v1/auth/login", json={"email": email, "password": "wrong-password"})
    assert resp.status_code == 401


async def test_me_requires_auth(client):
    resp = await client.get("/api/v1/auth/me")
    assert resp.status_code == 401


async def test_me_returns_current_user(client):
    email = unique_email()
    await client.post("/api/v1/auth/register", json={
        "email": email, "password": "correct-horse-battery", "full_name": "Test",
    })
    login = await client.post("/api/v1/auth/login", json={"email": email, "password": "correct-horse-battery"})
    token = login.json()["access_token"]

    resp = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json()["email"] == email


async def test_refresh_token_issues_new_pair(client):
    email = unique_email()
    await client.post("/api/v1/auth/register", json={
        "email": email, "password": "correct-horse-battery", "full_name": "Test",
    })
    login = await client.post("/api/v1/auth/login", json={"email": email, "password": "correct-horse-battery"})
    refresh_token = login.json()["refresh_token"]

    resp = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})
    assert resp.status_code == 200
    assert "access_token" in resp.json()
