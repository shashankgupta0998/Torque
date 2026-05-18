"""Driver task state-machine tests — issue #4 (SPECS §5.2, §10, BR-DKYC-014)."""
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest_asyncio

from app.dependencies.auth import get_current_user
from app.main import app
from app.models.booking import Booking
from app.models.driver import DriverTask
from app.models.driver_kyc import DriverKYC
from app.models.provider import ServiceProvider
from app.models.service import Service, ServiceCategory
from app.models.user import User
from app.models.vehicle import Vehicle


@pytest_asyncio.fixture
async def auth_client(client):
    def _as(user):
        app.dependency_overrides[get_current_user] = lambda: user
        return client

    yield _as
    app.dependency_overrides.pop(get_current_user, None)


@pytest_asyncio.fixture
async def driver_graph(db):
    """Provider + ops owner + two KYC-cleared drivers + a pickup booking.

    `make_task(status=...)` seeds a DriverTask for the booking at any status.
    """
    customer = User(
        name="Drv Cust", email="drvcust@test.com", phone="9600000001",
        password_hash="x", role="customer", status="active", kyc_status="verified",
    )
    owner = User(
        name="Drv Owner", email="drvowner@test.com", phone="9600000002",
        password_hash="x", role="provider_owner", status="active",
    )
    driver = User(
        name="Drv One", email="drv1@test.com", phone="9600000003",
        password_hash="x", role="driver", status="active", kyc_status="verified",
    )
    driver_two = User(
        name="Drv Two", email="drv2@test.com", phone="9600000004",
        password_hash="x", role="driver", status="active", kyc_status="verified",
    )
    uncleared = User(
        name="Drv Unc", email="drv3@test.com", phone="9600000005",
        password_hash="x", role="driver", status="active", kyc_status="verified",
    )
    db.add_all([customer, owner, driver, driver_two, uncleared])
    await db.flush()

    provider = ServiceProvider(
        user_id=owner.id, business_name="Drv Garage", address="1 Rd", city="Mumbai",
    )
    category = ServiceCategory(name="Drv Category")
    db.add_all([provider, category])
    await db.flush()

    owner.provider_id = provider.id
    driver.provider_id = provider.id
    driver_two.provider_id = provider.id
    uncleared.provider_id = provider.id

    service = Service(
        provider_id=provider.id, category_id=category.id, name="Service",
        price=Decimal("1000.00"), estimated_duration_mins=60,
    )
    vehicle = Vehicle(
        customer_id=customer.id, registration_number="MH01DR0001",
        make="Maruti", model_name="Swift", year=2021, rc_owner_name="Drv Cust",
        verification_source="digilocker", verification_status="verified",
    )
    # BR-DKYC-014: only `driver` and `driver_two` are cleared for assignment.
    db.add_all([
        service, vehicle,
        DriverKYC(driver_id=driver.id, overall_status="cleared"),
        DriverKYC(driver_id=driver_two.id, overall_status="cleared"),
        DriverKYC(driver_id=uncleared.id, overall_status="pending"),
    ])
    await db.flush()

    async def make_booking(status: str = "confirmed") -> Booking:
        booking = Booking(
            customer_id=customer.id, provider_id=provider.id, vehicle_id=vehicle.id,
            service_id=service.id, status=status, delivery_mode="pickup",
            scheduled_at=datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc),
            booking_fee=Decimal("50.00"), booking_fee_gst_amount=Decimal("9.00"),
            repair_cost=Decimal("1000.00"), repair_payment_status="pending",
            idempotency_key=f"drv-{status}-{id(object())}", version=1,
        )
        db.add(booking)
        await db.flush()
        return booking

    async def make_task(booking: Booking, status: str = "assigned") -> DriverTask:
        task = DriverTask(
            booking_id=booking.id, driver_id=driver.id, status=status,
        )
        db.add(task)
        await db.flush()
        return task

    return SimpleNamespace(
        owner=owner, driver=driver, driver_two=driver_two, uncleared=uncleared,
        provider=provider, make_booking=make_booking, make_task=make_task,
    )


# ── assignment ───────────────────────────────────────────────────────


async def test_assign_driver_creates_task(auth_client, driver_graph, db):
    booking = await driver_graph.make_booking(status="confirmed")

    resp = await auth_client(driver_graph.owner).post(
        f"/api/v1/provider/bookings/{booking.id}/assign-driver",
        json={"driver_id": driver_graph.driver.id},
    )

    assert resp.status_code == 201
    assert resp.json()["status"] == "assigned"


async def test_assign_driver_requires_cleared_kyc(auth_client, driver_graph):
    """BR-DKYC-014 — an uncleared driver cannot be assigned."""
    booking = await driver_graph.make_booking(status="confirmed")

    resp = await auth_client(driver_graph.owner).post(
        f"/api/v1/provider/bookings/{booking.id}/assign-driver",
        json={"driver_id": driver_graph.uncleared.id},
    )

    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "DRIVER_KYC_UNCLEARED"


async def test_assign_driver_rejected_for_non_pickup_booking(auth_client, driver_graph, db):
    booking = await driver_graph.make_booking(status="confirmed")
    booking.delivery_mode = "self_dropoff"
    await db.flush()

    resp = await auth_client(driver_graph.owner).post(
        f"/api/v1/provider/bookings/{booking.id}/assign-driver",
        json={"driver_id": driver_graph.driver.id},
    )

    assert resp.status_code == 422


# ── transitions ──────────────────────────────────────────────────────


async def test_valid_transition_advances_status(auth_client, driver_graph):
    booking = await driver_graph.make_booking(status="confirmed")
    task = await driver_graph.make_task(booking, status="assigned")

    resp = await auth_client(driver_graph.driver).put(
        f"/api/v1/driver/tasks/{task.id}/status",
        json={"status": "en_route_to_customer"},
    )

    assert resp.status_code == 200
    assert resp.json()["status"] == "en_route_to_customer"


async def test_illegal_transition_is_rejected(auth_client, driver_graph):
    """assigned → vehicle_picked_up skips a step — not allowed (§5.2)."""
    booking = await driver_graph.make_booking(status="confirmed")
    task = await driver_graph.make_task(booking, status="assigned")

    resp = await auth_client(driver_graph.driver).put(
        f"/api/v1/driver/tasks/{task.id}/status",
        json={"status": "vehicle_picked_up"},
    )

    assert resp.status_code == 409


async def test_return_trip_blocked_until_booking_ready(auth_client, driver_graph):
    """delivered_to_garage → en_route_return requires booking.status = ready."""
    booking = await driver_graph.make_booking(status="in_progress")
    task = await driver_graph.make_task(booking, status="delivered_to_garage")

    resp = await auth_client(driver_graph.driver).put(
        f"/api/v1/driver/tasks/{task.id}/status",
        json={"status": "en_route_return"},
    )

    assert resp.status_code == 409


async def test_return_trip_allowed_once_booking_ready(auth_client, driver_graph):
    booking = await driver_graph.make_booking(status="ready")
    task = await driver_graph.make_task(booking, status="delivered_to_garage")

    resp = await auth_client(driver_graph.driver).put(
        f"/api/v1/driver/tasks/{task.id}/status",
        json={"status": "en_route_return"},
    )

    assert resp.status_code == 200


async def test_returned_to_customer_sets_completed_at(auth_client, driver_graph):
    booking = await driver_graph.make_booking(status="ready")
    task = await driver_graph.make_task(booking, status="en_route_return")

    resp = await auth_client(driver_graph.driver).put(
        f"/api/v1/driver/tasks/{task.id}/status",
        json={"status": "returned_to_customer"},
    )

    assert resp.status_code == 200
    assert resp.json()["completed_at"] is not None


# ── reassignment ─────────────────────────────────────────────────────


async def test_reassign_before_pickup_succeeds(auth_client, driver_graph, db):
    booking = await driver_graph.make_booking(status="confirmed")
    task = await driver_graph.make_task(booking, status="assigned")

    resp = await auth_client(driver_graph.owner).put(
        f"/api/v1/provider/bookings/{booking.id}/reassign-driver",
        json={"driver_id": driver_graph.driver_two.id},
    )

    assert resp.status_code == 200
    assert resp.json()["driver_id"] == driver_graph.driver_two.id


async def test_reassign_blocked_after_pickup_started(auth_client, driver_graph):
    booking = await driver_graph.make_booking(status="in_progress")
    task = await driver_graph.make_task(booking, status="vehicle_picked_up")

    resp = await auth_client(driver_graph.owner).put(
        f"/api/v1/provider/bookings/{booking.id}/reassign-driver",
        json={"driver_id": driver_graph.driver_two.id},
    )

    assert resp.status_code == 409
