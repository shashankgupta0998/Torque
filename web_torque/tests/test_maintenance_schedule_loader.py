"""Tests for the MOD-025 maintenance-schedule store + loader (SPECS §19.3).

The schedule rows used here are synthetic test fixtures — NOT production seed
data. The shipped seed file is empty by design (HITL).
"""
import json
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select

from app.models.maintenance import MaintenanceSchedule
from app.seeds.maintenance_schedule_loader import load_schedules


def _row(year, task_code="engine_oil", **kw):
    return {
        "vehicle_type": "car",
        "make": "TestMake",
        "model": "TestModel",
        "year": year,
        "task_code": task_code,
        "task_label": "Engine Oil & Filter Change",
        "normal_interval_km": 10000,
        "normal_interval_months": 12,
        "severe_interval_km": 5000,
        "severe_interval_months": 6,
        "typical_cost_min": "3000.00",
        "typical_cost_max": "5000.00",
        "source_name": "TestMake Owner's Manual",
        **kw,
    }


async def test_type_a_and_type_b_rows_both_persist(db):
    # Type A = year set; Type B = year null
    count = await load_schedules([_row(2021), _row(None)], db)
    await db.flush()
    assert count == 2

    rows = (await db.execute(select(MaintenanceSchedule))).scalars().all()
    years = sorted((r.year for r in rows), key=lambda y: (y is not None, y))
    assert years == [None, 2021]


async def test_loader_links_each_row_to_its_source(db):
    await load_schedules([_row(2021)], db)
    await db.flush()
    schedule = (await db.execute(select(MaintenanceSchedule))).scalar_one()
    assert schedule.source_id is not None


async def test_normal_and_severe_intervals_and_costs_are_stored(db):
    await load_schedules([_row(2021)], db)
    await db.flush()
    s = (await db.execute(select(MaintenanceSchedule))).scalar_one()
    assert s.normal_interval_km == 10000
    assert s.severe_interval_months == 6
    assert s.typical_cost_min == Decimal("3000.00")
    assert s.typical_cost_max == Decimal("5000.00")


async def test_loader_is_idempotent(db):
    rows = [_row(2021), _row(None)]
    await load_schedules(rows, db)
    await db.flush()
    # second load of the same rows must update, not duplicate
    await load_schedules(rows, db)
    await db.flush()
    all_rows = (await db.execute(select(MaintenanceSchedule))).scalars().all()
    assert len(all_rows) == 2


async def test_loader_updates_an_existing_row(db):
    await load_schedules([_row(2021)], db)
    await db.flush()
    await load_schedules([_row(2021, normal_interval_km=8000)], db)
    await db.flush()
    s = (await db.execute(select(MaintenanceSchedule))).scalar_one()
    assert s.normal_interval_km == 8000


def test_shipped_seed_file_is_valid_and_empty():
    # the seed file ships empty — a human populates it (HITL)
    seed = Path(__file__).resolve().parents[1] / "app/seeds/maintenance_schedules.seed.json"
    payload = json.loads(seed.read_text())
    assert isinstance(payload.get("schedules"), list)
    assert payload["schedules"] == []
