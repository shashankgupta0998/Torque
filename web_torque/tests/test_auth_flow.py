"""Characterization tests for the authentication flow (SPECS §4.3)."""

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
