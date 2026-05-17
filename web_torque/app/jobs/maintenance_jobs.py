"""Maintenance background jobs — MOD-026 (ARCH-021).

Precomputes proactive maintenance insights into `maintenance_insights`:
  - precompute_maintenance_insights: scheduled, every vehicle
  - regenerate_vehicle_insights:    triggered, a single vehicle (new odometer)

Both are idempotent — a re-run replaces a vehicle's rows without duplication.
"""
from __future__ import annotations

import asyncio
import logging

from sqlalchemy import select

from app.core.database import async_session_factory
from app.jobs.celery_app import celery_app
from app.maintenance import insight_service
from app.models.vehicle import Vehicle

logger = logging.getLogger(__name__)


@celery_app.task(
    name="app.jobs.maintenance_jobs.precompute_maintenance_insights",
    bind=True,
    max_retries=2,
    default_retry_delay=60,
)
def precompute_maintenance_insights(self) -> dict:
    """Recompute maintenance insights for every vehicle."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(_recompute_all())
    except Exception as exc:
        logger.error("precompute_maintenance_insights failed: %s", exc)
        raise self.retry(exc=exc)
    finally:
        loop.close()


@celery_app.task(
    name="app.jobs.maintenance_jobs.regenerate_vehicle_insights",
    bind=True,
    max_retries=2,
    default_retry_delay=30,
)
def regenerate_vehicle_insights(self, vehicle_id: int) -> dict:
    """Recompute maintenance insights for a single vehicle (e.g. after a new
    odometer reading)."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(_recompute_one(vehicle_id))
    except Exception as exc:
        logger.error(
            "regenerate_vehicle_insights failed for vehicle %s: %s",
            vehicle_id, exc,
        )
        raise self.retry(exc=exc)
    finally:
        loop.close()


async def _recompute_all() -> dict:
    async with async_session_factory() as db:
        vehicle_ids = list(
            (await db.execute(select(Vehicle.id))).scalars().all()
        )
        total_rows = 0
        for vehicle_id in vehicle_ids:
            total_rows += await insight_service.recompute_vehicle(vehicle_id, db)
        await db.commit()
    logger.info(
        "Precomputed insights: %d vehicles, %d rows",
        len(vehicle_ids), total_rows,
    )
    return {"vehicles": len(vehicle_ids), "rows": total_rows}


async def _recompute_one(vehicle_id: int) -> dict:
    async with async_session_factory() as db:
        rows = await insight_service.recompute_vehicle(vehicle_id, db)
        await db.commit()
    return {"vehicle_id": vehicle_id, "rows": rows}
