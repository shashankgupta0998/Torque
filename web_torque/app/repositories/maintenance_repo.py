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
