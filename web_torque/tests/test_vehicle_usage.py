"""Tests for the MOD-024 driving profile at vehicle registration (SPECS §19.2)."""
import pytest_asyncio

from app.dependencies.auth import require_kyc_verified
from app.main import app
from app.models.user import User


@pytest_asyncio.fixture
async def kyc_customer(db):
    user = User(
        name="Usage Cust", email="usagecust@test.com", phone="9520000001",
        password_hash="x", role="customer", status="active", kyc_status="verified",
    )
    db.add(user)
    await db.flush()
    return user


@pytest_asyncio.fixture
async def customer_client(client, kyc_customer):
    app.dependency_overrides[require_kyc_verified] = lambda: kyc_customer
    yield client
    app.dependency_overrides.pop(require_kyc_verified, None)


_VEHICLE = "/api/v1/customers/me/vehicles"


def _payload(reg="KA01AB1234"):
    return {
        "registration_number": reg,
        "terrain_profile": "city",
        "monthly_km_band": "500_1500",
    }


async def test_add_vehicle_with_profile_persists_usage(customer_client):
    resp = await customer_client.post(_VEHICLE, json=_payload())
    assert resp.status_code == 201
    body = resp.json()
    assert body["terrain_profile"] == "city"
    assert body["monthly_km_band"] == "500_1500"

    vid = body["id"]
    usage = await customer_client.get(f"{_VEHICLE}/{vid}/usage")
    assert usage.status_code == 200
    assert usage.json()["terrain_profile"] == "city"
    assert usage.json()["profile_source"] == "registration"


async def test_add_vehicle_without_profile_is_rejected_422(customer_client):
    # AC-USAGE-001: no driving profile → 422
    resp = await customer_client.post(
        _VEHICLE, json={"registration_number": "KA01AB9999"}
    )
    assert resp.status_code == 422


async def test_add_vehicle_with_invalid_terrain_is_rejected_422(customer_client):
    payload = _payload(reg="KA01AB8888")
    payload["terrain_profile"] = "moon"
    resp = await customer_client.post(_VEHICLE, json=payload)
    assert resp.status_code == 422


async def test_usage_profile_is_editable_later(customer_client):
    created = await customer_client.post(_VEHICLE, json=_payload(reg="KA02CD0001"))
    vid = created.json()["id"]

    updated = await customer_client.post(
        f"{_VEHICLE}/{vid}/usage",
        json={"terrain_profile": "rough", "monthly_km_band": "gt_3000"},
    )
    assert updated.status_code == 200
    assert updated.json()["terrain_profile"] == "rough"

    fetched = await customer_client.get(f"{_VEHICLE}/{vid}/usage")
    assert fetched.json()["terrain_profile"] == "rough"
    assert fetched.json()["monthly_km_band"] == "gt_3000"


async def test_vehicle_list_includes_the_profile(customer_client):
    await customer_client.post(_VEHICLE, json=_payload(reg="KA03EF0001"))

    listing = await customer_client.get(_VEHICLE)
    assert listing.status_code == 200
    rows = listing.json()
    assert len(rows) == 1
    assert rows[0]["terrain_profile"] == "city"
    assert rows[0]["monthly_km_band"] == "500_1500"
