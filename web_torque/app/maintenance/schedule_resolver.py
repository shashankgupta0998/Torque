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
