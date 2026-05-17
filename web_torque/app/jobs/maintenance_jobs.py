"""Maintenance background jobs — MOD-026 (ARCH-021).

Precomputes proactive maintenance insights into `maintenance_insights`:
  - precompute_maintenance_insights: scheduled, every vehicle
  - regenerate_vehicle_insights:    triggered, a single vehicle (new odometer)
  - email_maintenance_summaries:    scheduled, a weekly per-customer digest

The precompute jobs are idempotent — a re-run replaces a vehicle's rows
without duplication.
"""
from __future__ import annotations

import asyncio
import logging

from sqlalchemy import select

from app.core.database import async_session_factory
from app.jobs.celery_app import celery_app
from app.maintenance import insight_service
from app.models.user import User
from app.models.vehicle import Vehicle
from app.repositories import insight_repo, vehicle_repo

logger = logging.getLogger(__name__)

# Insight statuses worth surfacing in the email digest — actionable `due`/
# `due_soon` work and the anti-upsell `not_needed` reassurances.
_KEY_STATUSES = ("due", "due_soon", "not_needed")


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


# ── Email summary ────────────────────────────────────────────────────


def compose_summary(
    customer_name: str, panels: list[tuple[str, list]]
) -> tuple[str, str] | None:
    """Compose a customer's maintenance digest email — pure, DB-free.

    `panels` is a list of (vehicle_label, insights). Only *key* insights —
    `due`, `due_soon`, `not_needed` — are surfaced. Returns `(subject, body)`,
    or `None` when the customer has nothing key to report.
    """
    lines: list[str] = []
    for vehicle_label, insights in panels:
        key = [i for i in insights if i.status in _KEY_STATUSES]
        if not key:
            continue
        lines.append(f"\n{vehicle_label}:")
        for i in key:
            lines.append(f"  - [{i.status}] {i.task_label}: {i.recommendation}")
    if not lines:
        return None
    subject = "Your Torqe vehicle maintenance summary"
    body = (
        f"Hi {customer_name},\n\n"
        "Here's a summary of what your vehicles need — and what they don't:\n"
        + "\n".join(lines)
        + "\n\nOpen the Torqe app for the full maintenance panel."
    )
    return subject, body


@celery_app.task(
    name="app.jobs.maintenance_jobs.email_maintenance_summaries",
    bind=True,
    max_retries=2,
    default_retry_delay=300,
)
def email_maintenance_summaries(self) -> dict:
    """Email every customer a weekly digest of their key maintenance insights."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(_email_all_summaries())
    except Exception as exc:
        logger.error("email_maintenance_summaries failed: %s", exc)
        raise self.retry(exc=exc)
    finally:
        loop.close()


async def collect_summaries(db) -> list[tuple[str, str, str]]:
    """Build the maintenance-summary digests for every customer who has one.

    Returns a list of `(email, subject, body)`. Pure read over precomputed
    insights — no email side effects, so it is straightforward to test.
    """
    customers = list(
        (
            await db.execute(select(User).where(User.role == "customer"))
        ).scalars().all()
    )
    digests: list[tuple[str, str, str]] = []
    for customer in customers:
        vehicles = await vehicle_repo.get_customer_vehicles(db, customer.id)
        if not vehicles:
            continue
        insights = await insight_repo.list_for_vehicles(
            db, [v.id for v in vehicles]
        )
        by_vehicle: dict[int, list] = {}
        for ins in insights:
            by_vehicle.setdefault(ins.vehicle_id, []).append(ins)
        panels = [
            (f"{v.make} {v.model_name} {v.year}", by_vehicle.get(v.id, []))
            for v in vehicles
        ]
        summary = compose_summary(customer.name, panels)
        if summary is None:
            continue
        subject, body = summary
        digests.append((customer.email, subject, body))
    return digests


async def _email_all_summaries() -> dict:
    async with async_session_factory() as db:
        digests = await collect_summaries(db)

    sent = 0
    for email, subject, body in digests:
        try:
            from app.jobs.notification_jobs import send_email_task

            send_email_task.delay(email, subject, body)
            sent += 1
        except Exception as exc:  # a broker hiccup must not abort the run
            logger.warning("Failed to enqueue maintenance summary email: %s", exc)
    logger.info("Maintenance summary emails enqueued: %d", sent)
    return {"emails": sent}
