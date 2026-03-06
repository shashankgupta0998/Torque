"""
Updated quote repository — DB operations for UpdatedQuote.

ARCH-004: All DB queries go through the repository layer.
BR-UPDQ-002: Only one pending updated quote per booking.
"""

from __future__ import annotations

from typing import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppException
from app.models.quote import UpdatedQuote


async def get_by_id(
    db: AsyncSession, quote_id: int
) -> UpdatedQuote | None:
    """Fetch an updated quote by ID."""
    return await db.get(UpdatedQuote, quote_id)


async def get_or_404(
    db: AsyncSession, quote_id: int
) -> UpdatedQuote:
    """Fetch an updated quote by ID or raise 404."""
    quote = await db.get(UpdatedQuote, quote_id)
    if quote is None:
        raise AppException(404, "NOT_FOUND", "Updated quote not found")
    return quote


async def get_pending_by_booking_id(
    db: AsyncSession, booking_id: int
) -> UpdatedQuote | None:
    """Fetch the pending updated quote for a booking.

    BR-UPDQ-002: At most one pending per booking (enforced by partial unique index).
    """
    result = await db.execute(
        select(UpdatedQuote).where(
            UpdatedQuote.booking_id == booking_id,
            UpdatedQuote.status == "pending",
        )
    )
    return result.scalar_one_or_none()


async def get_all_by_booking_id(
    db: AsyncSession, booking_id: int
) -> Sequence[UpdatedQuote]:
    """Fetch all updated quotes for a booking (any status), ordered by sent_at."""
    result = await db.execute(
        select(UpdatedQuote)
        .where(UpdatedQuote.booking_id == booking_id)
        .order_by(UpdatedQuote.sent_at.desc())
    )
    return result.scalars().all()


async def create(
    db: AsyncSession,
    **kwargs,
) -> UpdatedQuote:
    """Create a new updated quote."""
    quote = UpdatedQuote(**kwargs)
    db.add(quote)
    await db.flush()
    return quote
