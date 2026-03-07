"""
Booking history fetcher — MOD-023B (TASK-V1.1-017)

Fetches completed bookings for the authenticated customer.
Used by the agent for:
  - Service history tracking (Topic 5)
  - Next service estimation (Topic 6)

AC-AGENT-012: Only returns bookings for the authenticated customer.
"""
import logging

from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.booking import Booking

logger = logging.getLogger(__name__)


async def get_customer_history(
    db: AsyncSession,
    customer_id: int,
    *,
    vehicle_id: int | None = None,
    limit: int = 20,
) -> list[dict]:
    """
    Get completed booking history for a customer.

    Args:
        customer_id: The authenticated customer's user ID
        vehicle_id: Optional filter by specific vehicle
        limit: Max bookings to return

    Returns:
        List of dicts with service history info for LLM context.
    """
    conditions = [
        Booking.customer_id == customer_id,
        Booking.status == "completed",
    ]

    if vehicle_id:
        conditions.append(Booking.vehicle_id == vehicle_id)

    result = await db.execute(
        select(Booking)
        .where(and_(*conditions))
        .order_by(Booking.completed_at.desc())
        .limit(limit)
    )
    bookings = list(result.scalars().all())

    history = []
    for b in bookings:
        entry = {
            "booking_id": b.id,
            "vehicle_id": b.vehicle_id,
            "service_id": b.service_id,
            "status": b.status,
            "completed_at": b.completed_at.isoformat() if b.completed_at else None,
            "scheduled_at": b.scheduled_at.isoformat() if b.scheduled_at else None,
            "provider_id": b.provider_id,
        }
        history.append(entry)

    logger.info(
        "Fetched %d completed bookings for customer #%d (vehicle=%s)",
        len(history), customer_id, vehicle_id,
    )
    return history
