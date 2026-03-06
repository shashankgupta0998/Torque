"""
Analytics service — MOD-021, SPECS §4.14.

Computes platform-wide dashboard metrics.
ARCH-004: All DB queries go through the repository layer (analytics_repo).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories import analytics_repo


async def compute_dashboard_metrics(db: AsyncSession) -> dict:
    """Compute all dashboard KPIs in a single call.

    Returns a dict of platform health, booking, provider, payment,
    quality, and system metrics. All queries delegated to analytics_repo.
    """
    now = datetime.now(timezone.utc)
    thirty_days_ago = now - timedelta(days=30)

    # ── Platform health ─────────────────────────────────────────────
    active_providers = await analytics_repo.count_active_providers(db)
    active_customers = await analytics_repo.count_active_customers(db)
    total_bookings = await analytics_repo.count_total_bookings(db)

    # ── Revenue metrics ─────────────────────────────────────────────
    total_platform_fee = await analytics_repo.sum_platform_fees(db)
    avg_repair = await analytics_repo.avg_repair_cost(db)
    avg_fee = await analytics_repo.avg_booking_fee(db)

    # ── Booking metrics (last 30 days) ──────────────────────────────
    bookings_completed_30d = await analytics_repo.count_bookings_completed_since(
        db, thirty_days_ago
    )
    bookings_cancelled_30d = await analytics_repo.count_bookings_cancelled_since(
        db, thirty_days_ago
    )
    bookings_created_30d = await analytics_repo.count_bookings_created_since(
        db, thirty_days_ago
    )
    completion_rate_30d = (
        round(bookings_completed_30d / bookings_created_30d * 100, 1)
        if bookings_created_30d > 0
        else 0.0
    )

    # ── Provider metrics ────────────────────────────────────────────
    suspended_providers = await analytics_repo.count_suspended_providers(db)
    avg_provider_rating = await analytics_repo.avg_active_provider_rating(db)
    providers_pending = await analytics_repo.count_providers_with_pending_invoices(db)

    # ── Payment metrics ─────────────────────────────────────────────
    successful_payments = await analytics_repo.count_successful_payments(db)
    failed_payments = await analytics_repo.count_failed_payments(db)
    refunded_amount = await analytics_repo.sum_refunded_amount(db)

    # ── Quality metrics ─────────────────────────────────────────────
    avg_customer_rating = await analytics_repo.avg_review_rating(db)
    disputes_open = await analytics_repo.count_open_disputes(db)
    disputes_resolved_30d = await analytics_repo.count_disputes_resolved_since(
        db, thirty_days_ago
    )

    # ── System health ───────────────────────────────────────────────
    failed_jobs_count = await analytics_repo.count_failed_jobs(db)
    reconciliation_alerts_open = await analytics_repo.count_open_reconciliation_alerts(db)

    return {
        "platform": {
            "active_providers": active_providers,
            "active_customers": active_customers,
            "total_bookings": total_bookings,
        },
        "revenue": {
            "total_platform_fee_collected": str(total_platform_fee),
            "avg_repair_cost": str(round(avg_repair, 2)),
            "avg_booking_fee": str(round(avg_fee, 2)),
        },
        "bookings_30d": {
            "completed": bookings_completed_30d,
            "cancelled": bookings_cancelled_30d,
            "created": bookings_created_30d,
            "completion_rate_pct": completion_rate_30d,
        },
        "providers": {
            "suspended_count": suspended_providers,
            "avg_rating": str(round(avg_provider_rating, 2)),
            "with_pending_invoices": providers_pending,
        },
        "payments": {
            "successful_count": successful_payments,
            "failed_count": failed_payments,
            "refunded_amount": str(refunded_amount),
        },
        "quality": {
            "avg_customer_rating": str(round(avg_customer_rating, 2)),
            "disputes_open": disputes_open,
            "disputes_resolved_30d": disputes_resolved_30d,
        },
        "system": {
            "failed_jobs_count": failed_jobs_count,
            "reconciliation_alerts_open": reconciliation_alerts_open,
        },
    }
