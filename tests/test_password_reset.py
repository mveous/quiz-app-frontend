from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import select

from app.core.security import hash_token
from app.database.session import AsyncSessionLocal
from app.models.auth import PasswordResetToken
from app.models.user import User
from app.services import auth_service as auth_service_module

pytestmark = pytest.mark.asyncio


def _capture_reset_url(monkeypatch):
    """Stands in for the real mailer and captures the reset URL a test needs
    the raw (unhashed) token from -- the API never returns it directly."""
    captured: dict[str, str] = {}

    async def _fake_send(to_email, full_name, reset_url):
        captured["url"] = reset_url

    monkeypatch.setattr(
        auth_service_module.email_service, "send_password_reset_email", _fake_send
    )
    return captured


def _token_from_url(url: str) -> str:
    query = parse_qs(urlsplit(url).query)
    return query["token"][0]


async def test_forgot_password_does_not_reveal_whether_account_exists(client):
    response = await client.post(
        "/api/v1/auth/forgot-password", json={"email": "nobody@example.com"}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["data"] is None


async def test_forgot_password_for_inactive_user_does_not_send_or_error(client, registered_user, monkeypatch):
    email = "inactive@example.com"
    await registered_user(email)
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(User).where(User.email == email))
        user = result.scalar_one()
        user.is_active = False
        await session.commit()

    captured = _capture_reset_url(monkeypatch)
    response = await client.post("/api/v1/auth/forgot-password", json={"email": email})

    assert response.status_code == 200
    assert "url" not in captured


async def test_reset_password_with_garbage_token_returns_generic_401(client):
    response = await client.post(
        "/api/v1/auth/reset-password",
        json={"token": "not-a-real-token", "new_password": "N3wStrongPassw0rd!"},
    )
    assert response.status_code == 401
    body = response.json()
    assert body["success"] is False
    assert body["data"] is None


async def test_reset_password_rejects_password_shorter_than_minimum(client):
    response = await client.post(
        "/api/v1/auth/reset-password", json={"token": "whatever", "new_password": "short1"}
    )
    assert response.status_code == 422


async def test_full_round_trip_reset_then_login_with_new_password(client, registered_user, monkeypatch):
    email = "roundtrip@example.com"
    old_password = "Str0ngPassw0rd!"
    new_password = "AnotherStr0ngPassw0rd!"
    await registered_user(email, old_password)

    captured = _capture_reset_url(monkeypatch)
    await client.post("/api/v1/auth/forgot-password", json={"email": email})
    token = _token_from_url(captured["url"])

    reset_response = await client.post(
        "/api/v1/auth/reset-password", json={"token": token, "new_password": new_password}
    )
    assert reset_response.status_code == 200

    old_login = await client.post("/api/v1/auth/login", json={"email": email, "password": old_password})
    assert old_login.status_code == 401

    new_login = await client.post("/api/v1/auth/login", json={"email": email, "password": new_password})
    assert new_login.status_code == 200


async def test_reset_token_cannot_be_reused_after_consumption(client, registered_user, monkeypatch):
    email = "reuse@example.com"
    await registered_user(email)

    captured = _capture_reset_url(monkeypatch)
    await client.post("/api/v1/auth/forgot-password", json={"email": email})
    token = _token_from_url(captured["url"])

    first = await client.post(
        "/api/v1/auth/reset-password", json={"token": token, "new_password": "FirstNewPassw0rd!"}
    )
    assert first.status_code == 200

    second = await client.post(
        "/api/v1/auth/reset-password", json={"token": token, "new_password": "SecondNewPassw0rd!"}
    )
    assert second.status_code == 401


async def test_expired_reset_token_is_rejected(client, registered_user, monkeypatch):
    email = "expired@example.com"
    await registered_user(email)

    captured = _capture_reset_url(monkeypatch)
    await client.post("/api/v1/auth/forgot-password", json={"email": email})
    token = _token_from_url(captured["url"])

    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(PasswordResetToken).where(PasswordResetToken.token_hash == hash_token(token))
        )
        record = result.scalar_one()
        record.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        await session.commit()

    response = await client.post(
        "/api/v1/auth/reset-password", json={"token": token, "new_password": "N3wStrongPassw0rd!"}
    )
    assert response.status_code == 401


async def test_requesting_new_reset_link_invalidates_the_previous_one(client, registered_user, monkeypatch):
    email = "resend@example.com"
    await registered_user(email)

    captured = _capture_reset_url(monkeypatch)
    await client.post("/api/v1/auth/forgot-password", json={"email": email})
    first_token = _token_from_url(captured["url"])

    await client.post("/api/v1/auth/forgot-password", json={"email": email})
    second_token = _token_from_url(captured["url"])
    assert second_token != first_token

    stale_attempt = await client.post(
        "/api/v1/auth/reset-password", json={"token": first_token, "new_password": "N3wStrongPassw0rd!"}
    )
    assert stale_attempt.status_code == 401

    fresh_attempt = await client.post(
        "/api/v1/auth/reset-password", json={"token": second_token, "new_password": "N3wStrongPassw0rd!"}
    )
    assert fresh_attempt.status_code == 200


async def test_successful_reset_invalidates_other_outstanding_tokens(client, registered_user, monkeypatch):
    email = "multi-outstanding@example.com"
    await registered_user(email)

    captured = _capture_reset_url(monkeypatch)

    async with AsyncSessionLocal() as session:
        result = await session.execute(select(User).where(User.email == email))
        user = result.scalar_one()
        first_raw = "first-outstanding-raw-token"
        session.add(
            PasswordResetToken(
                user_id=user.id,
                token_hash=hash_token(first_raw),
                expires_at=datetime.now(timezone.utc) + timedelta(minutes=30),
            )
        )
        await session.commit()

    await client.post("/api/v1/auth/forgot-password", json={"email": email})
    second_token = _token_from_url(captured["url"])

    reset_response = await client.post(
        "/api/v1/auth/reset-password", json={"token": second_token, "new_password": "N3wStrongPassw0rd!"}
    )
    assert reset_response.status_code == 200

    stale_attempt = await client.post(
        "/api/v1/auth/reset-password", json={"token": first_raw, "new_password": "AnotherPassw0rd!"}
    )
    assert stale_attempt.status_code == 401


async def test_reset_password_revokes_existing_refresh_tokens(client, registered_user, monkeypatch):
    email = "revoke@example.com"
    _headers, tokens = await registered_user(email)
    old_refresh_token = tokens["refresh_token"]

    captured = _capture_reset_url(monkeypatch)
    await client.post("/api/v1/auth/forgot-password", json={"email": email})
    token = _token_from_url(captured["url"])
    await client.post(
        "/api/v1/auth/reset-password", json={"token": token, "new_password": "N3wStrongPassw0rd!"}
    )

    refresh_response = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": old_refresh_token}
    )
    assert refresh_response.status_code == 401
