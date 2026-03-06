"""
Analytics repository — aggregate queries for MOD-021 dashboard.

ARCH-004: All DB queries go through the repository layer.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.admin import FailedJob
from app.models.booking import Booking
from app.models.dispute import Dispute
from app.models.invoice import MonthlyInvoice
from app.models.payment import PaymentEvent, ReconciliationAlert
from app.models.provider import ServiceProvider
from app.models.review import Review
from app.models.user import User


# ── Platform health ─────────────────────────────────────────────────


async def count_active_providers(db: AsyncSession) -> int:
    """Count providers with status='active'."""
    result = await db.execute(
        select(func.count(ServiceProvider.id)).where(
            ServiceProvider.status == "active"
        )
    )
    return result.scalar() or 0


async def count_active_customers(db: AsyncSession) -> int:
    """Count users with role='customer' and status='active'."""
    result = await db.execute(
        select(func.count(User.id)).where(
            and_(User.role == "customer", User.status == "active")
        )
    )
    return result.scalar() or 0


async def count_total_bookings(db: AsyncSession) -> int:
    """Count all bookings."""
    result = await db.execute(select(func.count(Booking.id)))
    return result.scalar() or 0


# ── Revenue metrics ─────────────────────────────────────────────────


async def sum_platform_fees(db: AsyncSession) -> float:
    """Sum of booking_fee for completed bookings."""
    result = await db.execute(
        select(func.coalesce(func.sum(Booking.booking_fee), 0)).where(
            Booking.status == "completed"
        )
    )
    return result.scalar() or 0


async def avg_repair_cost(db: AsyncSession) -> float:
    """Average repair_cost for completed bookings."""
    result = await db.execute(
        select(func.coalesce(func.avg(Booking.repair_cost), 0)).where(
            Booking.status == "completed"
        )
    )
    return result.scalar() or 0


async def avg_booking_fee(db: AsyncSession) -> float:
    """Average booking_fee for completed bookings."""
    result = await db.execute(
        select(func.coalesce(func.avg(Booking.booking_fee), 0)).where(
            Booking.status == "completed"
        )
    )
    return result.scalar() or 0


# ── Booking metrics (windowed) ──────────────────────────────────────


async def count_bookings_completed_since(
    db: AsyncSession, since: datetime
) -> int:
    """Count completed bookings since a given timestamp."""
    result = await db.execute(
        select(func.count(Booking.id)).where(
            and_(
                Booking.status == "completed",
                Booking.completed_at >= since,
            )
        )
    )
    return result.scalar() or 0


async def count_bookings_cancelled_since(
    db: AsyncSession, since: datetime
) -> int:
    """Count cancelled bookings since a given timestamp."""
    result = await db.execute(
        select(func.count(Booking.id)).where(
            and_(
                Booking.status == "cancelled",
                Booking.cancelled_at >= since,
            )
        )
    )
    return result.scalar() or 0


async def count_bookings_created_since(
    db: AsyncSession, since: datetime
) -> int:
    """Count bookings created since a given timestamp."""
    result = await db.execute(
        select(func.count(Booking.id)).where(Booking.created_at >= since)
    )
    return result.scalar() or 0


# ── Provider metrics ────────────────────────────────────────────────


async def count_suspended_providers(db: AsyncSession) -> int:
    """Count providers with invoice_status='suspended'."""
    result = await db.execute(
        select(func.count(ServiceProvider.id)).where(
            ServiceProvider.invoice_status == "suspended"
        )
    )
    return result.scalar() or 0


async def avg_active_provider_rating(db: AsyncSession) -> float:
    """Average rating_score for active providers."""
    result = await db.execute(
        select(func.coalesce(func.avg(ServiceProvider.rating_score), 0)).where(
            ServiceProvider.status == "active"
        )
    )
    return result.scalar() or 0


async def count_providers_with_pending_invoices(db: AsyncSession) -> int:
    """Count distinct providers with pending monthly invoices."""
    result = await db.execute(
        select(func.count(func.distinct(MonthlyInvoice.provider_id))).where(
            MonthlyInvoice.status == "pending"
        )
    )
    return result.scalar() or 0


# ── Payment metrics ─────────────────────────────────────────────────


async def count_successful_payments(db: AsyncSession) -> int:
    """Count payment.captured events."""
    result = await db.execute(
        select(func.count(PaymentEvent.id)).where(
            PaymentEvent.event_type == "payment.captured"
        )
    )
    return result.scalar() or 0


async def count_failed_payments(db: AsyncSession) -> int:
    """Count payment.failed events."""
    result = await db.execute(
        select(func.count(PaymentEvent.id)).where(
            PaymentEvent.event_type == "payment.failed"
        )
    )
    return result.scalar() or 0


async def sum_refunded_amount(db: AsyncSession) -> float:
    """Sum of amounts for refund.processed events."""
    result = await db.execute(
        select(func.coalesce(func.sum(PaymentEvent.amount), 0)).where(
            PaymentEvent.event_type == "refund.processed"
        )
    )
    return result.scalar() or 0


# ── Quality metrics ─────────────────────────────────────────────────


async def avg_review_rating(db: AsyncSession) -> float:
    """Average rating across all reviews."""
    result = await db.execute(
        select(func.coalesce(func.avg(Review.rating), 0))
    )
    return result.scalar() or 0


async def count_open_disputes(db: AsyncSession) -> int:
    """Count disputes with status in ('open', 'under_review')."""
    result = await db.execute(
        select(func.count(Dispute.id)).where(
            Dispute.status.in_(["open", "under_review"])
        )
    )
    return result.scalar() or 0


async def count_disputes_resolved_since(
    db: AsyncSession, since: datetime
) -> int:
    """Count disputes resolved since a given timestamp."""
    result = await db.execute(
        select(func.count(Dispute.id)).where(
            and_(
                Dispute.status == "resolved",
                Dispute.resolved_at >= since,
            )
        )
    )
    return result.scalar() or 0


# ── System health ───────────────────────────────────────────────────


async def count_failed_jobs(db: AsyncSession) -> int:
    """Count all failed jobs."""
    result = await db.execute(select(func.count(FailedJob.id)))
    return result.scalar() or 0


async def count_open_reconciliation_alerts(db: AsyncSession) -> int:
    """Count reconciliation alerts with status='open'."""
    result = await db.execute(
        select(func.count(ReconciliationAlert.id)).where(
            ReconciliationAlert.status == "open"
        )
    )
    return result.scalar() or 0
