"""Cancellation policy — the single place that turns a cancellation into a
booking transition + refund. Extracted from three scattered router handlers
(cancel_booking, reject_booking, admin_act_cancellation_request — audit #2).

The 2-hour refund window (BR-CANCEL-001/002/003) is the pure helper
`customer_refund_due`; the transition + refund mechanics are `cancel_with_refund`.
"""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.booking import Booking
from app.services import booking_state_machine

IST = ZoneInfo("Asia/Kolkata")


def customer_refund_due(scheduled_at: datetime) -> bool:
    """BR-CANCEL-001/002/003: a customer gets a full Booking Fee refund only
    when cancelling more than 2 hours before the slot. The window is computed
    server-side in IST.
    """
    now_ist = datetime.now(IST)
    scheduled_ist = scheduled_at.astimezone(IST)
    return (scheduled_ist - now_ist).total_seconds() > 7200


async def cancel_with_refund(
    booking: Booking,
    *,
    actor_role: str,
    actor_id: int | None,
    note: str | None,
    refund: bool,
    db: AsyncSession,
) -> Booking:
    """Transition a booking to `cancelled` and, when `refund` is True, flag the
    Booking Fee as refunded and dispatch the async refund job (BR-CANCEL-008).

    Behaviour is identical to the inline logic previously duplicated across
    cancel_booking, reject_booking and admin_act_cancellation_request. The
    caller commits the transaction and sets `cancellation_reason` if needed.
    """
    updated = await booking_state_machine.transition(
        booking, "cancelled", actor_role, actor_id, db, note=note
    )
    if refund:
        updated.booking_fee_refunded = True
        await db.flush()
        # Local import — matches the routers' deferred import of the Celery
        # task and avoids a jobs<->services import cycle at module load.
        from app.jobs.payment_jobs import refund_booking_fee

        refund_booking_fee.delay(booking.id)
    return updated
