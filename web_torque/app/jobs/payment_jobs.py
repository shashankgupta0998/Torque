"""
Payment background jobs — Celery tasks.

- refund_booking_fee:    Async refund with 5x exponential backoff (Pattern 8)
- reconciliation_check:  Daily comparison against Razorpay settlements (BR-PAY-011)

ARCH-015: All Celery tasks must be fully idempotent.
BR-CANCEL-008: Refund task: 5 retries (30s→60s→120s→240s→480s), dead-letter on exhaustion.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from app.jobs.celery_app import celery_app

logger = logging.getLogger(__name__)


# ── Sync DB session for Celery tasks ──────────────────────────────────
# Celery tasks run outside the async event loop, so we use a sync session.


def _get_sync_db():
    """Create a synchronous DB session for Celery tasks.

    Uses a sync engine derived from the async DATABASE_URL.
    """
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from app.config import settings

    # Convert async URL to sync: postgresql+asyncpg:// → postgresql://
    sync_url = settings.DATABASE_URL.replace("+asyncpg", "")
    engine = create_engine(sync_url, pool_size=5, max_overflow=2)
    return Session(engine)


# ── refund_booking_fee (Pattern 8) ────────────────────────────────────


@celery_app.task(
    bind=True,
    max_retries=5,
    default_retry_delay=30,
    retry_backoff=True,
    retry_backoff_max=480,
    name="app.jobs.payment_jobs.refund_booking_fee",
)
def refund_booking_fee(self, booking_id: int) -> None:
    """Refund Booking Fee via Razorpay.

    BR-CANCEL-008: 5 retries with exponential backoff: 30s → 60s → 120s → 240s → 480s.
    Dead-letters to FailedJobs after all retries exhausted.
    ARCH-015: Idempotent — checks booking_fee_refunded before processing.
    """
    from app.integrations import razorpay_client
    from app.models.admin import FailedJob
    from app.models.booking import Booking

    try:
        db = _get_sync_db()
        try:
            booking = db.get(Booking, booking_id)
            if booking is None:
                logger.error("refund_booking_fee: booking %d not found", booking_id)
                return

            # Idempotency: already refunded
            if booking.booking_fee_refunded:
                logger.info(
                    "refund_booking_fee: booking %d already refunded — skipping",
                    booking_id,
                )
                return

            if not booking.booking_fee_razorpay_order_id:
                logger.error(
                    "refund_booking_fee: booking %d has no razorpay_order_id",
                    booking_id,
                )
                return

            # Razorpay expects paise
            amount_paise = int(
                (booking.booking_fee + booking.booking_fee_gst_amount) * 100
            )

            razorpay_client.refund_payment(
                booking.booking_fee_razorpay_order_id,
                amount_paise,
            )

            booking.booking_fee_refunded = True
            db.commit()

            logger.info(
                "refund_booking_fee: booking %d refunded %d paise",
                booking_id,
                amount_paise,
            )
        finally:
            db.close()

    except Exception as exc:
        logger.exception(
            "refund_booking_fee: booking %d attempt %d failed",
            booking_id,
            self.request.retries + 1,
        )
        try:
            self.retry(exc=exc)
        except self.MaxRetriesExceededError:
            # Dead-letter to FailedJobs (BR-CANCEL-008)
            logger.critical(
                "refund_booking_fee: booking %d exhausted all retries — dead-lettering",
                booking_id,
            )
            db = _get_sync_db()
            try:
                db.add(
                    FailedJob(
                        job_name="refund_booking_fee",
                        payload={"booking_id": booking_id},
                        error=str(exc),
                        retry_count=self.request.retries,
                    )
                )
                db.commit()
            finally:
                db.close()


# ── reconciliation_check (BR-PAY-011) ────────────────────────────────


@celery_app.task(name="app.jobs.payment_jobs.reconciliation_check")
def reconciliation_check() -> None:
    """Daily reconciliation: compare Razorpay settlement report vs PaymentEvents.

    BR-PAY-011: Runs at 02:00 IST (20:30 UTC) daily via Celery Beat.
    Mismatches logged to ReconciliationAlerts.

    Full implementation requires Razorpay Settlement API integration
    which will be completed in MOD-018 (Background Jobs).
    """
    from app.models.payment import ReconciliationAlert

    logger.info("reconciliation_check: starting daily reconciliation")

    db = _get_sync_db()
    try:
        # TODO (MOD-018): Fetch Razorpay settlement report for yesterday
        # Compare each settlement entry against PaymentEvents
        # Log mismatches to ReconciliationAlerts

        yesterday = datetime.now(timezone.utc) - timedelta(days=1)
        logger.info(
            "reconciliation_check: checking settlements for %s",
            yesterday.date().isoformat(),
        )

        # Stub: full implementation in MOD-018 when Celery Beat is configured
        logger.info("reconciliation_check: completed (stub)")
    finally:
        db.close()
