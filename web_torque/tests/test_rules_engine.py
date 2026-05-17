"""Tests for the MOD-025 rules engine — status computation (SPECS §19.3)."""
from datetime import date

from app.maintenance.rules_engine import (
    StatusThresholds,
    compute_statuses,
    evaluate_vehicle,
    select_variant,
)
from app.maintenance.schedule_resolver import (
    ScheduleResolution,
    TaskResolution,
)
from app.models.knowledge import KnowledgeSource
from app.models.maintenance import MaintenanceSchedule
from app.models.user import User
from app.models.vehicle import Vehicle
from app.models.vehicle_usage import OdometerReading, VehicleUsage

_THRESHOLDS = StatusThresholds(due_soon_km=1000, due_soon_months=1)


def _schedule(task_code="engine_oil", *, year=2021, km=10000, months=12,
              severe_km=5000, severe_months=6):
    return MaintenanceSchedule(
        vehicle_type="car", make="M", model="X", year=year,
        task_code=task_code, task_label=task_code.replace("_", " ").title(),
        normal_interval_km=km, normal_interval_months=months,
        severe_interval_km=severe_km, severe_interval_months=severe_months,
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


class _Usage:
    def __init__(self, terrain="highway", trip_pattern=None):
        self.terrain_profile = terrain
        self.trip_pattern = trip_pattern


# ── variant selection (BR-USAGE-004 / BR-MAINT-004) ──────────────────

def test_city_terrain_selects_severe():
    assert select_variant(_Usage(terrain="city")) == "severe"


def test_rough_terrain_selects_severe():
    assert select_variant(_Usage(terrain="rough")) == "severe"


def test_highway_terrain_selects_normal():
    assert select_variant(_Usage(terrain="highway")) == "normal"


def test_missing_usage_defaults_to_normal():
    assert select_variant(None) == "normal"


# ── km-dimension status banding ──────────────────────────────────────

def test_new_vehicle_inside_first_interval_is_not_due():
    res = _resolution(_schedule(km=10000, months=120))
    tasks = compute_statuses(res, usage=_Usage(), current_km=2000,
                             age_months=2, thresholds=_THRESHOLDS)
    assert tasks[0].status == "not_due"


def test_approaching_first_boundary_is_due_soon():
    res = _resolution(_schedule(km=10000, months=120))
    tasks = compute_statuses(res, usage=_Usage(), current_km=9500,
                             age_months=2, thresholds=_THRESHOLDS)
    assert tasks[0].status == "due_soon"


def test_at_a_boundary_is_due():
    res = _resolution(_schedule(km=10000, months=120))
    tasks = compute_statuses(res, usage=_Usage(), current_km=10000,
                             age_months=2, thresholds=_THRESHOLDS)
    assert tasks[0].status == "due"


def test_just_past_a_boundary_is_due():
    res = _resolution(_schedule(km=10000, months=120))
    tasks = compute_statuses(res, usage=_Usage(), current_km=10500,
                             age_months=2, thresholds=_THRESHOLDS)
    assert tasks[0].status == "due"


def test_well_past_a_boundary_is_not_due_again():
    # assumes the service happened — engine does not nag past the window
    res = _resolution(_schedule(km=10000, months=120))
    tasks = compute_statuses(res, usage=_Usage(), current_km=14000,
                             age_months=2, thresholds=_THRESHOLDS)
    assert tasks[0].status == "not_due"


# ── month dimension + whichever-comes-first ──────────────────────────

def test_month_dimension_drives_status_when_km_is_not_due():
    # km not_due (3000/10000) but 12-month interval reached at 12 months
    res = _resolution(_schedule(km=10000, months=12))
    tasks = compute_statuses(res, usage=_Usage(), current_km=3000,
                             age_months=12, thresholds=_THRESHOLDS)
    assert tasks[0].status == "due"


def test_status_uses_months_when_odometer_unknown():
    res = _resolution(_schedule(km=10000, months=12))
    tasks = compute_statuses(res, usage=_Usage(), current_km=None,
                             age_months=12, thresholds=_THRESHOLDS)
    assert tasks[0].status == "due"


# ── severe schedule chosen for rough/city terrain (AC-MAINT-004) ─────

def test_rough_terrain_evaluated_against_severe_interval():
    # severe km interval 5000; current 5000 → due on severe, not_due on normal
    res = _resolution(_schedule(km=10000, severe_km=5000, months=120,
                                severe_months=120))
    tasks = compute_statuses(res, usage=_Usage(terrain="rough"),
                             current_km=5000, age_months=2,
                             thresholds=_THRESHOLDS)
    assert tasks[0].schedule_variant == "severe"
    assert tasks[0].status == "due"
    assert tasks[0].interval_km == 5000


# ── determinism (AC-MAINT-002) ───────────────────────────────────────

def test_identical_inputs_yield_identical_status():
    res = _resolution(_schedule(), _schedule(task_code="brake_fluid"))
    a = compute_statuses(res, usage=_Usage(), current_km=9500,
                         age_months=11, thresholds=_THRESHOLDS)
    b = compute_statuses(res, usage=_Usage(), current_km=9500,
                         age_months=11, thresholds=_THRESHOLDS)
    assert [(t.task_code, t.status) for t in a] == \
           [(t.task_code, t.status) for t in b]


# ── async orchestration + config-driven thresholds ───────────────────

async def _seed_vehicle(db, *, year=2021, km=None, terrain="highway"):
    src = KnowledgeSource(name="Src", source_type="manufacturer", trust_tier="high")
    db.add(src)
    user = User(name="C", email="c@test.com", phone="+910000000000",
                password_hash="x", role="customer", kyc_status="verified")
    db.add(user)
    await db.flush()
    vehicle = Vehicle(
        customer_id=user.id, registration_number=f"RJ14XX{year}",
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
    db.add(VehicleUsage(vehicle_id=vehicle.id, terrain_profile=terrain,
                        monthly_km_band="500_1500"))
    if km is not None:
        db.add(OdometerReading(vehicle_id=vehicle.id, reading_km=km,
                               source="service_visit"))
    await db.flush()
    return vehicle


async def test_evaluate_vehicle_resolves_and_computes(db):
    vehicle = await _seed_vehicle(db, km=9500)
    result = await evaluate_vehicle(vehicle.id, db, as_of=date(2026, 5, 17))
    assert result.has_data
    assert result.tasks[0].task_code == "engine_oil"
    assert result.tasks[0].status == "due_soon"


async def test_evaluate_vehicle_with_no_schedule_is_graceful(db):
    user = User(name="C", email="d@test.com", phone="+910000000001",
                password_hash="x", role="customer", kyc_status="verified")
    db.add(user)
    await db.flush()
    vehicle = Vehicle(customer_id=user.id, registration_number="RJ14YY1",
                      make="Unknown", model_name="Ghost", year=2024,
                      vehicle_type="car", rc_owner_name="C",
                      verification_status="verified")
    db.add(vehicle)
    await db.flush()
    result = await evaluate_vehicle(vehicle.id, db, as_of=date(2026, 5, 17))
    assert result.has_data is False
    assert result.tasks == []


async def test_thresholds_are_read_from_platform_config(db):
    from app.models.admin import PlatformConfig
    # widen the due-soon window so 8000 km now bands as due_soon
    db.add(PlatformConfig(key="maintenance_due_soon_km", value="3000"))
    await db.flush()
    vehicle = await _seed_vehicle(db, km=8000)
    result = await evaluate_vehicle(vehicle.id, db, as_of=date(2026, 5, 17))
    assert result.tasks[0].status == "due_soon"
