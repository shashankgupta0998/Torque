"""
Scraping Celery jobs — MOD-023A (TASK-V1.1-010)

scrape_vehicle_documents: Weekly job that scrapes all active sources,
computes SHA-256 fingerprints, diffs against existing documents,
and queues changes for admin approval.

Schedule: Monday 12:00 AM IST (Sunday 18:30 UTC) — set in celery_app.py.
RULE-V1.1-007: Never manually triggered — schedule only.
"""
import asyncio
import logging

from celery import shared_task
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.scrape import ScrapeSource
from app.models.vehicle_document import VehicleDocument
from app.repositories import scrape_repo, vehicle_doc_repo
from app.scraping import diff_engine
from app.scraping.approval_queue import create_queue_item, get_pending_count
from app.scraping.scraper_registry import get_scraper

logger = logging.getLogger(__name__)


@shared_task(name="app.jobs.scrape_jobs.scrape_vehicle_documents")
def scrape_vehicle_documents() -> dict:
    """
    Weekly vehicle document scraping job.

    For each active source:
      1. Fetch page content
      2. Compute SHA-256 hash
      3. Compare against latest fingerprint (RULE-V1.1-003)
      4. If same hash → skip
      5. If different → compute diff → queue for admin review
      6. After all scrapes → notify admins if new queue items exist

    Returns summary dict with counts.
    """
    return asyncio.run(_scrape_all())


async def _scrape_all() -> dict:
    """Async implementation of the scraping pipeline."""
    from app.core.database import async_session_factory

    stats = {
        "sources_processed": 0,
        "skipped_same_hash": 0,
        "queued_for_review": 0,
        "fetch_failures": 0,
        "errors": 0,
    }

    async with async_session_factory() as db:
        # Get all active sources
        sources = await scrape_repo.get_active_sources(db)
        logger.info("Starting scrape job: %d active sources", len(sources))

        # Process sources with concurrency limit
        max_concurrent = getattr(settings, "SCRAPING_MAX_CONCURRENT", 5)
        semaphore = asyncio.Semaphore(max_concurrent)

        async def process_source(source: ScrapeSource) -> None:
            async with semaphore:
                await _process_single_source(db, source, stats)

        # Run all scrapes concurrently (within semaphore limit)
        tasks = [process_source(s) for s in sources]
        await asyncio.gather(*tasks, return_exceptions=True)

        # Commit all changes
        await db.commit()

        # Check if new items were queued → notify admins
        pending = await get_pending_count(db)
        if stats["queued_for_review"] > 0:
            await _notify_admins(db, stats["queued_for_review"])
            await db.commit()

    logger.info("Scrape job complete: %s", stats)
    return stats


async def _process_single_source(
    db: AsyncSession,
    source: ScrapeSource,
    stats: dict,
) -> None:
    """Process a single scrape source."""
    stats["sources_processed"] += 1

    try:
        # Get the right scraper
        scraper = get_scraper(source.source_type)

        # Fetch + parse + hash
        data, content_hash = await scraper.scrape(
            source.url, source.make, source.model, source.year
        )

        if data is None or content_hash is None:
            stats["fetch_failures"] += 1
            return

        # Check fingerprint — same hash = skip (RULE-V1.1-003)
        if await scrape_repo.hash_matches_latest(db, source.id, content_hash):
            stats["skipped_same_hash"] += 1
            return

        # Create new fingerprint
        fingerprint = await scrape_repo.create_fingerprint(
            db,
            source_id=source.id,
            content_hash=content_hash,
        )

        # Update last_scraped_at
        await scrape_repo.update_last_scraped(db, source.id)

        # Find existing vehicle document (if any)
        existing_doc = await vehicle_doc_repo.find_by_identity(
            db, source.make, source.model, source.year, source.fuel_type
        )

        # Compute diff
        existing_content = existing_doc.content if existing_doc else None
        diff = diff_engine.compute_diff(existing_content, data)

        if not diff_engine.has_changes(diff):
            stats["skipped_same_hash"] += 1
            return

        # Check for duplicate queue item
        is_dup = await scrape_repo.check_duplicate_queue_item(
            db, source.id, fingerprint.id
        )
        if is_dup:
            return

        # Queue for admin review
        await create_queue_item(
            db,
            vehicle_document_id=existing_doc.id if existing_doc else None,
            source_id=source.id,
            fingerprint_id=fingerprint.id,
            diff_data=diff,
            full_data=data,
        )
        stats["queued_for_review"] += 1

    except Exception as e:
        stats["errors"] += 1
        logger.error(
            "Error processing source #%d (%s %s %s): %s",
            source.id, source.make, source.model, source.year, str(e),
        )


async def _notify_admins(db: AsyncSession, new_items: int) -> None:
    """
    Create in-app notifications for all admin users about new queue items.
    Uses existing notification_service pattern.
    """
    from app.models.notification import Notification
    from app.models.user import User

    try:
        result = await db.execute(
            select(User.id).where(User.role == "admin", User.status == "active")
        )
        admin_ids = [row[0] for row in result.fetchall()]

        for admin_id in admin_ids:
            notif = Notification(
                user_id=admin_id,
                type="scrape_queue_update",
                title="Vehicle Data Review",
                message=f"{new_items} new vehicle data update(s) are ready for review.",
                data={"pending_count": new_items},
            )
            db.add(notif)

        await db.flush()
        logger.info("Notified %d admins about %d new queue items", len(admin_ids), new_items)
    except Exception as e:
        logger.warning("Failed to notify admins: %s", str(e))
