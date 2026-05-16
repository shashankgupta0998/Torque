"""Characterization tests for the authentication flow (SPECS §4.3)."""

import pytest

_REGISTER = "/api/v1/auth/register"


def _new_user(email="newcustomer@test.com"):
    return {
        "name": "Test Customer",
        "email": email,
        "phone": "9876543210",
        "password": "Secure1!pass",
    }


async def test_register_creates_a_customer(client):
    resp = await client.post(_REGISTER, json=_new_user())
    assert resp.status_code == 201
    body = resp.json()
    assert body["user"]["role"] == "customer"
    assert body["user"]["kyc_status"] == "pending"
    assert body["user"]["email"] == "newcustomer@test.com"
    assert body["access_token"]
    assert body["token_type"] == "bearer"


async def test_register_rejects_duplicate_email(client):
    first = await client.post(_REGISTER, json=_new_user("dupe@test.com"))
    assert first.status_code == 201
    second = await client.post(_REGISTER, json=_new_user("dupe@test.com"))
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "EMAIL_EXISTS"


async def test_register_rejects_weak_password(client):
    payload = _new_user("weakpw@test.com")
    payload["password"] = "alllowercase"  # no digit, no special char
    resp = await client.post(_REGISTER, json=payload)
    assert resp.status_code == 422


_LOGIN = "/api/v1/auth/login"


async def test_login_succeeds_with_correct_password(client):
    await client.post(_REGISTER, json=_new_user("loginok@test.com"))
    resp = await client.post(
        _LOGIN, json={"email": "loginok@test.com", "password": "Secure1!pass"}
    )
    assert resp.status_code == 200
    assert resp.json()["access_token"]
    assert resp.json()["user"]["email"] == "loginok@test.com"


async def test_login_rejects_wrong_password(client):
    await client.post(_REGISTER, json=_new_user("loginbad@test.com"))
    resp = await client.post(
        _LOGIN, json={"email": "loginbad@test.com", "password": "Wrong1!pass"}
    )
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "INVALID_CREDENTIALS"


async def test_login_locks_account_after_five_failures(client, db, fake_redis):
    # NOTE: POST /auth/login carries an IP-based rate limit of 5 req/min
    # (§6.13). Driving 6 wrong-password HTTP calls would trip that limiter
    # (429) before the BR-AUTH-004 lockout (423) could be observed. This
    # test characterizes the *account lockout* in auth_service.login_user
    # directly, which is the behaviour under test.
    from app.core.errors import AppException
    from app.schemas.auth import LoginDTO
    from app.services import auth_service

    await client.post(_REGISTER, json=_new_user("lockme@test.com"))

    for _ in range(5):
        try:
            await auth_service.login_user(
                LoginDTO(email="lockme@test.com", password="Wrong1!pass"),
                db,
                fake_redis,
            )
        except AppException:
            pass  # each wrong attempt raises 401 / 423

    # 6th attempt — even with the CORRECT password — is locked out
    with pytest.raises(AppException) as exc_info:
        await auth_service.login_user(
            LoginDTO(email="lockme@test.com", password="Secure1!pass"),
            db,
            fake_redis,
        )
    assert exc_info.value.status_code == 423
    assert exc_info.value.code == "ACCOUNT_LOCKED"


_REFRESH = "/api/v1/auth/refresh"


async def test_refresh_rotates_token_and_old_token_is_rejected(client):
    # Register — sets the HttpOnly refresh_token cookie on the client
    await client.post(_REGISTER, json=_new_user("refresh@test.com"))
    old_token = client.cookies.get("refresh_token")
    assert old_token is not None

    # First refresh — succeeds, rotates the cookie
    first = await client.post(_REFRESH)
    assert first.status_code == 200
    assert first.json()["access_token"]

    # Reusing the OLD token must be rejected (AC-AUTH-004)
    reused = await client.post(_REFRESH, cookies={"refresh_token": old_token})
    assert reused.status_code == 401


async def test_password_hash_never_appears_in_auth_responses(client):
    register = await client.post(_REGISTER, json=_new_user("nohash@test.com"))
    assert "password_hash" not in register.text

    login = await client.post(
        _LOGIN, json={"email": "nohash@test.com", "password": "Secure1!pass"}
    )
    assert "password_hash" not in login.text
