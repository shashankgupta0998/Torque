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
