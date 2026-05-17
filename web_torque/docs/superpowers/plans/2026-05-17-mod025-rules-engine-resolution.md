# MOD-025 Rules Engine — Schedule Resolution Implementation Plan

> **For agentic workers:** Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the deterministic schedule resolver — given a vehicle, resolve its applicable manufacturer maintenance schedule via the Type A → Type B → graceful-fallback hierarchy.

**Architecture:** A thin repository (`maintenance_repo`) fetches candidate `maintenance_schedules` rows for a vehicle's `(vehicle_type, make, model)`. A pure resolver (`app/maintenance/schedule_resolver.py`) applies the per-task Type A/B selection deterministically over those in-memory rows, with no DB access — so the resolution logic is testable without a database and provably deterministic. An async wrapper composes repo + resolver. No LLM calls anywhere (ARCH-020, BR-MAINT-001).

**Tech Stack:** Python 3.12, SQLAlchemy 2.x async, pytest-asyncio.

**Scope (issue #16):** Schedule resolution only — Type A (make+model+year) → Type B (year NULL) → graceful "insufficient data". The `maintenance_rules` expert-override tier (the first tier of BR-MAINT-002) is issue #18; status computation (`due`/`due_soon`/etc.) is issue #17. This issue does NOT build either.

---

### Task 1: Maintenance schedule repository

**Files:**
- Create: `app/repositories/maintenance_repo.py`
- Test: covered via Task 2 integration test

- [ ] **Step 1: Implement the repository**

`list_schedules_for_vehicle(db, vehicle_type, make, model)` returns every `MaintenanceSchedule` row matching that `(vehicle_type, make, model)` triple — both Type A (year set) and Type B (year NULL) rows — ordered deterministically by `(task_code, year NULLS LAST, id)`.

```python
"""Maintenance knowledge-base repository — MOD-025 (ARCH-004).

Read-only queries over maintenance_schedules. The Type A/B resolution logic
lives in app.maintenance.schedule_resolver — this module only fetches rows.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.maintenance import MaintenanceSchedule


async def list_schedules_for_vehicle(
    db: AsyncSession, *, vehicle_type: str, make: str, model: str
) -> list[MaintenanceSchedule]:
    """Every schedule row for a vehicle's make/model — Type A and Type B alike.

    Ordered deterministically so resolution over the result is reproducible.
    """
    result = await db.execute(
        select(MaintenanceSchedule)
        .where(
            MaintenanceSchedule.vehicle_type == vehicle_type,
            MaintenanceSchedule.make == make,
            MaintenanceSchedule.model == model,
        )
        .order_by(
            MaintenanceSchedule.task_code.asc(),
            MaintenanceSchedule.year.asc().nullslast(),
            MaintenanceSchedule.id.asc(),
        )
    )
    return list(result.scalars().all())
```

- [ ] **Step 2: Commit**

```bash
git add app/repositories/maintenance_repo.py
git commit -m "feat: add maintenance schedule repository (MOD-025)"
```

---

### Task 2: Schedule resolver

**Files:**
- Create: `app/maintenance/__init__.py` (empty)
- Create: `app/maintenance/schedule_resolver.py`
- Test: `tests/test_schedule_resolver.py`

- [ ] **Step 1: Write the failing tests**

`tests/test_schedule_resolver.py` — covers Type A preference, Type B fallback, graceful no-data, determinism, mixed per-task resolution, and the pure `resolve_from_rows` boundary.

```python
"""Tests for the MOD-025 schedule resolver (SPECS §19.3, BR-MAINT-002)."""
from app.maintenance.schedule_resolver import (
    VehicleSpec,
    resolve_from_rows,
    resolve_schedule,
)
from app.models.knowledge import KnowledgeSource
from app.models.maintenance import MaintenanceSchedule


def _spec(year=2021):
    return VehicleSpec(vehicle_type="car", make="TestMake", model="TestModel", year=year)


async def _source(db):
    src = KnowledgeSource(name="Src", source_type="manufacturer", trust_tier="high")
    db.add(src)
    await db.flush()
    return src


async def _schedule(db, source_id, *, year, task_code="engine_oil"):
    row = MaintenanceSchedule(
        vehicle_type="car", make="TestMake", model="TestModel", year=year,
        task_code=task_code, task_label=task_code.replace("_", " ").title(),
        normal_interval_km=10000, normal_interval_months=12,
        severe_interval_km=5000, severe_interval_months=6,
        source_id=source_id,
    )
    db.add(row)
    await db.flush()
    return row


async def test_type_a_is_preferred_over_type_b(db):
    src = await _source(db)
    await _schedule(db, src.id, year=2021)        # Type A
    await _schedule(db, src.id, year=None)         # Type B
    res = await resolve_schedule(_spec(2021), db)
    assert res.has_data
    assert len(res.resolutions) == 1
    assert res.resolutions[0].match_type == "type_a"
    assert res.resolutions[0].schedule.year == 2021


async def test_type_b_used_when_no_year_match(db):
    src = await _source(db)
    await _schedule(db, src.id, year=2018)         # Type A, wrong year
    await _schedule(db, src.id, year=None)         # Type B
    res = await resolve_schedule(_spec(2021), db)
    assert res.has_data
    assert res.resolutions[0].match_type == "type_b"
    assert res.resolutions[0].schedule.year is None


async def test_no_schedule_yields_graceful_insufficient_outcome(db):
    res = await resolve_schedule(_spec(2021), db)
    assert res.has_data is False
    assert res.is_insufficient is True
    assert res.resolutions == []


async def test_resolution_is_deterministic(db):
    src = await _source(db)
    await _schedule(db, src.id, year=2021)
    await _schedule(db, src.id, year=None)
    first = await resolve_schedule(_spec(2021), db)
    second = await resolve_schedule(_spec(2021), db)
    assert [(r.task_code, r.match_type, r.schedule.id) for r in first.resolutions] == \
           [(r.task_code, r.match_type, r.schedule.id) for r in second.resolutions]


async def test_each_task_resolves_independently(db):
    src = await _source(db)
    await _schedule(db, src.id, year=2021, task_code="engine_oil")    # A
    await _schedule(db, src.id, year=None, task_code="brake_fluid")   # B only
    res = await resolve_schedule(_spec(2021), db)
    by_task = {r.task_code: r.match_type for r in res.resolutions}
    assert by_task == {"brake_fluid": "type_b", "engine_oil": "type_a"}


def test_resolve_from_rows_is_pure_and_dbless():
    # the pure boundary: a vehicle with year=None can only match Type B
    a = MaintenanceSchedule(
        vehicle_type="car", make="M", model="X", year=2020,
        task_code="oil", task_label="Oil", source_id=1,
    )
    b = MaintenanceSchedule(
        vehicle_type="car", make="M", model="X", year=None,
        task_code="oil", task_label="Oil", source_id=1,
    )
    res = resolve_from_rows(VehicleSpec("car", "M", "X", None), [a, b])
    assert res.has_data
    assert res.resolutions[0].match_type == "type_b"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/test_schedule_resolver.py -v`
Expected: FAIL — `ModuleNotFoundError: app.maintenance.schedule_resolver`

- [ ] **Step 3: Implement the resolver**

`app/maintenance/__init__.py` — empty file.

`app/maintenance/schedule_resolver.py`:

```python
"""Deterministic maintenance schedule resolver — MOD-025 (SPECS §19.3).

Given a vehicle, resolve its applicable manufacturer schedule per task via the
Type A (make+model+year) → Type B (make+model, year NULL) → graceful
"insufficient data" hierarchy (BR-MAINT-002).

Pure deterministic code — no LLM calls (ARCH-020, BR-MAINT-001). The
maintenance_rules expert-override tier and due/not-due status computation are
later issues; this module resolves the manufacturer baseline only.
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.maintenance import MaintenanceSchedule
from app.repositories import maintenance_repo


@dataclass(frozen=True)
class VehicleSpec:
    """The vehicle attributes a schedule is resolved against."""

    vehicle_type: str
    make: str
    model: str
    year: int | None


@dataclass(frozen=True)
class TaskResolution:
    """The schedule row chosen for one task, plus how it was matched."""

    task_code: str
    schedule: MaintenanceSchedule
    match_type: str  # "type_a" | "type_b"


@dataclass(frozen=True)
class ScheduleResolution:
    """The resolved schedule for a vehicle — one TaskResolution per task.

    `has_data` is False (and `resolutions` empty) when no Type A or Type B row
    exists for the vehicle — the graceful "insufficient data" outcome. The
    caller must never treat that as an error (AC-MAINT-003).
    """

    resolutions: list[TaskResolution]
    has_data: bool

    @property
    def is_insufficient(self) -> bool:
        """True when no manufacturer schedule could be resolved at all."""
        return not self.has_data


def resolve_from_rows(
    spec: VehicleSpec, rows: list[MaintenanceSchedule]
) -> ScheduleResolution:
    """Resolve a vehicle against in-memory schedule rows — pure, DB-free.

    For each task, a Type A row (year matches the vehicle) wins; otherwise a
    Type B row (year NULL) is used; a task with neither is dropped. Tasks are
    emitted in sorted `task_code` order so the result is reproducible.
    """
    by_task: dict[str, list[MaintenanceSchedule]] = {}
    for row in rows:
        by_task.setdefault(row.task_code, []).append(row)

    resolutions: list[TaskResolution] = []
    for task_code in sorted(by_task):
        candidates = sorted(by_task[task_code], key=lambda r: (r.id or 0))
        type_a = (
            next((r for r in candidates if r.year == spec.year), None)
            if spec.year is not None
            else None
        )
        type_b = next((r for r in candidates if r.year is None), None)
        chosen = type_a or type_b
        if chosen is None:
            continue
        resolutions.append(
            TaskResolution(
                task_code=task_code,
                schedule=chosen,
                match_type="type_a" if chosen is type_a else "type_b",
            )
        )

    return ScheduleResolution(resolutions=resolutions, has_data=bool(resolutions))


async def resolve_schedule(
    spec: VehicleSpec, db: AsyncSession
) -> ScheduleResolution:
    """Resolve a vehicle's maintenance schedule from the database.

    Fetches the candidate rows, then applies the deterministic Type A/B
    resolution. Never raises for a vehicle with no schedule — returns a
    `ScheduleResolution` with `has_data = False` (AC-MAINT-003).
    """
    rows = await maintenance_repo.list_schedules_for_vehicle(
        db,
        vehicle_type=spec.vehicle_type,
        make=spec.make,
        model=spec.model,
    )
    return resolve_from_rows(spec, rows)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_schedule_resolver.py -v`
Expected: PASS — 6 passed

- [ ] **Step 5: Run the full suite**

Run: `python3 -m pytest -q`
Expected: PASS — all prior tests still green.

- [ ] **Step 6: Commit**

```bash
git add app/maintenance/__init__.py app/maintenance/schedule_resolver.py tests/test_schedule_resolver.py
git commit -m "feat: add deterministic schedule resolver (MOD-025, #16)"
```

---

## Self-Review

- **Spec coverage:** Type A→B→graceful (BR-MAINT-002 schedule tiers, AC-MAINT-003) ✓; determinism (AC-MAINT-002) ✓; no LLM (BR-MAINT-001, ARCH-020) ✓; no DB query in a handler — query is in `maintenance_repo` (ARCH-004) ✓.
- **Out of scope, deferred intentionally:** `maintenance_rules` override tier → #18; `due`/`due_soon`/`not_due`/`not_needed` status → #17; `GET /vehicles/{id}/maintenance/schedule` endpoint → ships with the status work.
- **Type consistency:** `VehicleSpec`, `TaskResolution`, `ScheduleResolution`, `resolve_from_rows`, `resolve_schedule` used identically in plan and tests.
