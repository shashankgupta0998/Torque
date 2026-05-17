# MOD-025 Rules Engine — Maintenance Status Computation Plan

> **For agentic workers:** Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the second half of the deterministic rules engine — given a resolved schedule (#16) plus vehicle usage + odometer data, compute each task's status (`due` / `due_soon` / `not_due`) and select the normal vs severe schedule.

**Architecture:** `app/maintenance/rules_engine.py` — the file ARCH-020 names as the deterministic engine. A pure `compute_statuses()` function does all arithmetic over plain inputs (intervals, current km, age, thresholds) with no DB and no clock — so it is provably deterministic and testable. An async `evaluate_vehicle()` orchestrator loads the inputs (schedule via #16's resolver, `VehicleUsage`, latest odometer, `PlatformConfig` thresholds) and calls the pure function. No LLM calls (ARCH-020, BR-MAINT-001).

**Status model:** Manufacturer schedules recur every interval. For each dimension (km, months) the engine finds the most recent real interval boundary the vehicle has passed and the next one ahead. Within a configurable threshold *past* a real boundary → `due`; within the threshold *before* the next boundary → `due_soon`; otherwise → `not_due`. A vehicle still inside its first interval is never `due` (no boundary at 0 km / 0 months). The two dimensions combine "whichever comes first" — `due` beats `due_soon` beats `not_due`. (`not_needed`, the expert-rule anti-upsell outcome, is issue #18 — out of scope here.)

**Tech Stack:** Python 3.12, SQLAlchemy 2.x async, Alembic, pytest-asyncio.

---

### Task 1: PlatformConfig threshold keys

**Files:**
- Create: `migrations/versions/013_mod025_maintenance_thresholds.py`

- [ ] **Step 1: Write the migration**

Seeds two threshold keys (BR-MAINT-005 — never hardcoded). Idempotent insert; downgrade removes only these keys.

```python
"""013 — MOD-025 maintenance status thresholds (SPECS §19.3, BR-MAINT-005).

Seeds the PlatformConfig keys the rules engine reads for due/due_soon banding.

Revision ID: 013
"""
from alembic import op

revision = "013"
down_revision = "012"
branch_labels = None
depends_on = None

_KEYS = ("maintenance_due_soon_km", "maintenance_due_soon_months")


def upgrade() -> None:
    op.execute(
        """
        INSERT INTO platform_config (key, value) VALUES
            ('maintenance_due_soon_km', '1000'),
            ('maintenance_due_soon_months', '1')
        ON CONFLICT (key) DO NOTHING
        """
    )


def downgrade() -> None:
    keys = ", ".join(f"'{k}'" for k in _KEYS)
    op.execute(f"DELETE FROM platform_config WHERE key IN ({keys})")
```

- [ ] **Step 2: Commit**

```bash
git add migrations/versions/013_mod025_maintenance_thresholds.py
git commit -m "feat: seed maintenance status thresholds (MOD-025)"
```

---

### Task 2: Rules engine — status computation

**Files:**
- Create: `app/maintenance/rules_engine.py`
- Test: `tests/test_rules_engine.py`

- [ ] **Step 1: Write the failing tests**

`tests/test_rules_engine.py`:

```python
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/test_rules_engine.py -q`
Expected: FAIL — `ModuleNotFoundError: app.maintenance.rules_engine`

- [ ] **Step 3: Implement the rules engine**

`app/maintenance/rules_engine.py`:

```python
"""Deterministic maintenance rules engine — status computation (MOD-025).

Given a resolved manufacturer schedule (app.maintenance.schedule_resolver),
the vehicle's usage profile and its latest odometer reading, compute each
task's maintenance status: `due`, `due_soon`, or `not_due`.

Pure deterministic code — no LLM calls, no wall-clock reads inside the pure
core (ARCH-020, BR-MAINT-001). All banding thresholds come from PlatformConfig
(BR-MAINT-005). The `not_needed` anti-upsell outcome depends on expert
maintenance_rules and is computed by a later issue — not here.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.maintenance.schedule_resolver import (
    ScheduleResolution,
    VehicleSpec,
    resolve_schedule,
)
from app.models.vehicle import Vehicle
from app.models.vehicle_usage import VehicleUsage
from app.repositories import config_repo, odometer_repo

# Terrain profiles that put a vehicle on the manufacturer severe schedule
# (BR-USAGE-004). `short_trips` trip patterns do the same.
_SEVERE_TERRAINS = ("city", "rough")
_SEVERE_TRIP_PATTERNS = ("short_trips",)

_DEFAULT_DUE_SOON_KM = "1000"
_DEFAULT_DUE_SOON_MONTHS = "1"


@dataclass(frozen=True)
class StatusThresholds:
    """Banding windows for status computation — sourced from PlatformConfig."""

    due_soon_km: int
    due_soon_months: int


@dataclass(frozen=True)
class TaskStatus:
    """Computed maintenance status for one task."""

    task_code: str
    task_label: str
    status: str           # "due" | "due_soon" | "not_due"
    schedule_variant: str  # "normal" | "severe"
    match_type: str        # "type_a" | "type_b" — from schedule resolution
    interval_km: int | None
    interval_months: int | None


@dataclass(frozen=True)
class MaintenanceEvaluation:
    """The rules-engine output for a vehicle — one TaskStatus per task.

    `has_data` is False (and `tasks` empty) when no manufacturer schedule
    could be resolved — the graceful "insufficient data" outcome (AC-MAINT-003).
    """

    tasks: list[TaskStatus]
    has_data: bool


async def load_thresholds(db: AsyncSession) -> StatusThresholds:
    """Read the due/due_soon banding thresholds from PlatformConfig."""
    return StatusThresholds(
        due_soon_km=int(
            await config_repo.get_value_or_default(
                db, "maintenance_due_soon_km", _DEFAULT_DUE_SOON_KM
            )
        ),
        due_soon_months=int(
            await config_repo.get_value_or_default(
                db, "maintenance_due_soon_months", _DEFAULT_DUE_SOON_MONTHS
            )
        ),
    )


def select_variant(usage: VehicleUsage | None) -> str:
    """Pick the normal vs severe schedule from the usage profile (BR-USAGE-004).

    City/rough terrain — or a short-trip pattern — places the vehicle on the
    manufacturer severe schedule. A vehicle with no usage profile defaults to
    normal.
    """
    if usage is None:
        return "normal"
    if usage.terrain_profile in _SEVERE_TERRAINS:
        return "severe"
    if getattr(usage, "trip_pattern", None) in _SEVERE_TRIP_PATTERNS:
        return "severe"
    return "normal"


def _dimension_status(
    current: int | None, interval: int | None, threshold: int
) -> str | None:
    """Status from one dimension (km or months); None when not computable.

    Manufacturer intervals recur. The most recent real boundary the vehicle
    has passed is `last_boundary` (a positive multiple of `interval`); the next
    is `last_boundary + interval`. Within `threshold` *past* a real boundary →
    `due`; within `threshold` *before* the next → `due_soon`; else `not_due`.
    A vehicle still inside its first interval has no boundary at 0 and so is
    never `due`.
    """
    if current is None or interval is None or interval <= 0:
        return None
    last_boundary = (current // interval) * interval
    next_boundary = last_boundary + interval
    if last_boundary > 0 and current - last_boundary <= threshold:
        return "due"
    if next_boundary - current <= threshold:
        return "due_soon"
    return "not_due"


def _combine(km_status: str | None, month_status: str | None) -> str:
    """Combine the km and month dimensions — whichever comes first wins."""
    candidates = [s for s in (km_status, month_status) if s is not None]
    if "due" in candidates:
        return "due"
    if "due_soon" in candidates:
        return "due_soon"
    return "not_due"


def compute_statuses(
    resolution: ScheduleResolution,
    *,
    usage: VehicleUsage | None,
    current_km: int | None,
    age_months: int,
    thresholds: StatusThresholds,
) -> list[TaskStatus]:
    """Compute every task's status — pure, deterministic, DB-free.

    For each resolved task the engine selects the normal or severe interval
    set from the usage profile, then bands the km and month dimensions and
    combines them whichever-comes-first.
    """
    variant = select_variant(usage)
    statuses: list[TaskStatus] = []
    for task in resolution.resolutions:
        schedule = task.schedule
        if variant == "severe":
            interval_km = schedule.severe_interval_km
            interval_months = schedule.severe_interval_months
        else:
            interval_km = schedule.normal_interval_km
            interval_months = schedule.normal_interval_months

        km_status = _dimension_status(
            current_km, interval_km, thresholds.due_soon_km
        )
        month_status = _dimension_status(
            age_months, interval_months, thresholds.due_soon_months
        )
        statuses.append(
            TaskStatus(
                task_code=task.task_code,
                task_label=schedule.task_label,
                status=_combine(km_status, month_status),
                schedule_variant=variant,
                match_type=task.match_type,
                interval_km=interval_km,
                interval_months=interval_months,
            )
        )
    return statuses


def _age_months(vehicle_year: int, as_of: date) -> int:
    """Approximate vehicle age in months from its manufacture year.

    Manufacture year is year-granular; January of that year is treated as
    month zero. This is the best signal available without an in-service date.
    """
    return max(0, (as_of.year - vehicle_year) * 12 + (as_of.month - 1))


async def evaluate_vehicle(
    vehicle_id: int, db: AsyncSession, *, as_of: date | None = None
) -> MaintenanceEvaluation:
    """Evaluate every maintenance task for a vehicle.

    Loads the resolved schedule, usage profile, latest odometer and
    PlatformConfig thresholds, then computes statuses deterministically.
    Returns an empty evaluation (`has_data = False`) for a vehicle with no
    resolvable schedule — never raises (AC-MAINT-003).
    """
    if as_of is None:
        as_of = date.today()

    vehicle = await db.get(Vehicle, vehicle_id)
    if vehicle is None:
        return MaintenanceEvaluation(tasks=[], has_data=False)

    spec = VehicleSpec(
        vehicle_type=vehicle.vehicle_type or "",
        make=vehicle.make,
        model=vehicle.model_name,
        year=vehicle.year,
    )
    resolution = await resolve_schedule(spec, db)
    if resolution.is_insufficient:
        return MaintenanceEvaluation(tasks=[], has_data=False)

    usage = await db.get(VehicleUsage, vehicle_id)
    current_km = await odometer_repo.latest_reading_km(db, vehicle_id)
    thresholds = await load_thresholds(db)

    tasks = compute_statuses(
        resolution,
        usage=usage,
        current_km=current_km,
        age_months=_age_months(vehicle.year, as_of),
        thresholds=thresholds,
    )
    return MaintenanceEvaluation(tasks=tasks, has_data=True)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_rules_engine.py -q`
Expected: PASS — all tests green.

- [ ] **Step 5: Run the full suite**

Run: `python3 -m pytest -q`
Expected: PASS — all prior tests still green.

- [ ] **Step 6: Commit**

```bash
git add app/maintenance/rules_engine.py tests/test_rules_engine.py
git commit -m "feat: add maintenance status computation engine (MOD-025, #17)"
```

---

## Self-Review

- **Spec coverage:** status from schedule+usage+odometer ✓; severe/normal from terrain (BR-USAGE-004 / BR-MAINT-004, AC-MAINT-004) ✓; determinism — pure core, injected `as_of`, no clock reads (AC-MAINT-002) ✓; thresholds from PlatformConfig, defaults as safety net (BR-MAINT-005, ARCH-009) ✓; no LLM (BR-MAINT-001, ARCH-020) ✓.
- **Out of scope, deferred:** `not_needed` outcome + `maintenance_rules` override tier → #18; `GET /vehicles/{id}/maintenance/schedule` endpoint and `maintenance_insights` precompute → MOD-026 (#20+).
- **Type consistency:** `StatusThresholds`, `TaskStatus`, `MaintenanceEvaluation`, `compute_statuses`, `select_variant`, `evaluate_vehicle`, `load_thresholds` used identically in plan and tests.
