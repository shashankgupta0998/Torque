"""
Booking lifecycle background jobs — Celery tasks (MOD-018).

- expire_pending_bookings:  Auto-cancel pending bookings older than 24h (BR-BOOK-007)
- expire_updated_quotes:    Expire pending updated quotes past 24h (BR-UPDQ-007)
- expire_quote_requests:    Expire quote requests past 48h (BR-CREQ-003)

ARCH-015: All Celery tasks must be fully idempotent.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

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


# ── expire_pending_bookings (BR-BOOK-007) ─────────────────────────────


@celery_app.task(
    bind=True,
    name="app.jobs.booking_jobs.expire_pending_bookings",
)
def expire_pending_bookings(self) -> None:
    """Auto-cancel pending bookings older than 24 hours.

    BR-BOOK-007: Runs every 15 min via Celery Beat.
    ARCH-015: Idempotent — already-cancelled bookings are skipped by
              state machine terminal check. SELECT FOR UPDATE SKIP LOCKED
              prevents duplicate processing by concurrent workers.
    """
    from sqlalchemy import select

    from app.models.booking import Booking
    from app.services.booking_state_machine import transition_sync

    logger.info("expire_pending_bookings: starting")
    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)

    db = _get_sync_db()
    try:
        bookings = (
            db.execute(
                select(Booking)
                .where(Booking.status == "pending", Booking.created_at < cutoff)
                .with_for_update(skip_locked=True)
            )
            .scalars()
            .all()
        )

        cancelled_count = 0
        for booking in bookings:
            # Re-check status after acquiring lock (idempotent guard)
            if booking.status != "pending":
                continue

            transition_sync(
                booking,
                "cancelled",
                "system",
                None,
                db,
                note="Auto-cancelled: 24h timeout",
            )

            # BR-CANCEL-005: system auto-cancel -> full refund, NO strike
            from app.jobs.payment_jobs import refund_booking_fee

            refund_booking_fee.delay(booking.id)
            cancelled_count += 1

        db.commit()
        logger.info(
            "expire_pending_bookings: cancelled %d bookings", cancelled_count
        )
    except Exception:
        db.rollback()
        logger.exception("expire_pending_bookings: failed")
        raise
    finally:
        db.close()


# ── expire_updated_quotes (BR-UPDQ-007) ──────────────────────────────


@celery_app.task(
    bind=True,
    name="app.jobs.booking_jobs.expire_updated_quotes",
)
def expire_updated_quotes(self) -> None:
    """Expire pending updated quotes past their 24h window.

    BR-UPDQ-007: Runs every 15 min via Celery Beat.
    For each expired quote: set status='expired', then transition
    the associated booking back to 'in_progress'.
    ARCH-015: Idempotent — already-expired quotes are skipped via status check.
    """
    from sqlalchemy import select

    from app.models.booking import Booking
    from app.models.quote import UpdatedQuote
    from app.services.booking_state_machine import transition_sync

    logger.info("expire_updated_quotes: starting")
    now = datetime.now(timezone.utc)

    db = _get_sync_db()
    try:
        quotes = (
            db.execute(
                select(UpdatedQuote)
                .where(
                    UpdatedQuote.status == "pending",
                    UpdatedQuote.expires_at < now,
                )
                .with_for_update(skip_locked=True)
            )
            .scalars()
            .all()
        )

        expired_count = 0
        for quote in quotes:
            # Idempotent guard: re-check after lock
            if quote.status != "pending":
                continue

            quote.status = "expired"

            # Load the associated booking and transition back to in_progress
            booking = db.get(Booking, quote.booking_id)
            if booking is not None:
                transition_sync(
                    booking,
                    "in_progress",
                    "system",
                    None,
                    db,
                    note="Updated quote expired",
                )

            expired_count += 1

        db.commit()
        logger.info(
            "expire_updated_quotes: expired %d quotes", expired_count
        )
    except Exception:
        db.rollback()
        logger.exception("expire_updated_quotes: failed")
        raise
    finally:
        db.close()


# ── expire_quote_requests (BR-CREQ-003) ──────────────────────────────


@celery_app.task(
    bind=True,
    name="app.jobs.booking_jobs.expire_quote_requests",
)
def expire_quote_requests(self) -> None:
    """Expire quote requests past their 48h window.

    BR-CREQ-003: Runs every 30 min via Celery Beat.
    For each expired quote request: set status='expired'.
    ARCH-015: Idempotent — already-expired requests are skipped via status check.
    """
    from sqlalchemy import select

    from app.models.quote import QuoteRequest

    logger.info("expire_quote_requests: starting")
    now = datetime.now(timezone.utc)

    db = _get_sync_db()
    try:
        requests = (
            db.execute(
                select(QuoteRequest)
                .where(
                    QuoteRequest.status.in_(["pending", "quote_sent"]),
                    QuoteRequest.expires_at < now,
                )
                .with_for_update(skip_locked=True)
            )
            .scalars()
            .all()
        )

        expired_count = 0
        for qr in requests:
            # Idempotent guard: re-check after lock
            if qr.status not in ("pending", "quote_sent"):
                continue

            qr.status = "expired"
            expired_count += 1

        db.commit()
        logger.info(
            "expire_quote_requests: expired %d requests", expired_count
        )
    except Exception:
        db.rollback()
        logger.exception("expire_quote_requests: failed")
        raise
    finally:
        db.close()


# ── pickup_reminder_driver (BR-BOOK-010) ────────────────────────────


@celery_app.task(
    bind=True,
    name="app.jobs.booking_jobs.pickup_reminder_driver",
)
def pickup_reminder_driver(self) -> None:
    """Send pickup reminders to drivers for bookings arriving within 1 hour.

    Runs every 5 min via Celery Beat.
    ARCH-015: Idempotent — only targets bookings in 'confirmed' status
    where pickup_time is within the next 60 minutes and no reminder
    has been sent yet (driver_reminder_sent flag).
    ARCH-019: SMS tasks receive encrypted_phone ciphertext.
    """
    from sqlalchemy import select

    from app.models.booking import Booking

    logger.info("pickup_reminder_driver: starting")
    now = datetime.now(timezone.utc)
    reminder_window = now + timedelta(hours=1)

    db = _get_sync_db()
    try:
        bookings = (
            db.execute(
                select(Booking)
                .where(
                    Booking.status == "confirmed",
                    Booking.pickup_time.isnot(None),
                    Booking.pickup_time >= now,
                    Booking.pickup_time <= reminder_window,
                    Booking.driver_reminder_sent == False,  # noqa: E712
                )
                .with_for_update(skip_locked=True)
            )
            .scalars()
            .all()
        )

        reminded_count = 0
        for booking in bookings:
            # Idempotent guard: re-check after lock
            if booking.driver_reminder_sent or booking.status != "confirmed":
                continue

            booking.driver_reminder_sent = True

            # Dispatch SMS reminder to assigned driver
            if booking.driver_id is not None:
                from app.jobs.notification_jobs import send_sms_task

                send_sms_task.delay(
                    booking.driver_id,
                    f"Reminder: Pickup for booking #{booking.id} is scheduled soon. "
                    f"Please be ready.",
                )

            reminded_count += 1

        db.commit()
        logger.info(
            "pickup_reminder_driver: sent %d reminders", reminded_count
        )
    except Exception:
        db.rollback()
        logger.exception("pickup_reminder_driver: failed")
        raise
    finally:
        db.close()
