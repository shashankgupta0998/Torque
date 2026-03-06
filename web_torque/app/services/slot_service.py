"""
Slot availability service — SPECS §6.10, CLAUDE.md Pattern 11.

BR-SLOT-001: Slots computed on-the-fly from working hours + existing bookings.
             No Slots table exists.
BR-SLOT-002: Slot granularity: fixed 1-hour blocks.
BR-SLOT-003: Minimum advance: 2 hours from now_ist, rounded up to next full hour.
BR-SLOT-005: Slot available if active_bookings + soft_locks < bay_count.
BR-SLOT-006: Blocked dates and closed days yield zero slots.

ARCH-017: Slot soft-lock is entirely server-side. No public hold-slot endpoint.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import redis.asyncio as aioredis
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppException
from app.models.booking import Booking
from app.models.provider import ServiceProvider

IST = ZoneInfo("Asia/Kolkata")


# ── Slot availability ────────────────────────────────────────────────


async def get_available_slots(
    provider_id: int,
    date_str: str,
    db: AsyncSession,
    r: aioredis.Redis,
) -> list[dict]:
    """Compute available slots for a provider on a given date.

    Stateless: no Slots table (BR-SLOT-001).
    Returns list of { time: "HH:00", available: bool, reason?: str }.
    """
    # Fetch provider
    provider = await db.get(ServiceProvider, provider_id)
    if provider is None or provider.status != "active":
        raise AppException(404, "NOT_FOUND", "Provider not found or inactive")

    # Parse date and get day name
    try:
        target_date = datetime.strptime(date_str, "%Y-%m-%d").date()
    except ValueError:
        raise AppException(400, "VALIDATION_ERROR", "Invalid date format (expected YYYY-MM-DD)")

    day_name = target_date.strftime("%a").lower()  # e.g. "mon", "tue"

    # BR-SLOT-006: blocked dates → zero slots
    blocked = provider.blocked_dates or []
    if date_str in blocked:
        return []

    # Working hours for this day
    working_hours = provider.working_hours or {}
    hours = working_hours.get(day_name)

    # BR-SLOT-006: closed day → zero slots
    if not hours:
        return []

    open_h = int(str(hours.get("open", "09:00")).split(":")[0])
    close_h = int(str(hours.get("close", "18:00")).split(":")[0])

    # BR-SLOT-003: minimum advance booking (2h from now_ist, rounded up)
    now_ist = datetime.now(IST)
    min_bookable = _ceil_to_hour(now_ist + timedelta(hours=2))

    slots: list[dict] = []
    for hour in range(open_h, close_h):
        slot_ist = datetime(
            target_date.year,
            target_date.month,
            target_date.day,
            hour,
            tzinfo=IST,
        )

        # Check advance window
        if slot_ist < min_bookable:
            slots.append({
                "time": f"{hour:02d}:00",
                "available": False,
                "reason": "advance_window",
            })
            continue

        # Count active bookings at this slot
        slot_utc = slot_ist.astimezone(ZoneInfo("UTC"))
        slot_end_utc = slot_utc + timedelta(hours=1)

        booked_count = await _count_active_at_slot(
            db, provider_id, slot_utc, slot_end_utc
        )

        # Check Redis soft-locks
        lock_key = f"slot_lock:{provider_id}:{date_str}:{hour}"
        soft_locked = await r.exists(lock_key)

        # BR-SLOT-005: available if booked + soft_locks < bay_count
        available = (booked_count + int(soft_locked)) < (provider.bay_count or 1)

        slot_info: dict = {"time": f"{hour:02d}:00", "available": available}
        if not available:
            slot_info["reason"] = "fully_booked"
        slots.append(slot_info)

    return slots


# ── Slot locking (server-side only — ARCH-017) ───────────────────────


async def acquire_soft_lock(
    provider_id: int,
    date_str: str,
    hour: int,
    r: aioredis.Redis,
) -> None:
    """Write Redis soft-lock for a slot (TTL 300s).

    BR-BOOK-003: Redis key slot_lock:{provider_id}:{date}:{hour}, TTL 300s.
    Written server-side at the start of POST /bookings (ARCH-017).
    """
    lock_key = f"slot_lock:{provider_id}:{date_str}:{hour}"
    await r.setex(lock_key, 300, "1")


async def release_soft_lock(
    provider_id: int,
    date_str: str,
    hour: int,
    r: aioredis.Redis,
) -> None:
    """Release a Redis soft-lock (e.g. on payment failure or cancellation)."""
    lock_key = f"slot_lock:{provider_id}:{date_str}:{hour}"
    await r.delete(lock_key)


async def acquire_hard_lock(
    provider_id: int,
    scheduled_at: datetime,
    db: AsyncSession,
) -> None:
    """Acquire PostgreSQL advisory lock for slot concurrency.

    BR-BOOK-004: Prevents two simultaneous payments for the same slot.
    Lock is transaction-scoped — released automatically on commit/rollback.

    Raises:
        AppException 409 SLOT_CONFLICT if lock cannot be acquired.
    """
    from app.repositories import booking_repo

    epoch_hour = int(scheduled_at.timestamp()) // 3600
    acquired = await booking_repo.try_advisory_lock(db, provider_id, epoch_hour)

    if not acquired:
        raise AppException(
            409,
            "SLOT_CONFLICT",
            "Slot no longer available; choose another time",
        )


# ── Validation ────────────────────────────────────────────────────────


def validate_scheduled_at(scheduled_at: datetime) -> None:
    """BR-BOOK-002: Minimum advance booking — 2 hours from now IST, rounded up.

    Raises AppException if scheduled_at is too soon.
    """
    now_ist = datetime.now(IST)
    min_bookable = _ceil_to_hour(now_ist + timedelta(hours=2))

    # Convert scheduled_at to IST for comparison
    scheduled_ist = scheduled_at.astimezone(IST)

    if scheduled_ist < min_bookable:
        raise AppException(
            400,
            "VALIDATION_ERROR",
            f"Booking must be at least 2 hours in advance. "
            f"Earliest available: {min_bookable.strftime('%Y-%m-%d %H:%M')} IST",
        )


# ── Helpers ───────────────────────────────────────────────────────────


def _ceil_to_hour(dt: datetime) -> datetime:
    """Round up to the next full hour. If already on the hour, return as-is."""
    if dt.minute == 0 and dt.second == 0 and dt.microsecond == 0:
        return dt.replace(microsecond=0)
    return (dt + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)


async def _count_active_at_slot(
    db: AsyncSession,
    provider_id: int,
    slot_start: datetime,
    slot_end: datetime,
) -> int:
    """Count non-cancelled bookings in a slot window."""
    result = await db.execute(
        select(func.count(Booking.id)).where(
            and_(
                Booking.provider_id == provider_id,
                Booking.scheduled_at >= slot_start,
                Booking.scheduled_at < slot_end,
                Booking.status != "cancelled",
            )
        )
    )
    return result.scalar() or 0
