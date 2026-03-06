"""
Dispute repository — MOD-019, SPECS SS4.14.

ARCH-004: All DB queries go through the repository layer.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional, Sequence

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppException
from app.models.dispute import Dispute


async def get_by_id(
    db: AsyncSession, dispute_id: int
) -> Dispute | None:
    """Fetch a dispute by primary key."""
    return await db.get(Dispute, dispute_id)


async def get_or_404(
    db: AsyncSession, dispute_id: int
) -> Dispute:
    """Fetch a dispute by ID or raise 404."""
    dispute = await db.get(Dispute, dispute_id)
    if dispute is None:
        raise AppException(404, "NOT_FOUND", "Dispute not found")
    return dispute


async def get_all(
    db: AsyncSession,
    *,
    status: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> Sequence[Dispute]:
    """Admin filtered list of disputes, ordered by created_at desc."""
    stmt = select(Dispute)

    if status is not None:
        stmt = stmt.where(Dispute.status == status)

    stmt = stmt.order_by(Dispute.created_at.desc()).limit(limit).offset(offset)
    result = await db.execute(stmt)
    return result.scalars().all()


async def count_all(
    db: AsyncSession,
    *,
    status: Optional[str] = None,
) -> int:
    """Admin filtered count of disputes."""
    stmt = select(func.count(Dispute.id))

    if status is not None:
        stmt = stmt.where(Dispute.status == status)

    result = await db.execute(stmt)
    return result.scalar_one()


async def get_for_booking(
    db: AsyncSession, booking_id: int
) -> Sequence[Dispute]:
    """Get all disputes for a specific booking."""
    result = await db.execute(
        select(Dispute)
        .where(Dispute.booking_id == booking_id)
        .order_by(Dispute.created_at.desc())
    )
    return result.scalars().all()


async def create(
    db: AsyncSession,
    **kwargs: object,
) -> Dispute:
    """Create a new dispute."""
    dispute = Dispute(**kwargs)
    db.add(dispute)
    await db.flush()
    return dispute


async def create_message(
    db: AsyncSession,
    *,
    dispute_id: int,
    sender_id: int,
    sender_role: str,
    message: str,
) -> "DisputeMessage":
    """Create a new dispute message (ARCH-004 compliant)."""
    from app.models.dispute import DisputeMessage

    msg = DisputeMessage(
        dispute_id=dispute_id,
        sender_id=sender_id,
        sender_role=sender_role,
        message=message,
    )
    db.add(msg)
    await db.flush()
    return msg


async def update_status(
    db: AsyncSession,
    dispute: Dispute,
    status: str,
    resolution: Optional[str] = None,
    resolved_by: Optional[int] = None,
) -> Dispute:
    """Update dispute status.

    If status is 'resolved', sets resolved_at and resolved_by.
    """
    dispute.status = status

    if resolution is not None:
        dispute.resolution = resolution

    if status == "resolved":
        dispute.resolved_at = datetime.now(timezone.utc)
        if resolved_by is not None:
            dispute.resolved_by = resolved_by

    await db.flush()
    return dispute
