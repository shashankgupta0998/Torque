"""Tests for MOD-024 odometer-calibrated distance estimation (SPECS §19.2)."""
from datetime import datetime, timedelta, timezone

import pytest_asyncio

from app.models.user import User
from app.models.vehicle import Vehicle
from app.models.vehicle_usage import OdometerReading, VehicleUsage
from app.services import usage_service


def test_band_for_km_maps_each_range():
    assert usage_service.band_for_km(200) == "lt_500"
    assert usage_service.band_for_km(900) == "500_1500"
    assert usage_service.band_for_km(2000) == "1500_3000"
    assert usage_service.band_for_km(5000) == "gt_3000"
    # band boundaries are lower-inclusive
    assert usage_service.band_for_km(500) == "500_1500"
    assert usage_service.band_for_km(3000) == "gt_3000"


def _reading(km, days_ago):
    now = datetime.now(timezone.utc)
    return OdometerReading(
        vehicle_id=1, reading_km=km, source="service_visit",
        recorded_at=now - timedelta(days=days_ago),
    )


def test_measured_monthly_km_needs_two_readings():
    assert usage_service.measured_monthly_km([]) is None
    assert usage_service.measured_monthly_km([_reading(10000, 0)]) is None


def test_measured_monthly_km_computes_the_delta_rate():
    # 3000 km over 60 days ≈ 1500 km / 30-day month
    readings = [_reading(10000, 60), _reading(13000, 0)]
    measured = usage_service.measured_monthly_km(readings)
    assert measured is not None
    assert 1400 < measured < 1600


def test_measured_monthly_km_ignores_non_service_visit_readings():
    now = datetime.now(timezone.utc)
    readings = [
        _reading(10000, 60),
        OdometerReading(
            vehicle_id=1, reading_km=99999, source="self_report",
            recorded_at=now,
        ),
        _reading(13000, 0),
    ]
    measured = usage_service.measured_monthly_km(readings)
    assert 1400 < measured < 1600


@pytest_asyncio.fixture
async def usage_vehicle(db):
    """A customer + vehicle + a registration-time vehicle_usage row."""
    customer = User(
        name="Calib Cust", email="calibcust@test.com", phone="9530000001",
        password_hash="x", role="customer", status="active", kyc_status="verified",
    )
    db.add(customer)
    await db.flush()
    vehicle = Vehicle(
        customer_id=customer.id, registration_number="KA09CALIB1",
        make="Maruti", model_name="Swift", year=2021, rc_owner_name="Calib Cust",
        verification_source="manual", verification_status="pending",
    )
    db.add(vehicle)
    await db.flush()
    db.add(
        VehicleUsage(
            vehicle_id=vehicle.id, terrain_profile="city",
            monthly_km_band="lt_500", profile_source="registration",
        )
    )
    await db.flush()
    return vehicle


async def test_calibrate_vehicle_no_correction_with_fewer_than_two_readings(
    db, usage_vehicle
):
    result = await usage_service.calibrate_vehicle(usage_vehicle.id, db)
    assert result.corrected is False
    # self-reported band is untouched
    usage = await db.get(VehicleUsage, usage_vehicle.id)
    assert usage.monthly_km_band == "lt_500"
    assert usage.calibration_note is None


async def test_calibrate_vehicle_corrects_band_and_writes_note(db, usage_vehicle):
    now = datetime.now(timezone.utc)
    # self-reported lt_500, but the odometer shows ~1500 km/month
    db.add_all([
        OdometerReading(
            vehicle_id=usage_vehicle.id, reading_km=10000, source="service_visit",
            recorded_at=now - timedelta(days=60),
        ),
        OdometerReading(
            vehicle_id=usage_vehicle.id, reading_km=13000, source="service_visit",
            recorded_at=now,
        ),
    ])
    await db.flush()

    result = await usage_service.calibrate_vehicle(usage_vehicle.id, db)

    assert result.corrected is True
    assert result.effective_band != "lt_500"
    assert result.message is not None

    usage = await db.get(VehicleUsage, usage_vehicle.id)
    assert usage.monthly_km_band == result.effective_band  # stored band overridden
    assert usage.calibration_note == result.message


async def test_calibrate_vehicle_no_correction_when_measured_band_matches(
    db, usage_vehicle
):
    # self-reported lt_500, and the odometer also shows < 500 km/month
    now = datetime.now(timezone.utc)
    db.add_all([
        OdometerReading(
            vehicle_id=usage_vehicle.id, reading_km=10000, source="service_visit",
            recorded_at=now - timedelta(days=60),
        ),
        OdometerReading(
            vehicle_id=usage_vehicle.id, reading_km=10300, source="service_visit",
            recorded_at=now,
        ),
    ])
    await db.flush()

    result = await usage_service.calibrate_vehicle(usage_vehicle.id, db)

    assert result.corrected is False
    usage = await db.get(VehicleUsage, usage_vehicle.id)
    assert usage.monthly_km_band == "lt_500"
    assert usage.calibration_note is None
