"""Tests for MOD-024 odometer capture at service intake (SPECS §19.2)."""
import pytest_asyncio

from app.dependencies.auth import get_current_user
from app.main import app

_ODO = "/api/v1/provider/bookings/{id}/odometer"
_STATUS = "/api/v1/bookings/{id}/status"


@pytest_asyncio.fixture
async def as_owner(client, cancellation_graph):
    """Test client acting as the provider owner of the cancellation_graph."""
    app.dependency_overrides[get_current_user] = lambda: cancellation_graph.owner
    yield client
    app.dependency_overrides.pop(get_current_user, None)


async def test_provider_records_an_odometer_reading(as_owner, cancellation_graph):
    booking = await cancellation_graph.make_booking(status="confirmed")
    resp = await as_owner.post(
        _ODO.format(id=booking.id), json={"reading_km": 42000}
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["reading_km"] == 42000
    assert body["source"] == "service_visit"
    assert body["booking_id"] == booking.id


async def test_reading_lower_than_previous_is_rejected_422(as_owner, cancellation_graph):
    # AC-USAGE-002
    booking = await cancellation_graph.make_booking(status="confirmed")
    first = await as_owner.post(_ODO.format(id=booking.id), json={"reading_km": 42000})
    assert first.status_code == 201

    booking2 = await cancellation_graph.make_booking(status="confirmed")
    lower = await as_owner.post(
        _ODO.format(id=booking2.id), json={"reading_km": 41000}
    )
    assert lower.status_code == 422


async def test_reading_equal_or_higher_is_accepted(as_owner, cancellation_graph):
    booking = await cancellation_graph.make_booking(status="confirmed")
    await as_owner.post(_ODO.format(id=booking.id), json={"reading_km": 42000})

    booking2 = await cancellation_graph.make_booking(status="confirmed")
    higher = await as_owner.post(
        _ODO.format(id=booking2.id), json={"reading_km": 42500}
    )
    assert higher.status_code == 201


async def test_booking_cannot_start_service_without_a_reading(
    as_owner, cancellation_graph
):
    # BR-USAGE-002
    booking = await cancellation_graph.make_booking(status="confirmed")
    resp = await as_owner.put(
        _STATUS.format(id=booking.id), json={"status": "in_progress"}
    )
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "UNPROCESSABLE"


async def test_booking_starts_service_once_a_reading_exists(
    as_owner, cancellation_graph
):
    booking = await cancellation_graph.make_booking(status="confirmed")
    rec = await as_owner.post(
        _ODO.format(id=booking.id), json={"reading_km": 42000}
    )
    assert rec.status_code == 201

    resp = await as_owner.put(
        _STATUS.format(id=booking.id), json={"status": "in_progress"}
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "in_progress"


from datetime import datetime, timedelta, timezone

from app.models.vehicle_usage import OdometerReading, VehicleUsage


async def test_recording_a_reading_calibrates_the_monthly_km_band(
    as_owner, cancellation_graph, db
):
    # BR-USAGE-003: with a prior reading 60 days old, a new reading that implies
    # ~1500 km/month corrects a self-reported "lt_500" band.
    vehicle = cancellation_graph.vehicle
    db.add(
        VehicleUsage(
            vehicle_id=vehicle.id, terrain_profile="city",
            monthly_km_band="lt_500", profile_source="registration",
        )
    )
    db.add(
        OdometerReading(
            vehicle_id=vehicle.id, reading_km=10000, source="service_visit",
            recorded_at=datetime.now(timezone.utc) - timedelta(days=60),
        )
    )
    await db.flush()

    booking = await cancellation_graph.make_booking(status="confirmed")
    resp = await as_owner.post(
        _ODO.format(id=booking.id), json={"reading_km": 13000}
    )
    assert resp.status_code == 201

    usage = await db.get(VehicleUsage, vehicle.id)
    await db.refresh(usage)
    assert usage.monthly_km_band != "lt_500"          # band overridden
    assert usage.calibration_note is not None          # customer informed
