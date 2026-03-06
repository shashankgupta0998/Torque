"""
Notification service — MOD-014, SPECS §8.2, §8.3.

Central dispatch for all notification channels:
  - In-app (DB via notification_repo)
  - Email  (Celery task: send_email_task.delay)
  - SMS    (Celery task: send_sms_task.delay)

ARCH-019: SMS tasks receive encrypted_phone (ciphertext), never plain phone.
HDQ-021: Dedup check for booking-scoped notification events.
"""

from __future__ import annotations

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.notification import Notification
from app.repositories import notification_repo

logger = logging.getLogger(__name__)


async def dispatch(
    db: AsyncSession,
    *,
    user_id: int,
    event_type: str,
    title: str,
    body: str,
    booking_id: int | None = None,
    send_email: bool = False,
    send_sms: bool = False,
    email_address: str | None = None,
    encrypted_phone: str | None = None,
) -> Notification:
    """Create an in-app notification and optionally dispatch email/SMS via Celery.

    Args:
        db:              Async DB session (caller manages transaction).
        user_id:         Recipient user ID.
        event_type:      Notification event type (e.g. 'booking_created').
        title:           Notification title / subject line.
        body:            Notification body text.
        booking_id:      Optional booking ID (enables dedup via HDQ-021).
        send_email:      If True, dispatch email via Celery.
        send_sms:        If True, dispatch SMS via Celery.
        email_address:   Recipient email (required if send_email=True).
        encrypted_phone: AES-256 encrypted phone ciphertext (required if send_sms=True).
                         ARCH-019: Never pass plain phone — always ciphertext.

    Returns:
        The created Notification row.
    """
    # ── Dedup check for booking-scoped events (HDQ-021) ──────────────
    if booking_id is not None:
        already_sent = await notification_repo.exists_for_booking_event(
            db, user_id, event_type, booking_id
        )
        if already_sent:
            logger.info(
                "notification dedup: user_id=%d event=%s booking_id=%d already exists — skipping",
                user_id,
                event_type,
                booking_id,
            )
            # Return existing notification via repo (ARCH-004)
            existing = await notification_repo.get_by_user_event_booking(
                db, user_id, event_type, booking_id
            )
            if existing is not None:
                return existing

    # ── Create in-app notification ───────────────────────────────────
    notification = await notification_repo.create(
        db,
        user_id=user_id,
        event_type=event_type,
        title=title,
        body=body,
        booking_id=booking_id,
    )

    # ── Dispatch email via Celery (fire-and-forget) ──────────────────
    if send_email and email_address:
        try:
            from app.jobs.notification_jobs import send_email_task

            send_email_task.delay(email_address, title, body)
        except Exception:
            logger.exception(
                "Failed to enqueue email task for user_id=%d event=%s",
                user_id,
                event_type,
            )

    # ── Dispatch SMS via Celery (fire-and-forget) ────────────────────
    # ARCH-019: encrypted_phone is AES-256 ciphertext — never plain phone
    if send_sms and encrypted_phone:
        try:
            from app.jobs.notification_jobs import send_sms_task

            send_sms_task.delay(encrypted_phone, body)
        except Exception:
            logger.exception(
                "Failed to enqueue SMS task for user_id=%d event=%s",
                user_id,
                event_type,
            )

    return notification
