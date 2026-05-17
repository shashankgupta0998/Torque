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
