"""Odometer-calibrated distance estimation (MOD-024, SPECS §19.2, BR-USAGE-003).

Once ≥2 service-visit odometer readings exist, the measured monthly distance
overrides the customer's self-reported monthly_km_band. The correction is
written to vehicle_usage and surfaced to the customer via a gentle note.
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.vehicle_usage import OdometerReading, VehicleUsage
from app.repositories import odometer_repo

# band name → upper bound (km/month); the last band is open-ended.
_BANDS: tuple[tuple[str, float], ...] = (
    ("lt_500", 500.0),
    ("500_1500", 1500.0),
    ("1500_3000", 3000.0),
    ("gt_3000", float("inf")),
)


@dataclass
class CalibrationResult:
    """Outcome of a calibration run."""

    corrected: bool
    effective_band: str
    measured_monthly_km: float | None
    message: str | None


def band_for_km(monthly_km: float) -> str:
    """Map a measured monthly-km figure to its band (lower-inclusive ranges)."""
    for name, upper in _BANDS:
        if monthly_km < upper:
            return name
    return "gt_3000"


def measured_monthly_km(readings: list[OdometerReading]) -> float | None:
    """Effective monthly distance from ≥2 service-visit readings, else None.

    Uses the earliest and latest `service_visit` readings: the km delta over
    the elapsed time, expressed per 30-day month.
    """
    service = sorted(
        (r for r in readings if r.source == "service_visit"),
        key=lambda r: r.recorded_at,
    )
    if len(service) < 2:
        return None
    first, last = service[0], service[-1]
    days = (last.recorded_at - first.recorded_at).total_seconds() / 86400.0
    if days <= 0:
        return None
    km_delta = last.reading_km - first.reading_km
    return km_delta / (days / 30.0)


async def calibrate_vehicle(vehicle_id: int, db: AsyncSession) -> CalibrationResult:
    """Recalibrate a vehicle's monthly-km band against its odometer readings.

    With ≥2 service-visit readings whose measured band differs from the stored
    band, the stored band is corrected and a gentle note is written. The caller
    commits.
    """
    usage = await db.get(VehicleUsage, vehicle_id)
    if usage is None:
        return CalibrationResult(False, "", None, None)

    readings = await odometer_repo.list_service_visit_readings(db, vehicle_id)
    measured = measured_monthly_km(readings)
    if measured is None:
        # fewer than 2 readings — the self-reported band stands
        return CalibrationResult(False, usage.monthly_km_band, None, None)

    measured_band = band_for_km(measured)
    if measured_band == usage.monthly_km_band:
        return CalibrationResult(False, measured_band, measured, None)

    # correction — override the stored band and inform the customer
    note = (
        f"We noticed this vehicle covers about {round(measured):,} km a month, "
        f"so we've updated your driving estimate from the value you entered."
    )
    usage.monthly_km_band = measured_band
    usage.calibration_note = note
    await db.flush()
    return CalibrationResult(True, measured_band, measured, note)
