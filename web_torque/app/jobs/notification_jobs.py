"""
Notification dispatch background jobs — Celery tasks (MOD-018).

- send_email_task:  Event-triggered email dispatch with 3 retries (5m, 15m, 60m)
- send_sms_task:    Event-triggered SMS dispatch with encrypted phone (ARCH-019)

ARCH-015: All Celery tasks must be fully idempotent.
ARCH-019: SMS task receives encrypted_phone (ciphertext) — never plain phone
          in queue payload or logs.
"""

from __future__ import annotations

import logging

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


# ── send_email_task ───────────────────────────────────────────────────


@celery_app.task(
    bind=True,
    max_retries=3,
    default_retry_delay=300,  # 5 min base; retries: 5m, 15m, 60m
    name="app.jobs.notification_jobs.send_email_task",
)
def send_email_task(
    self,
    email_address: str,
    subject: str,
    body: str,
) -> None:
    """Send an email notification.

    Event-triggered, 3 retries with escalating delays (5m, 15m, 60m).
    Dead-letters to FailedJobs on exhaustion.

    Stub implementation: logs the email. Actual integration with
    SendGrid/Resend deferred to full notification module.
    """
    from app.models.admin import FailedJob

    try:
        # Stub: log the email (actual provider integration deferred)
        logger.info(
            "send_email_task: sending email to=%s subject='%s'",
            email_address,
            subject,
        )

        # TODO (MOD-014): Replace with actual SendGrid/Resend integration
        # sendgrid_client.send(to=email_address, subject=subject, body=body)

        logger.info(
            "send_email_task: email sent successfully to=%s",
            email_address,
        )

    except Exception as exc:
        logger.exception(
            "send_email_task: attempt %d failed for email=%s",
            self.request.retries + 1,
            email_address,
        )
        try:
            # Escalating retry delays: 5m (300s), 15m (900s), 60m (3600s)
            retry_delays = [300, 900, 3600]
            countdown = retry_delays[min(self.request.retries, len(retry_delays) - 1)]
            self.retry(exc=exc, countdown=countdown)
        except self.MaxRetriesExceededError:
            # Dead-letter to FailedJobs
            logger.critical(
                "send_email_task: exhausted all retries for email=%s — dead-lettering",
                email_address,
            )
            db = _get_sync_db()
            try:
                db.add(
                    FailedJob(
                        job_name="send_email_task",
                        payload={
                            "email_address": email_address,
                            "subject": subject,
                        },
                        error=str(exc),
                        retry_count=self.request.retries,
                    )
                )
                db.commit()
            finally:
                db.close()


# ── send_sms_task (ARCH-019) ─────────────────────────────────────────


@celery_app.task(
    bind=True,
    max_retries=3,
    default_retry_delay=300,  # 5 min base; retries: 5m, 15m, 60m
    name="app.jobs.notification_jobs.send_sms_task",
)
def send_sms_task(
    self,
    encrypted_phone: str,
    message: str,
) -> None:
    """Send an SMS notification.

    ARCH-019: Phone number passed as AES-256 ciphertext (base64 string).
    Decrypted ONLY inside this task at dispatch time.
    NEVER log or store the decrypted phone number.

    Event-triggered, 3 retries with escalating delays (5m, 15m, 60m).
    Dead-letters to FailedJobs on exhaustion.
    """
    from cryptography.fernet import Fernet

    from app.config import settings
    from app.models.admin import FailedJob

    try:
        # ARCH-019: Decrypt phone ONLY inside the task
        fernet = Fernet(settings.ENCRYPTION_KEY.encode())
        plain_phone = fernet.decrypt(encrypted_phone.encode()).decode()

        # Stub: log that SMS is being sent (NEVER log the decrypted phone)
        logger.info(
            "send_sms_task: sending SMS (phone decrypted successfully, message_len=%d)",
            len(message),
        )

        # TODO (MOD-014): Replace with actual MSG91 integration
        # msg91_client.send(to=plain_phone, message=message)

        logger.info("send_sms_task: SMS sent successfully")

    except Exception as exc:
        # NEVER log the decrypted phone number in error messages
        logger.exception(
            "send_sms_task: attempt %d failed",
            self.request.retries + 1,
        )
        try:
            # Escalating retry delays: 5m (300s), 15m (900s), 60m (3600s)
            retry_delays = [300, 900, 3600]
            countdown = retry_delays[min(self.request.retries, len(retry_delays) - 1)]
            self.retry(exc=exc, countdown=countdown)
        except self.MaxRetriesExceededError:
            # Dead-letter to FailedJobs
            # ARCH-019: phone intentionally excluded from dead-letter payload
            logger.critical(
                "send_sms_task: exhausted all retries — dead-lettering"
            )
            db = _get_sync_db()
            try:
                db.add(
                    FailedJob(
                        job_name="send_sms_task",
                        payload={
                            "message_preview": message[:50],
                            # phone intentionally excluded (ARCH-019)
                        },
                        error=str(exc),
                        retry_count=self.request.retries,
                    )
                )
                db.commit()
            finally:
                db.close()
