"""
Scrape repository — MOD-023A (TASK-V1.1-009)

DB queries for scrape_sources, scrape_fingerprints, scrape_approval_queue.
Used by:
  - Scraping Celery job (get active sources, check fingerprints)
  - Admin portal (approval queue listing, approve/reject)
"""
from datetime import datetime, timezone

from sqlalchemy import select, func, and_, desc
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.scrape import (
    ScrapeApprovalQueue,
    ScrapeFingerprint,
    ScrapeSource,
)


# ── ScrapeSource queries ─────────────────────────────────────────────


async def get_source_by_id(
    db: AsyncSession, source_id: int
) -> ScrapeSource | None:
    """Get a single scrape source by ID."""
    result = await db.execute(
        select(ScrapeSource).where(ScrapeSource.id == source_id)
    )
    return result.scalar_one_or_none()


async def get_active_sources(
    db: AsyncSession,
    *,
    source_type: str | None = None,
    limit: int | None = None,
) -> list[ScrapeSource]:
    """Get all active scrape sources, optionally filtered by source_type."""
    query = select(ScrapeSource).where(ScrapeSource.is_active.is_(True))

    if source_type:
        query = query.where(ScrapeSource.source_type == source_type)

    query = query.order_by(ScrapeSource.make, ScrapeSource.model, ScrapeSource.year)

    if limit:
        query = query.limit(limit)

    result = await db.execute(query)
    return list(result.scalars().all())


async def update_last_scraped(
    db: AsyncSession, source_id: int
) -> None:
    """Update the last_scraped_at timestamp for a source."""
    result = await db.execute(
        select(ScrapeSource).where(ScrapeSource.id == source_id)
    )
    source = result.scalar_one_or_none()
    if source:
        source.last_scraped_at = datetime.now(timezone.utc)
        await db.flush()


# ── ScrapeFingerprint queries ────────────────────────────────────────


async def get_latest_fingerprint(
    db: AsyncSession, source_id: int
) -> ScrapeFingerprint | None:
    """Get the most recent fingerprint for a source."""
    result = await db.execute(
        select(ScrapeFingerprint)
        .where(ScrapeFingerprint.source_id == source_id)
        .order_by(desc(ScrapeFingerprint.scraped_at))
        .limit(1)
    )
    return result.scalar_one_or_none()


async def create_fingerprint(
    db: AsyncSession,
    *,
    source_id: int,
    content_hash: str,
    raw_content: str | None = None,
) -> ScrapeFingerprint:
    """Create a new fingerprint record."""
    fp = ScrapeFingerprint(
        source_id=source_id,
        content_hash=content_hash,
        raw_content=raw_content,
    )
    db.add(fp)
    await db.flush()
    await db.refresh(fp)
    return fp


async def hash_matches_latest(
    db: AsyncSession, source_id: int, content_hash: str
) -> bool:
    """
    Check if content_hash matches the latest fingerprint.
    RULE-V1.1-003: Same hash = skip entirely.
    """
    latest = await get_latest_fingerprint(db, source_id)
    if latest is None:
        return False
    return latest.content_hash == content_hash


# ── ScrapeApprovalQueue queries ──────────────────────────────────────


async def get_queue_items(
    db: AsyncSession,
    *,
    status: str | None = "pending",
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[ScrapeApprovalQueue], int]:
    """
    Get approval queue items with pagination.
    Returns (items, total_count).
    """
    query = select(ScrapeApprovalQueue)
    count_query = select(func.count()).select_from(ScrapeApprovalQueue)

    if status:
        query = query.where(ScrapeApprovalQueue.status == status)
        count_query = count_query.where(ScrapeApprovalQueue.status == status)

    # Total count
    total_result = await db.execute(count_query)
    total = total_result.scalar() or 0

    # Paginated results
    result = await db.execute(
        query.order_by(desc(ScrapeApprovalQueue.created_at))
        .limit(limit)
        .offset(offset)
    )
    items = list(result.scalars().all())

    return items, total


async def get_queue_item_by_id(
    db: AsyncSession, queue_id: int
) -> ScrapeApprovalQueue | None:
    """Get a single queue item by ID."""
    result = await db.execute(
        select(ScrapeApprovalQueue).where(ScrapeApprovalQueue.id == queue_id)
    )
    return result.scalar_one_or_none()


async def get_pending_count(db: AsyncSession) -> int:
    """Count pending approval queue items."""
    result = await db.execute(
        select(func.count())
        .select_from(ScrapeApprovalQueue)
        .where(ScrapeApprovalQueue.status == "pending")
    )
    return result.scalar() or 0


async def check_duplicate_queue_item(
    db: AsyncSession,
    source_id: int,
    fingerprint_id: int,
) -> bool:
    """Check if a queue item already exists for this source + fingerprint."""
    result = await db.execute(
        select(func.count())
        .select_from(ScrapeApprovalQueue)
        .where(
            and_(
                ScrapeApprovalQueue.source_id == source_id,
                ScrapeApprovalQueue.fingerprint_id == fingerprint_id,
                ScrapeApprovalQueue.status == "pending",
            )
        )
    )
    return (result.scalar() or 0) > 0
