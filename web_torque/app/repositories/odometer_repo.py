"""Odometer readings repository — MOD-024 (ARCH-004).

odometer_readings is append-only: this module exposes a writer and two
read helpers, and never updates or deletes a row.
"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.vehicle_usage import OdometerReading


async def latest_reading_km(db: AsyncSession, vehicle_id: int) -> int | None:
    """Highest odometer reading recorded for a vehicle, or None if it has none."""
    result = await db.execute(
        select(func.max(OdometerReading.reading_km)).where(
            OdometerReading.vehicle_id == vehicle_id
        )
    )
    return result.scalar()


async def exists_for_booking(db: AsyncSession, booking_id: int) -> bool:
    """True when an odometer reading has been recorded for a booking."""
    result = await db.execute(
        select(OdometerReading.id)
        .where(OdometerReading.booking_id == booking_id)
        .limit(1)
    )
    return result.scalar() is not None


async def add_reading(
    db: AsyncSession,
    *,
    vehicle_id: int,
    reading_km: int,
    source: str,
    booking_id: int | None,
) -> OdometerReading:
    """Append a new odometer reading. Caller commits."""
    reading = OdometerReading(
        vehicle_id=vehicle_id,
        reading_km=reading_km,
        source=source,
        booking_id=booking_id,
    )
    db.add(reading)
    await db.flush()
    return reading


async def list_service_visit_readings(
    db: AsyncSession, vehicle_id: int
) -> list[OdometerReading]:
    """All `service_visit` readings for a vehicle, oldest first."""
    result = await db.execute(
        select(OdometerReading)
        .where(
            OdometerReading.vehicle_id == vehicle_id,
            OdometerReading.source == "service_visit",
        )
        .order_by(OdometerReading.recorded_at.asc())
    )
    return list(result.scalars().all())
