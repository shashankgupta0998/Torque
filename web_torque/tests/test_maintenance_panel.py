"""Tests for MOD-026 customer maintenance panel + email summary (#21)."""
from types import SimpleNamespace

import pytest_asyncio

from app.dependencies.auth import get_current_user
from app.jobs.maintenance_jobs import collect_summaries, compose_summary
from app.main import app
from app.models.maintenance import MaintenanceInsight
from app.models.user import User
from app.models.vehicle import Vehicle

_PANEL = "/api/v1/customers/me/maintenance"


# ── fixtures / helpers ───────────────────────────────────────────────


@pytest_asyncio.fixture
async def act_as(client):
    def _as(user):
        app.dependency_overrides[get_current_user] = lambda: user
        return client

    yield _as
    app.dependency_overrides.pop(get_current_user, None)


async def _seed_customer(db, email):
    user = User(name="Panel Cust", email=email, phone="9400000055",
                password_hash="x", role="customer", status="active",
                kyc_status="verified")
    db.add(user)
    await db.flush()
    return user


async def _seed_vehicle(db, customer_id, reg):
    vehicle = Vehicle(
        customer_id=customer_id, registration_number=reg,
        make="Maruti", model_name="Swift", year=2021, vehicle_type="car",
        rc_owner_name="C", verification_status="verified",
    )
    db.add(vehicle)
    await db.flush()
    return vehicle


def _insight(vehicle_id, task_code, status, *, label="Engine Oil"):
    return MaintenanceInsight(
        vehicle_id=vehicle_id, task_code=task_code, task_label=label,
        status=status, schedule_variant="normal",
        recommendation=f"{status} recommendation", reason=f"{status} reason",
        interval_km=10000, interval_months=12,
    )


# ── endpoint: panel shows precomputed insights ───────────────────────


async def test_panel_returns_insights_per_vehicle(act_as, db):
    customer = await _seed_customer(db, "panel1@test.com")
    vehicle = await _seed_vehicle(db, customer.id, "RJ14PAN1")
    db.add(_insight(vehicle.id, "engine_oil", "due"))
    db.add(_insight(vehicle.id, "brake_fluid", "not_due", label="Brake Fluid"))
    await db.flush()

    resp = await act_as(customer).get(_PANEL)
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 1
    assert body[0]["vehicle_id"] == vehicle.id
    assert len(body[0]["insights"]) == 2


async def test_panel_includes_not_needed_insights(act_as, db):
    customer = await _seed_customer(db, "panel2@test.com")
    vehicle = await _seed_vehicle(db, customer.id, "RJ14PAN2")
    db.add(_insight(vehicle.id, "fuel_clean", "not_needed", label="Fuel Cleaning"))
    await db.flush()

    resp = await act_as(customer).get(_PANEL)
    statuses = [i["status"] for i in resp.json()[0]["insights"]]
    assert "not_needed" in statuses


async def test_panel_shows_only_the_callers_vehicles(act_as, db):
    mine = await _seed_customer(db, "panel3@test.com")
    other = await _seed_customer(db, "panel4@test.com")
    my_vehicle = await _seed_vehicle(db, mine.id, "RJ14PAN3")
    other_vehicle = await _seed_vehicle(db, other.id, "RJ14PAN4")
    db.add(_insight(my_vehicle.id, "engine_oil", "due"))
    db.add(_insight(other_vehicle.id, "engine_oil", "due"))
    await db.flush()

    resp = await act_as(mine).get(_PANEL)
    vehicle_ids = [p["vehicle_id"] for p in resp.json()]
    assert vehicle_ids == [my_vehicle.id]


async def test_panel_is_empty_for_a_vehicle_without_insights(act_as, db):
    customer = await _seed_customer(db, "panel5@test.com")
    vehicle = await _seed_vehicle(db, customer.id, "RJ14PAN5")
    await db.flush()

    resp = await act_as(customer).get(_PANEL)
    assert resp.status_code == 200
    assert resp.json()[0]["insights"] == []


# ── compose_summary (pure) ───────────────────────────────────────────


def _ins(status, label="Engine Oil"):
    return SimpleNamespace(
        status=status, task_label=label, recommendation=f"do {label}"
    )


def test_summary_includes_due_and_not_needed_items():
    panels = [("Maruti Swift 2021", [_ins("due"), _ins("not_needed", "Fuel Clean")])]
    result = compose_summary("Asha", panels)
    assert result is not None
    subject, body = result
    assert "due" in body and "not_needed" in body
    assert "Asha" in body


def test_summary_is_none_when_nothing_key():
    panels = [("Maruti Swift 2021", [_ins("not_due"), _ins("not_due", "Tyres")])]
    assert compose_summary("Asha", panels) is None


def test_summary_skips_vehicles_with_no_key_items():
    panels = [
        ("Vehicle A", [_ins("not_due")]),
        ("Vehicle B", [_ins("due")]),
    ]
    subject, body = compose_summary("Asha", panels)
    assert "Vehicle B" in body
    assert "Vehicle A" not in body


# ── email digest collection ──────────────────────────────────────────


async def test_collect_summaries_builds_a_digest_for_key_insights(db):
    customer = await _seed_customer(db, "panel6@test.com")
    vehicle = await _seed_vehicle(db, customer.id, "RJ14PAN6")
    db.add(_insight(vehicle.id, "engine_oil", "due"))
    await db.flush()

    digests = await collect_summaries(db)
    assert len(digests) == 1
    email, subject, body = digests[0]
    assert email == "panel6@test.com"
    assert "due" in body


async def test_collect_summaries_skips_customers_with_no_key_insights(db):
    customer = await _seed_customer(db, "panel7@test.com")
    vehicle = await _seed_vehicle(db, customer.id, "RJ14PAN7")
    db.add(_insight(vehicle.id, "engine_oil", "not_due"))
    await db.flush()

    assert await collect_summaries(db) == []
