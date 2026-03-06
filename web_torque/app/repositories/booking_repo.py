"""
Booking repository — DB operations for Booking, BookingStatusHistory, CancellationRequest.

ARCH-004: All DB queries go through the repository layer.
ARCH-014: Optimistic locking via version column on all booking updates.
"""

from __future__ import annotations

from datetime import datetime
from typing import Sequence

from sqlalchemy import and_, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppException
from app.models.booking import Booking, BookingStatusHistory, CancellationRequest


# ── Booking CRUD ──────────────────────────────────────────────────────


async def get_by_id(db: AsyncSession, booking_id: int) -> Booking | None:
    """Fetch a booking by ID."""
    return await db.get(Booking, booking_id)


async def get_or_404(
    db: AsyncSession,
    booking_id: int,
    *,
    lock: bool = False,
) -> Booking:
    """Fetch a booking by ID or raise 404.

    Args:
        lock: If True, use SELECT ... FOR UPDATE to lock the row.
    """
    if lock:
        result = await db.execute(
            select(Booking).where(Booking.id == booking_id).with_for_update()
        )
        booking = result.scalar_one_or_none()
    else:
        booking = await db.get(Booking, booking_id)

    if booking is None:
        raise AppException(404, "NOT_FOUND", f"Booking {booking_id} not found")
    return booking


async def get_by_idempotency_key(
    db: AsyncSession, key: str
) -> Booking | None:
    """Check if a booking with this idempotency key already exists."""
    result = await db.execute(
        select(Booking).where(Booking.idempotency_key == key)
    )
    return result.scalar_one_or_none()


async def count_active_at_slot(
    db: AsyncSession,
    provider_id: int,
    slot_start: datetime,
    slot_end: datetime,
) -> int:
    """Count non-cancelled bookings overlapping a given slot.

    Used for slot availability checks (BR-SLOT-005).
    """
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


async def count_customer_bookings(
    db: AsyncSession,
    customer_id: int,
    *,
    status: str | None = None,
) -> int:
    """Count bookings for a customer, optionally filtered by status."""
    query = select(func.count(Booking.id)).where(
        Booking.customer_id == customer_id
    )
    if status:
        query = query.where(Booking.status == status)
    result = await db.execute(query)
    return result.scalar() or 0


async def get_customer_bookings(
    db: AsyncSession,
    customer_id: int,
    *,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> Sequence[Booking]:
    """Fetch bookings for a customer, optionally filtered by status."""
    query = select(Booking).where(Booking.customer_id == customer_id)
    if status:
        query = query.where(Booking.status == status)
    query = query.order_by(Booking.created_at.desc()).limit(limit).offset(offset)
    result = await db.execute(query)
    return result.scalars().all()


async def get_provider_bookings(
    db: AsyncSession,
    provider_id: int,
    *,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> Sequence[Booking]:
    """Fetch bookings for a provider, optionally filtered by status."""
    query = select(Booking).where(Booking.provider_id == provider_id)
    if status:
        query = query.where(Booking.status == status)
    query = query.order_by(Booking.created_at.desc()).limit(limit).offset(offset)
    result = await db.execute(query)
    return result.scalars().all()


async def get_pending_expired(
    db: AsyncSession, cutoff: datetime
) -> Sequence[Booking]:
    """Fetch pending bookings older than cutoff for auto-cancellation (BR-BOOK-007)."""
    result = await db.execute(
        select(Booking)
        .where(
            and_(
                Booking.status == "pending",
                Booking.created_at < cutoff,
            )
        )
        .with_for_update(skip_locked=True)
    )
    return result.scalars().all()


# ── BookingStatusHistory ──────────────────────────────────────────────


async def get_status_history(
    db: AsyncSession, booking_id: int
) -> Sequence[BookingStatusHistory]:
    """Fetch full status history for a booking (ordered by created_at)."""
    result = await db.execute(
        select(BookingStatusHistory)
        .where(BookingStatusHistory.booking_id == booking_id)
        .order_by(BookingStatusHistory.created_at)
    )
    return result.scalars().all()


# ── CancellationRequest ──────────────────────────────────────────────


async def get_cancellation_request(
    db: AsyncSession, booking_id: int
) -> CancellationRequest | None:
    """Fetch the cancellation request for a booking (UNIQUE constraint: max 1)."""
    result = await db.execute(
        select(CancellationRequest).where(
            CancellationRequest.booking_id == booking_id
        )
    )
    return result.scalar_one_or_none()


async def create_cancellation_request(
    db: AsyncSession,
    *,
    booking_id: int,
    provider_id: int,
    reason: str,
) -> CancellationRequest:
    """Create a provider cancellation request (AC-BOOK-009)."""
    request = CancellationRequest(
        booking_id=booking_id,
        provider_id=provider_id,
        reason=reason,
        status="pending",
    )
    db.add(request)
    await db.flush()
    return request


# ── Advisory lock for slot concurrency (Pattern 11) ──────────────────


async def try_advisory_lock(
    db: AsyncSession, provider_id: int, epoch_hour: int
) -> bool:
    """Attempt to acquire a PostgreSQL transaction-scoped advisory lock.

    BR-BOOK-004: Prevents two simultaneous payments for the same slot.
    Lock is automatically released at transaction end.

    Args:
        provider_id: Service provider ID.
        epoch_hour:  scheduled_at as epoch // 3600.

    Returns:
        True if lock acquired, False if contention.
    """
    lock_int = provider_id * 10_000 + (epoch_hour % 10_000)
    result = await db.execute(
        text("SELECT pg_try_advisory_xact_lock(:lock_int)"),
        {"lock_int": lock_int},
    )
    return bool(result.scalar())


# ── Admin booking management ─────────────────────────────────────────


async def get_all_admin(
    db: AsyncSession,
    *,
    status: str | None = None,
    customer_id: int | None = None,
    provider_id: int | None = None,
    limit: int = 50,
    offset: int = 0,
) -> Sequence[Booking]:
    """Fetch all bookings platform-wide with optional filters (admin view)."""
    query = select(Booking)
    if status:
        query = query.where(Booking.status == status)
    if customer_id:
        query = query.where(Booking.customer_id == customer_id)
    if provider_id:
        query = query.where(Booking.provider_id == provider_id)
    query = query.order_by(Booking.created_at.desc()).limit(limit).offset(offset)
    result = await db.execute(query)
    return result.scalars().all()


async def count_all_admin(
    db: AsyncSession,
    *,
    status: str | None = None,
    customer_id: int | None = None,
    provider_id: int | None = None,
) -> int:
    """Count all bookings platform-wide with optional filters."""
    query = select(func.count(Booking.id))
    if status:
        query = query.where(Booking.status == status)
    if customer_id:
        query = query.where(Booking.customer_id == customer_id)
    if provider_id:
        query = query.where(Booking.provider_id == provider_id)
    result = await db.execute(query)
    return result.scalar() or 0
