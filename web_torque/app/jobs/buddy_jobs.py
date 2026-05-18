"""Buddy check-in background jobs — MOD-028 (SPECS §19.6).

`run_monthly_buddy_checkins` opens a monthly buddy conversation for every
opted-in customer and sends the opener as a pre-approved WhatsApp template
(the proactive 24-hour window is closed). The conversation itself runs
free-form once the customer replies — see `app.services.buddy_service`.
"""
from __future__ import annotations

import asyncio
import logging

from sqlalchemy import select

from app.config import settings
from app.core.database import async_session_factory
from app.integrations import whatsapp
from app.jobs.celery_app import celery_app
from app.models.whatsapp import WhatsAppConversation
from app.repositories import vehicle_repo
from app.services import buddy_service

logger = logging.getLogger(__name__)


@celery_app.task(
    name="app.jobs.buddy_jobs.run_monthly_buddy_checkins",
    bind=True,
    max_retries=2,
    default_retry_delay=300,
)
def run_monthly_buddy_checkins(self) -> dict:
    """Open a monthly buddy check-in for every opted-in customer."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(_run_all_checkins())
    except Exception as exc:
        logger.error("run_monthly_buddy_checkins failed: %s", exc)
        raise self.retry(exc=exc)
    finally:
        loop.close()


async def run_checkins(db, *, send_template=whatsapp.send_template) -> dict:
    """Start a buddy check-in for every eligible opted-in customer.

    A customer is eligible when they have opted in to WhatsApp, own a vehicle,
    and have no buddy conversation already open. The opener is always sent as a
    pre-approved template. `send_template` is injected for testability.
    """
    opted_in = list(
        (
            await db.execute(
                select(WhatsAppConversation).where(
                    WhatsAppConversation.opted_in.is_(True)
                )
            )
        ).scalars().all()
    )
    started = 0
    for conversation in opted_in:
        vehicles = await vehicle_repo.get_customer_vehicles(
            db, conversation.customer_id
        )
        if not vehicles:
            continue
        vehicle = vehicles[0]
        buddy = await buddy_service.start_checkin(
            db, conversation.customer_id, vehicle.id
        )
        if buddy is None:
            continue  # one open buddy conversation per customer (AC4)
        label = f"{vehicle.make} {vehicle.model_name} {vehicle.year}"
        try:
            await send_template(
                conversation.wa_phone, settings.WHATSAPP_BUDDY_TEMPLATE, [label]
            )
            started += 1
        except Exception as exc:  # a send hiccup must not abort the run
            logger.warning("Failed to send buddy opener template: %s", exc)
    logger.info("Monthly buddy check-ins started: %d", started)
    return {"started": started}


async def _run_all_checkins() -> dict:
    async with async_session_factory() as db:
        result = await run_checkins(db)
        await db.commit()
    return result
