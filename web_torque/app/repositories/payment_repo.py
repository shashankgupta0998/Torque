"""
Payment repository — DB operations for PaymentEvent and ReconciliationAlert.

ARCH-004: All DB queries go through the repository layer.
ARCH-016: gateway_event_id uniqueness check for webhook idempotency.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Sequence

from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.payment import PaymentEvent, ReconciliationAlert


# ── PaymentEvent ──────────────────────────────────────────────────────


async def gateway_event_exists(db: AsyncSession, gateway_event_id: str) -> bool:
    """Check if a webhook event has already been processed (ARCH-016).

    This is the idempotency gate — called BEFORE any write in the webhook handler.
    """
    result = await db.execute(
        select(PaymentEvent.id).where(
            PaymentEvent.gateway_event_id == gateway_event_id
        )
    )
    return result.scalar_one_or_none() is not None


async def create_payment_event(
    db: AsyncSession,
    *,
    gateway_event_id: str,
    event_type: str,
    booking_id: int | None,
    amount: Decimal,
    status: str,
    raw_payload: dict,
) -> PaymentEvent:
    """Persist a new PaymentEvent row."""
    event = PaymentEvent(
        gateway_event_id=gateway_event_id,
        event_type=event_type,
        booking_id=booking_id,
        amount=amount,
        status=status,
        raw_payload=raw_payload,
    )
    db.add(event)
    await db.flush()
    return event


async def get_events_by_booking(
    db: AsyncSession, booking_id: int
) -> Sequence[PaymentEvent]:
    """Fetch all payment events for a booking (ordered by processed_at)."""
    result = await db.execute(
        select(PaymentEvent)
        .where(PaymentEvent.booking_id == booking_id)
        .order_by(PaymentEvent.processed_at)
    )
    return result.scalars().all()


async def get_events_in_range(
    db: AsyncSession,
    start: datetime,
    end: datetime,
) -> Sequence[PaymentEvent]:
    """Fetch all payment events in a time range (used by reconciliation job)."""
    result = await db.execute(
        select(PaymentEvent)
        .where(
            and_(
                PaymentEvent.processed_at >= start,
                PaymentEvent.processed_at < end,
            )
        )
        .order_by(PaymentEvent.processed_at)
    )
    return result.scalars().all()


# ── ReconciliationAlert ───────────────────────────────────────────────


async def create_reconciliation_alert(
    db: AsyncSession,
    *,
    alert_type: str,
    booking_id: int | None,
    gateway_ref: str | None,
    description: str,
) -> ReconciliationAlert:
    """Log a reconciliation mismatch (BR-PAY-011)."""
    alert = ReconciliationAlert(
        alert_type=alert_type,
        booking_id=booking_id,
        gateway_ref=gateway_ref,
        description=description,
        status="open",
    )
    db.add(alert)
    await db.flush()
    return alert


async def resolve_alert(
    db: AsyncSession, alert_id: int
) -> ReconciliationAlert | None:
    """Mark a reconciliation alert as resolved."""
    alert = await db.get(ReconciliationAlert, alert_id)
    if alert is not None:
        alert.status = "resolved"
        alert.resolved_at = datetime.now(timezone.utc)
        await db.flush()
    return alert


async def get_open_alerts(db: AsyncSession) -> Sequence[ReconciliationAlert]:
    """Fetch all unresolved reconciliation alerts."""
    result = await db.execute(
        select(ReconciliationAlert)
        .where(ReconciliationAlert.status == "open")
        .order_by(ReconciliationAlert.created_at.desc())
    )
    return result.scalars().all()
