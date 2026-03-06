"""
Invoicing background jobs — Celery tasks (MOD-018).

- generate_monthly_invoices:  Monthly invoice generation for all active providers (BR-PAY-007)
- auto_suspend_providers:     Suspend providers with overdue invoices (BR-PAY-008)

ARCH-015: All Celery tasks must be fully idempotent.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

from app.jobs.celery_app import celery_app

logger = logging.getLogger(__name__)


# ── Sync DB session for Celery tasks ──────────────────────────────────


def _get_sync_db():
    """Create a synchronous DB session for Celery tasks.

    Uses a sync engine derived from the async DATABASE_URL.
    """
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from app.config import settings

    sync_url = settings.DATABASE_URL.replace("+asyncpg", "")
    engine = create_engine(sync_url, pool_size=5, max_overflow=2)
    return Session(engine)


# ── generate_monthly_invoices (BR-PAY-007) ───────────────────────────


@celery_app.task(
    bind=True,
    name="app.jobs.invoice_jobs.generate_monthly_invoices",
)
def generate_monthly_invoices(self) -> None:
    """Generate monthly invoices for all active providers.

    BR-PAY-007: Runs at 18:31 UTC on 1st of month (= 00:01 IST).
    Idempotent: UNIQUE(provider_id, month, year) — skip if invoice
    already exists for the period.

    For each active provider:
      - Count completed bookings in previous month
      - Look up provider's slab structure (ProviderSlab)
      - Calculate invoice_amount based on slab fee x booking count
      - Calculate gst_amount (18% GST rate from PlatformConfig)
      - Generate invoice_number (MINV-YYYYMM-{uuid6})
      - Due date: 7 days after generation (BR-PAY-008)
      - Create MonthlyInvoice record
    """
    import uuid

    from sqlalchemy import func, select

    from app.models.admin import PlatformConfig
    from app.models.booking import Booking
    from app.models.invoice import MonthlyInvoice
    from app.models.provider import ProviderSlab, ServiceProvider

    logger.info("generate_monthly_invoices: starting")

    # Determine the billing period (previous month)
    today = date.today()
    # First day of current month
    first_of_current = today.replace(day=1)
    # Last day of previous month
    last_of_prev = first_of_current - timedelta(days=1)
    billing_month = last_of_prev.month
    billing_year = last_of_prev.year
    # Date range for the previous month
    first_of_prev = last_of_prev.replace(day=1)

    db = _get_sync_db()
    try:
        # Read GST rate from PlatformConfig (ARCH-009: no hardcoded rates)
        gst_config = db.execute(
            select(PlatformConfig).where(
                PlatformConfig.key == "booking_fee_gst_rate"
            )
        ).scalar_one_or_none()
        if gst_config is None:
            logger.error("generate_monthly_invoices: PlatformConfig key 'booking_fee_gst_rate' not found")
            return
        gst_rate = Decimal(gst_config.value)

        # Get all active providers
        providers = (
            db.execute(
                select(ServiceProvider).where(
                    ServiceProvider.status == "active"
                )
            )
            .scalars()
            .all()
        )

        generated_count = 0
        skipped_count = 0

        for provider in providers:
            # Idempotency: skip if invoice already exists for this period
            existing = db.execute(
                select(MonthlyInvoice).where(
                    MonthlyInvoice.provider_id == provider.id,
                    MonthlyInvoice.month == billing_month,
                    MonthlyInvoice.year == billing_year,
                )
            ).scalar_one_or_none()

            if existing is not None:
                skipped_count += 1
                continue

            # Count completed bookings in the previous month
            booking_count = (
                db.execute(
                    select(func.count(Booking.id)).where(
                        Booking.provider_id == provider.id,
                        Booking.status == "completed",
                        Booking.completed_at >= datetime(
                            first_of_prev.year,
                            first_of_prev.month,
                            first_of_prev.day,
                            tzinfo=timezone.utc,
                        ),
                        Booking.completed_at < datetime(
                            first_of_current.year,
                            first_of_current.month,
                            first_of_current.day,
                            tzinfo=timezone.utc,
                        ),
                    )
                )
                .scalar_one()
            )

            # Look up provider's slab structure
            slabs = (
                db.execute(
                    select(ProviderSlab)
                    .where(ProviderSlab.provider_id == provider.id)
                    .order_by(ProviderSlab.bookings_from.asc())
                )
                .scalars()
                .all()
            )

            # Determine slab fee for the booking count
            slab_fee = Decimal("0")
            applied_slab = None
            for slab in slabs:
                if booking_count >= slab.bookings_from and (
                    slab.bookings_to is None or booking_count <= slab.bookings_to
                ):
                    slab_fee = slab.fee_amount
                    applied_slab = {
                        "bookings_from": slab.bookings_from,
                        "bookings_to": slab.bookings_to,
                        "fee_amount": str(slab.fee_amount),
                    }
                    break

            # Calculate amounts
            invoice_amount = (slab_fee * booking_count).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            gst_amount = (invoice_amount * gst_rate / Decimal("100")).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            total_with_gst = invoice_amount + gst_amount

            # Generate invoice number: MINV-YYYYMM-{uuid6}
            invoice_number = (
                f"MINV-{billing_year}{billing_month:02d}-{uuid.uuid4().hex[:12]}"
            )

            # Due date: 7 days after generation (BR-PAY-008)
            due_date = today + timedelta(days=7)

            # Create MonthlyInvoice record
            db.add(
                MonthlyInvoice(
                    provider_id=provider.id,
                    month=billing_month,
                    year=billing_year,
                    total_bookings=booking_count,
                    slab_applied=applied_slab,
                    invoice_number=invoice_number,
                    invoice_amount=invoice_amount,
                    gst_amount=gst_amount,
                    total_amount_with_gst=total_with_gst,
                    due_date=due_date,
                    status="pending",
                )
            )
            generated_count += 1

        db.commit()
        logger.info(
            "generate_monthly_invoices: generated=%d, skipped=%d (already exist)",
            generated_count,
            skipped_count,
        )
    except Exception:
        db.rollback()
        logger.exception("generate_monthly_invoices: failed")
        raise
    finally:
        db.close()


# ── auto_suspend_providers (BR-PAY-008) ──────────────────────────────


@celery_app.task(
    bind=True,
    name="app.jobs.invoice_jobs.auto_suspend_providers",
)
def auto_suspend_providers(self) -> None:
    """Suspend providers with overdue invoices.

    BR-PAY-008: Runs at 02:30 UTC daily (= 08:00 IST).
    Query: SELECT monthly_invoices WHERE status='pending' AND
           due_date < today AND (grace_extended_until IS NULL OR
           grace_extended_until < today).
    For each: set invoice.status='overdue', update
              provider.invoice_status='suspended'.
    ARCH-015: Idempotent — skip already-overdue invoices.
    """
    from sqlalchemy import or_, select

    from app.models.invoice import MonthlyInvoice
    from app.models.provider import ServiceProvider

    logger.info("auto_suspend_providers: starting")
    today = date.today()

    db = _get_sync_db()
    try:
        overdue_invoices = (
            db.execute(
                select(MonthlyInvoice).where(
                    MonthlyInvoice.status == "pending",
                    MonthlyInvoice.due_date < today,
                    or_(
                        MonthlyInvoice.grace_extended_until.is_(None),
                        MonthlyInvoice.grace_extended_until < today,
                    ),
                )
            )
            .scalars()
            .all()
        )

        suspended_count = 0
        for invoice in overdue_invoices:
            # Idempotent guard: skip if already overdue
            if invoice.status != "pending":
                continue

            invoice.status = "overdue"

            # Suspend the provider
            provider = db.get(ServiceProvider, invoice.provider_id)
            if provider is not None:
                provider.invoice_status = "suspended"

            suspended_count += 1

        db.commit()
        logger.info(
            "auto_suspend_providers: suspended %d providers", suspended_count
        )
    except Exception:
        db.rollback()
        logger.exception("auto_suspend_providers: failed")
        raise
    finally:
        db.close()
