"""Maintenance-insight repository — MOD-026 (ARCH-004, ARCH-021).

`maintenance_insights` holds precomputed per-vehicle insights. The precompute
job replaces a vehicle's rows wholesale on each run, so the writer here is a
delete-then-insert "replace" — making re-runs idempotent.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.maintenance import MaintenanceInsight


async def replace_vehicle_insights(
    db: AsyncSession, vehicle_id: int, rows: list[dict[str, Any]]
) -> int:
    """Replace all insight rows for a vehicle with `rows`. Caller commits.

    Idempotent: re-running with the same inputs yields the same rows and never
    duplicates. An empty `rows` clears the vehicle's insights (the graceful
    outcome for a vehicle with no resolvable schedule).
    """
    await db.execute(
        delete(MaintenanceInsight).where(
            MaintenanceInsight.vehicle_id == vehicle_id
        )
    )
    for row in rows:
        db.add(MaintenanceInsight(vehicle_id=vehicle_id, **row))
    await db.flush()
    return len(rows)


async def list_for_vehicle(
    db: AsyncSession, vehicle_id: int
) -> list[MaintenanceInsight]:
    """Every precomputed insight for a vehicle, ordered by task code."""
    result = await db.execute(
        select(MaintenanceInsight)
        .where(MaintenanceInsight.vehicle_id == vehicle_id)
        .order_by(MaintenanceInsight.task_code.asc())
    )
    return list(result.scalars().all())


async def list_for_vehicles(
    db: AsyncSession, vehicle_ids: list[int]
) -> list[MaintenanceInsight]:
    """Every precomputed insight for a set of vehicles — one query.

    Ordered by (vehicle_id, task_code) so the caller can group deterministically.
    """
    if not vehicle_ids:
        return []
    result = await db.execute(
        select(MaintenanceInsight)
        .where(MaintenanceInsight.vehicle_id.in_(vehicle_ids))
        .order_by(
            MaintenanceInsight.vehicle_id.asc(),
            MaintenanceInsight.task_code.asc(),
        )
    )
    return list(result.scalars().all())
