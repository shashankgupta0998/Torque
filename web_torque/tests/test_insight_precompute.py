"""Tests for MOD-026 maintenance-insight precompute (ARCH-021, #20)."""
from datetime import date
from unittest.mock import MagicMock

import pytest_asyncio

from app.dependencies.auth import get_current_user
from app.main import app
from app.maintenance.insight_renderer import InsightText, template_render
from app.maintenance.insight_service import recompute_vehicle
from app.maintenance.rules_engine import TaskStatus
from app.models.knowledge import KnowledgeSource
from app.models.maintenance import MaintenanceInsight, MaintenanceRule, MaintenanceSchedule
from app.models.user import User
from app.models.vehicle import Vehicle
from app.models.vehicle_usage import OdometerReading, VehicleUsage
from app.repositories import insight_repo

_AS_OF = date(2026, 5, 17)
_ODO = "/api/v1/provider/bookings/{id}/odometer"


# ── template renderer (pure) ─────────────────────────────────────────


def _task(status, *, task_code="engine_oil", reason=None):
    return TaskStatus(
        task_code=task_code, task_label="Engine Oil", status=status,
        schedule_variant="normal", match_type="type_a",
        interval_km=10000, interval_months=120, reason=reason,
    )


def test_template_render_due_recommends_action():
    text = template_render(_task("due"), "Maruti Swift 2021")
    assert "now" in text.recommendation.lower()
    assert text.reason


def test_template_render_not_due_recommends_no_action():
    text = template_render(_task("not_due"), "Maruti Swift 2021")
    assert "no action" in text.recommendation.lower()


def test_template_render_not_needed_uses_the_expert_reason():
    text = template_render(
        _task("not_needed", reason="Sealed unit — not needed before 80,000 km."),
        "Maruti Swift 2021",
    )
    assert text.reason == "Sealed unit — not needed before 80,000 km."


# ── DB seeding helper ────────────────────────────────────────────────


async def _seed_vehicle(db, *, email, reg, odo_km=10000, year=2021):
    src = KnowledgeSource(name="Src", source_type="manufacturer", trust_tier="high")
    db.add(src)
    user = User(name="C", email=email, phone="9400000088",
                password_hash="x", role="customer", kyc_status="verified")
    db.add(user)
    await db.flush()
    vehicle = Vehicle(
        customer_id=user.id, registration_number=reg,
        make="M", model_name="X", year=year, vehicle_type="car",
        rc_owner_name="C", verification_status="verified",
    )
    db.add(vehicle)
    await db.flush()
    db.add(MaintenanceSchedule(
        vehicle_type="car", make="M", model="X", year=year,
        task_code="engine_oil", task_label="Engine Oil",
        normal_interval_km=10000, normal_interval_months=120,
        severe_interval_km=5000, severe_interval_months=120,
        source_id=src.id,
    ))
    db.add(VehicleUsage(vehicle_id=vehicle.id, terrain_profile="highway",
                        monthly_km_band="500_1500"))
    db.add(OdometerReading(vehicle_id=vehicle.id, reading_km=odo_km,
                           source="service_visit"))
    await db.flush()
    return vehicle


# ── recompute_vehicle ────────────────────────────────────────────────


async def test_recompute_writes_per_vehicle_insight_rows(db):
    vehicle = await _seed_vehicle(db, email="rc1@test.com", reg="RJ14INS1")
    count = await recompute_vehicle(vehicle.id, db, as_of=_AS_OF)
    assert count == 1
    rows = await insight_repo.list_for_vehicle(db, vehicle.id)
    assert len(rows) == 1
    assert rows[0].task_code == "engine_oil"
    assert rows[0].recommendation
    assert rows[0].reason


async def test_decision_comes_from_the_rules_engine(db):
    # odometer at exactly the 10,000 km interval → engine decides `due`
    vehicle = await _seed_vehicle(db, email="rc2@test.com", reg="RJ14INS2",
                                  odo_km=10000)
    await recompute_vehicle(vehicle.id, db, as_of=_AS_OF)
    rows = await insight_repo.list_for_vehicle(db, vehicle.id)
    assert rows[0].status == "due"


async def test_recompute_is_idempotent(db):
    vehicle = await _seed_vehicle(db, email="rc3@test.com", reg="RJ14INS3")
    await recompute_vehicle(vehicle.id, db, as_of=_AS_OF)
    await recompute_vehicle(vehicle.id, db, as_of=_AS_OF)
    rows = await insight_repo.list_for_vehicle(db, vehicle.id)
    assert len(rows) == 1  # replaced, not duplicated


async def test_not_needed_rule_reason_flows_into_the_insight(db):
    vehicle = await _seed_vehicle(db, email="rc4@test.com", reg="RJ14INS4")
    db.add(MaintenanceRule(
        vehicle_type="car", make="M", model="X", year=2021,
        task_code="engine_oil", is_not_needed=True,
        reason="Expert: this engine's oil is fine well past 10,000 km.",
        version=1, status="active",
    ))
    await db.flush()
    await recompute_vehicle(vehicle.id, db, as_of=_AS_OF)
    rows = await insight_repo.list_for_vehicle(db, vehicle.id)
    assert rows[0].status == "not_needed"
    assert rows[0].reason.startswith("Expert:")


async def test_no_schedule_vehicle_yields_no_rows_and_clears_stale(db):
    vehicle = await _seed_vehicle(db, email="rc5@test.com", reg="RJ14INS5")
    await recompute_vehicle(vehicle.id, db, as_of=_AS_OF)
    assert len(await insight_repo.list_for_vehicle(db, vehicle.id)) == 1

    # drop the schedule, recompute — stale insight must be cleared
    from sqlalchemy import delete
    await db.execute(delete(MaintenanceSchedule))
    await db.flush()
    count = await recompute_vehicle(vehicle.id, db, as_of=_AS_OF)
    assert count == 0
    assert await insight_repo.list_for_vehicle(db, vehicle.id) == []


async def test_renderer_is_an_injected_seam(db):
    vehicle = await _seed_vehicle(db, email="rc6@test.com", reg="RJ14INS6")

    async def _fake_render(tasks, vehicle_label):
        return [InsightText(recommendation="FAKE REC", reason="FAKE REASON")
                for _ in tasks]

    await recompute_vehicle(vehicle.id, db, render=_fake_render, as_of=_AS_OF)
    rows = await insight_repo.list_for_vehicle(db, vehicle.id)
    assert rows[0].recommendation == "FAKE REC"
    assert rows[0].reason == "FAKE REASON"


# ── odometer reading triggers regeneration ───────────────────────────


@pytest_asyncio.fixture
async def as_owner(client, cancellation_graph):
    app.dependency_overrides[get_current_user] = lambda: cancellation_graph.owner
    yield client
    app.dependency_overrides.pop(get_current_user, None)


async def test_new_odometer_reading_triggers_regeneration(
    as_owner, cancellation_graph, monkeypatch
):
    fake = MagicMock()
    monkeypatch.setattr(
        "app.jobs.maintenance_jobs.regenerate_vehicle_insights", fake
    )
    booking = await cancellation_graph.make_booking(status="confirmed")

    resp = await as_owner.post(
        _ODO.format(id=booking.id), json={"reading_km": 55000}
    )
    assert resp.status_code == 201
    fake.delay.assert_called_once_with(cancellation_graph.vehicle.id)
