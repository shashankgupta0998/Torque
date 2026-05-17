"""Maintenance-schedule seed loader — MOD-025 (SPECS §19.3).

HITL: maintenance schedules are safety-relevant. The rows in
`maintenance_schedules.seed.json` MUST be sourced and validated by a human —
never generated. This module only *loads* whatever a human has placed there.

Run:  cd web_torque && python3 -m app.seeds.maintenance_schedule_loader
"""
from __future__ import annotations

import asyncio
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.knowledge import KnowledgeSource
from app.models.maintenance import MaintenanceSchedule

_SEED_FILE = Path(__file__).parent / "maintenance_schedules.seed.json"


def _money(value: Any) -> Decimal | None:
    return None if value is None else Decimal(str(value))


async def _resolve_source(db: AsyncSession, name: str) -> KnowledgeSource:
    """Find — or create — the manufacturer knowledge source by name."""
    result = await db.execute(
        select(KnowledgeSource).where(KnowledgeSource.name == name)
    )
    source = result.scalar_one_or_none()
    if source is None:
        source = KnowledgeSource(
            name=name, source_type="manufacturer", trust_tier="high"
        )
        db.add(source)
        await db.flush()
    return source


async def load_schedules(rows: list[dict[str, Any]], db: AsyncSession) -> int:
    """Upsert maintenance-schedule rows. Idempotent — a row matching an existing
    (vehicle_type, make, model, year, task_code) is updated, not duplicated.
    Returns the number of rows processed. The caller commits.
    """
    for row in rows:
        source = await _resolve_source(db, row["source_name"])
        year = row.get("year")
        query = select(MaintenanceSchedule).where(
            MaintenanceSchedule.vehicle_type == row["vehicle_type"],
            MaintenanceSchedule.make == row["make"],
            MaintenanceSchedule.model == row["model"],
            MaintenanceSchedule.task_code == row["task_code"],
        )
        query = query.where(
            MaintenanceSchedule.year.is_(None)
            if year is None
            else MaintenanceSchedule.year == year
        )
        schedule = (await db.execute(query)).scalar_one_or_none()

        values = dict(
            task_label=row["task_label"],
            normal_interval_km=row.get("normal_interval_km"),
            normal_interval_months=row.get("normal_interval_months"),
            severe_interval_km=row.get("severe_interval_km"),
            severe_interval_months=row.get("severe_interval_months"),
            typical_cost_min=_money(row.get("typical_cost_min")),
            typical_cost_max=_money(row.get("typical_cost_max")),
            source_id=source.id,
        )
        if schedule is None:
            db.add(
                MaintenanceSchedule(
                    vehicle_type=row["vehicle_type"],
                    make=row["make"],
                    model=row["model"],
                    year=year,
                    task_code=row["task_code"],
                    **values,
                )
            )
        else:
            for key, value in values.items():
                setattr(schedule, key, value)
    await db.flush()
    return len(rows)


async def main() -> None:
    from app.core.database import async_session_factory

    payload = json.loads(_SEED_FILE.read_text())
    rows = payload.get("schedules", [])
    async with async_session_factory() as db:
        count = await load_schedules(rows, db)
        await db.commit()

    if count == 0:
        print(
            f"No schedules loaded — '{_SEED_FILE.name}' has an empty `schedules` "
            "list. A human must populate it with sourced, validated manufacturer "
            "schedules (see the file's `_doc`) before the rules engine has "
            "baseline data."
        )
    else:
        print(f"Loaded {count} maintenance schedule row(s).")


if __name__ == "__main__":
    asyncio.run(main())
