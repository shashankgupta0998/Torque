"""Maintenance-insight precompute service — MOD-026 (ARCH-021).

Wires the deterministic rules engine to the text renderer and persists the
result into `maintenance_insights`. The maintenance *decision* always comes
from `evaluate_vehicle`; the model only renders prose.
"""
from __future__ import annotations

from datetime import date
from typing import Awaitable, Callable

from sqlalchemy.ext.asyncio import AsyncSession

from app.maintenance.insight_renderer import InsightText, render_insights
from app.maintenance.rules_engine import TaskStatus, evaluate_vehicle
from app.models.vehicle import Vehicle
from app.repositories import insight_repo

# A renderer turns the engine's decided tasks into recommendation/reason prose.
Renderer = Callable[[list[TaskStatus], str], Awaitable[list[InsightText]]]


async def recompute_vehicle(
    vehicle_id: int,
    db: AsyncSession,
    *,
    render: Renderer = render_insights,
    as_of: date | None = None,
) -> int:
    """Recompute and persist a vehicle's maintenance insights. Caller commits.

    The rules engine decides every task's status; `render` only formats text.
    Idempotent — replaces the vehicle's rows wholesale. A vehicle with no
    resolvable schedule yields zero rows (and clears any stale rows).
    Returns the number of insight rows written.
    """
    evaluation = await evaluate_vehicle(vehicle_id, db, as_of=as_of)

    vehicle = await db.get(Vehicle, vehicle_id)
    vehicle_label = (
        f"{vehicle.make} {vehicle.model_name} {vehicle.year}"
        if vehicle
        else "vehicle"
    )

    texts = await render(evaluation.tasks, vehicle_label)
    rows = [
        {
            "task_code": task.task_code,
            "task_label": task.task_label,
            "status": task.status,
            "schedule_variant": task.schedule_variant,
            "recommendation": text.recommendation,
            "reason": text.reason,
            "interval_km": task.interval_km,
            "interval_months": task.interval_months,
        }
        for task, text in zip(evaluation.tasks, texts)
    ]
    return await insight_repo.replace_vehicle_insights(db, vehicle_id, rows)
