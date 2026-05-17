"""Tests for MOD-025 expert maintenance-rule overrides + not_needed (#18)."""
from datetime import date

import pytest_asyncio
from sqlalchemy import select

from app.dependencies.auth import get_current_user
from app.main import app
from app.maintenance.rules_engine import (
    RuleOverride,
    StatusThresholds,
    compute_statuses,
    evaluate_vehicle,
)
from app.maintenance.schedule_resolver import ScheduleResolution, TaskResolution
from app.models.knowledge import ExpertCurationLog, KnowledgeSource
from app.models.maintenance import MaintenanceRule, MaintenanceSchedule
from app.models.user import User
from app.models.vehicle import Vehicle
from app.models.vehicle_usage import OdometerReading, VehicleUsage

_RULES = "/api/v1/expert/maintenance-rules"
_THRESHOLDS = StatusThresholds(due_soon_km=1000, due_soon_months=1)


# ── fixtures / helpers ───────────────────────────────────────────────


async def _make_user(db, role, email):
    kyc_status = "verified" if role in ("customer", "driver") else None
    user = User(
        name=f"{role} user", email=email, phone="9400000099",
        password_hash="x", role=role, status="active", kyc_status=kyc_status,
    )
    db.add(user)
    await db.flush()
    return user


@pytest_asyncio.fixture
async def act_as(client):
    """Override get_current_user to act as a given user."""
    def _as(user):
        app.dependency_overrides[get_current_user] = lambda: user
        return client

    yield _as
    app.dependency_overrides.pop(get_current_user, None)


class _Usage:
    def __init__(self, terrain="highway", trip_pattern=None):
        self.terrain_profile = terrain
        self.trip_pattern = trip_pattern


def _schedule(task_code="engine_oil", *, km=10000, months=120):
    return MaintenanceSchedule(
        vehicle_type="car", make="M", model="X", year=2021,
        task_code=task_code, task_label="Engine Oil",
        normal_interval_km=km, normal_interval_months=months,
        severe_interval_km=5000, severe_interval_months=60,
        source_id=1,
    )


def _resolution(*schedules):
    return ScheduleResolution(
        resolutions=[
            TaskResolution(task_code=s.task_code, schedule=s, match_type="type_a")
            for s in schedules
        ],
        has_data=bool(schedules),
    )


_VALID_CREATE = {
    "vehicle_type": "car", "make": "M", "model": "X", "year": 2021,
    "task_code": "engine_oil", "is_not_needed": True,
    "reason": "Sealed lifetime unit — manufacturer confirms no service needed.",
}


# ── engine: not_needed + interval overrides ──────────────────────────


def test_not_needed_override_produces_not_needed_with_reason():
    res = _resolution(_schedule(km=10000, months=120))
    overrides = {
        "engine_oil": RuleOverride(
            is_not_needed=True, reason="Not needed before 80,000 km.",
            interval_km=None, interval_months=None,
        )
    }
    tasks = compute_statuses(
        res, usage=_Usage(), current_km=10000, age_months=2,
        thresholds=_THRESHOLDS, overrides=overrides,
    )
    assert tasks[0].status == "not_needed"
    assert tasks[0].reason == "Not needed before 80,000 km."


def test_interval_override_changes_computed_status():
    # manufacturer km interval 10000 → 4000 km is not_due;
    # an expert override to 4000 km makes the same vehicle due.
    res = _resolution(_schedule(km=10000, months=120))
    overrides = {
        "engine_oil": RuleOverride(
            is_not_needed=False, reason="Expert: shorter interval for this engine.",
            interval_km=4000, interval_months=None,
        )
    }
    tasks = compute_statuses(
        res, usage=_Usage(), current_km=4000, age_months=2,
        thresholds=_THRESHOLDS, overrides=overrides,
    )
    assert tasks[0].status == "due"
    assert tasks[0].interval_km == 4000
    assert tasks[0].reason == "Expert: shorter interval for this engine."


def test_no_override_leaves_reason_none():
    res = _resolution(_schedule(km=10000, months=120))
    tasks = compute_statuses(
        res, usage=_Usage(), current_km=2000, age_months=2,
        thresholds=_THRESHOLDS,
    )
    assert tasks[0].status == "not_due"
    assert tasks[0].reason is None


# ── engine: end-to-end evaluate_vehicle applies a rule ───────────────


async def _seed_vehicle(db):
    src = KnowledgeSource(name="Src", source_type="manufacturer", trust_tier="high")
    db.add(src)
    user = await _make_user(db, "customer", "rulecust@test.com")
    vehicle = Vehicle(
        customer_id=user.id, registration_number="RJ14RULE1",
        make="M", model_name="X", year=2021, vehicle_type="car",
        rc_owner_name="C", verification_status="verified",
    )
    db.add(vehicle)
    await db.flush()
    db.add(MaintenanceSchedule(
        vehicle_type="car", make="M", model="X", year=2021,
        task_code="engine_oil", task_label="Engine Oil",
        normal_interval_km=10000, normal_interval_months=120,
        severe_interval_km=5000, severe_interval_months=120,
        source_id=src.id,
    ))
    db.add(VehicleUsage(vehicle_id=vehicle.id, terrain_profile="highway",
                        monthly_km_band="500_1500"))
    db.add(OdometerReading(vehicle_id=vehicle.id, reading_km=10000,
                           source="service_visit"))
    await db.flush()
    return vehicle


async def test_evaluate_vehicle_applies_not_needed_rule(db):
    vehicle = await _seed_vehicle(db)
    # without a rule the task is due at 10000 km
    before = await evaluate_vehicle(vehicle.id, db, as_of=date(2026, 5, 17))
    assert before.tasks[0].status == "due"

    db.add(MaintenanceRule(
        vehicle_type="car", make="M", model="X", year=2021,
        task_code="engine_oil", is_not_needed=True,
        reason="Expert: this vehicle's oil is fine well past 10,000 km.",
        version=1, status="active",
    ))
    await db.flush()

    after = await evaluate_vehicle(vehicle.id, db, as_of=date(2026, 5, 17))
    assert after.tasks[0].status == "not_needed"
    assert after.tasks[0].reason.startswith("Expert:")


async def test_retired_rule_does_not_apply(db):
    vehicle = await _seed_vehicle(db)
    db.add(MaintenanceRule(
        vehicle_type="car", make="M", model="X", year=2021,
        task_code="engine_oil", is_not_needed=True, reason="retired rule",
        version=1, status="retired",
    ))
    await db.flush()
    result = await evaluate_vehicle(vehicle.id, db, as_of=date(2026, 5, 17))
    # retired → ignored → manufacturer status stands
    assert result.tasks[0].status == "due"


# ── RBAC: only the expert role writes rules (ARCH-027) ───────────────


async def test_non_expert_cannot_create_rule(act_as, db):
    for i, role in enumerate(("customer", "admin", "provider_owner")):
        user = await _make_user(db, role, f"nonexpert-rule{i}@test.com")
        resp = await act_as(user).post(_RULES, json=_VALID_CREATE)
        assert resp.status_code == 403, f"{role} must be forbidden"


async def test_expert_can_create_rule(act_as, db):
    expert = await _make_user(db, "expert", "ruleexpert1@test.com")
    resp = await act_as(expert).post(_RULES, json=_VALID_CREATE)
    assert resp.status_code == 201
    body = resp.json()
    assert body["version"] == 1
    assert body["status"] == "active"
    assert body["is_not_needed"] is True


# ── every expert action writes an expert_curation_log row ────────────


async def test_create_writes_curation_log(act_as, db):
    expert = await _make_user(db, "expert", "rulelog1@test.com")
    resp = await act_as(expert).post(_RULES, json=_VALID_CREATE)
    rule_id = resp.json()["id"]
    logs = (await db.execute(
        select(ExpertCurationLog).where(
            ExpertCurationLog.action == "rule_create"
        )
    )).scalars().all()
    assert len(logs) == 1
    assert logs[0].entity_type == "maintenance_rule"
    assert logs[0].entity_id == rule_id
    assert logs[0].expert_id == expert.id


# ── versioning: edit supersedes, retire deactivates ──────────────────


async def test_edit_creates_a_new_version(act_as, db):
    expert = await _make_user(db, "expert", "ruleedit1@test.com")
    created = (await act_as(expert).post(_RULES, json=_VALID_CREATE)).json()

    resp = await act_as(expert).put(
        f"{_RULES}/{created['id']}",
        json={"is_not_needed": True,
              "reason": "Revised: not needed before 100,000 km."},
    )
    assert resp.status_code == 200
    assert resp.json()["version"] == 2
    assert resp.json()["status"] == "active"

    rows = (await db.execute(
        select(MaintenanceRule).order_by(MaintenanceRule.version)
    )).scalars().all()
    assert [r.version for r in rows] == [1, 2]
    assert [r.status for r in rows] == ["superseded", "active"]


async def test_edit_writes_curation_log(act_as, db):
    expert = await _make_user(db, "expert", "ruleeditlog@test.com")
    created = (await act_as(expert).post(_RULES, json=_VALID_CREATE)).json()
    await act_as(expert).put(
        f"{_RULES}/{created['id']}",
        json={"is_not_needed": True, "reason": "Revised reasoning here."},
    )
    actions = (await db.execute(
        select(ExpertCurationLog.action)
    )).scalars().all()
    assert "rule_edit" in actions


async def test_retire_deactivates_the_rule(act_as, db):
    expert = await _make_user(db, "expert", "ruleretire1@test.com")
    created = (await act_as(expert).post(_RULES, json=_VALID_CREATE)).json()

    resp = await act_as(expert).post(
        f"{_RULES}/{created['id']}/retire", json={"note": "no longer accurate"},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "retired"

    actions = (await db.execute(
        select(ExpertCurationLog.action)
    )).scalars().all()
    assert "rule_retire" in actions


# ── guard rails ──────────────────────────────────────────────────────


async def test_duplicate_active_rule_is_rejected(act_as, db):
    expert = await _make_user(db, "expert", "ruledup1@test.com")
    await act_as(expert).post(_RULES, json=_VALID_CREATE)
    resp = await act_as(expert).post(_RULES, json=_VALID_CREATE)
    assert resp.status_code == 409


async def test_not_needed_rule_cannot_set_intervals(act_as, db):
    expert = await _make_user(db, "expert", "rulebad1@test.com")
    bad = {**_VALID_CREATE, "is_not_needed": True, "override_interval_km": 8000}
    resp = await act_as(expert).post(_RULES, json=bad)
    assert resp.status_code == 422


async def test_interval_rule_must_set_an_interval(act_as, db):
    expert = await _make_user(db, "expert", "rulebad2@test.com")
    bad = {**_VALID_CREATE, "is_not_needed": False}
    bad.pop("override_interval_km", None)
    resp = await act_as(expert).post(_RULES, json=bad)
    assert resp.status_code == 422


async def test_editing_a_retired_rule_is_rejected(act_as, db):
    expert = await _make_user(db, "expert", "rulestale1@test.com")
    created = (await act_as(expert).post(_RULES, json=_VALID_CREATE)).json()
    await act_as(expert).post(f"{_RULES}/{created['id']}/retire", json={})
    resp = await act_as(expert).put(
        f"{_RULES}/{created['id']}",
        json={"is_not_needed": True, "reason": "too late"},
    )
    assert resp.status_code == 409


async def test_list_returns_every_version(act_as, db):
    expert = await _make_user(db, "expert", "rulelist1@test.com")
    created = (await act_as(expert).post(_RULES, json=_VALID_CREATE)).json()
    await act_as(expert).put(
        f"{_RULES}/{created['id']}",
        json={"is_not_needed": True, "reason": "v2 reasoning"},
    )
    resp = await act_as(expert).get(_RULES)
    assert resp.status_code == 200
    assert len(resp.json()) == 2
