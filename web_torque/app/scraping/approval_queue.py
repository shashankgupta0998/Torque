"""
Approval queue service — MOD-023A (TASK-V1.1-009)

Manages the admin approval workflow for scraped vehicle data.
- Creates queue items from scrape diffs
- Handles approve/reject operations
- On approval, delegates to document_merger for atomic merge

RULE-V1.1-008: Pending data never reaches the agent.
"""
import logging
from datetime import datetime, timezone

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.scrape import ScrapeApprovalQueue, ScrapeFingerprint
from app.models.vehicle_document import VehicleDocument

logger = logging.getLogger(__name__)


async def create_queue_item(
    db: AsyncSession,
    *,
    vehicle_document_id: int | None,
    source_id: int,
    fingerprint_id: int,
    diff_data: dict,
    full_data: dict,
) -> ScrapeApprovalQueue:
    """
    Create a new approval queue item for admin review.

    Args:
        vehicle_document_id: FK to existing doc (None for new docs)
        source_id: FK to scrape_sources
        fingerprint_id: FK to scrape_fingerprints
        diff_data: Structured diff (only changed fields)
        full_data: Complete scraped data
    """
    item = ScrapeApprovalQueue(
        vehicle_document_id=vehicle_document_id,
        source_id=source_id,
        fingerprint_id=fingerprint_id,
        diff_data=diff_data,
        full_data=full_data,
        status="pending",
    )
    db.add(item)
    await db.flush()
    await db.refresh(item)
    logger.info(
        "Created approval queue item #%d for source #%d (doc: %s)",
        item.id, source_id, vehicle_document_id or "NEW",
    )
    return item


async def get_pending_count(db: AsyncSession) -> int:
    """Count pending items in the approval queue."""
    result = await db.execute(
        select(func.count()).select_from(ScrapeApprovalQueue).where(
            ScrapeApprovalQueue.status == "pending"
        )
    )
    return result.scalar() or 0


async def get_pending_items(
    db: AsyncSession,
    *,
    limit: int = 50,
    offset: int = 0,
) -> list[ScrapeApprovalQueue]:
    """Get pending approval queue items with pagination."""
    result = await db.execute(
        select(ScrapeApprovalQueue)
        .where(ScrapeApprovalQueue.status == "pending")
        .order_by(ScrapeApprovalQueue.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(result.scalars().all())


async def get_queue_item(
    db: AsyncSession, queue_id: int
) -> ScrapeApprovalQueue | None:
    """Get a single queue item by ID."""
    result = await db.execute(
        select(ScrapeApprovalQueue).where(ScrapeApprovalQueue.id == queue_id)
    )
    return result.scalar_one_or_none()


async def reject_item(
    db: AsyncSession,
    queue_id: int,
    *,
    admin_id: int,
    admin_notes: str | None = None,
) -> ScrapeApprovalQueue | None:
    """
    Reject a queue item.
    Fingerprint is retained (so same content won't be re-queued).
    """
    item = await get_queue_item(db, queue_id)
    if item is None or item.status != "pending":
        return None

    item.status = "rejected"
    item.reviewed_by = admin_id
    item.reviewed_at = datetime.now(timezone.utc)
    item.admin_notes = admin_notes

    await db.flush()
    await db.refresh(item)
    logger.info("Rejected queue item #%d by admin #%d", queue_id, admin_id)
    return item
