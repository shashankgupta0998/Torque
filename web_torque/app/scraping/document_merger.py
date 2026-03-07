"""
Document merger — MOD-023A (TASK-V1.1-009)

Atomically merges approved scraped data into vehicle_documents.
- For existing docs: updates content with approved changes, bumps version
- For new docs: creates new vehicle_documents row with status='active'

Called by admin approve action. Runs in same DB transaction.
"""
import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.scrape import ScrapeApprovalQueue
from app.models.vehicle_document import VehicleDocument

logger = logging.getLogger(__name__)


async def merge_approved_item(
    db: AsyncSession,
    queue_item: ScrapeApprovalQueue,
    *,
    admin_id: int,
    edited_data: dict | None = None,
) -> VehicleDocument:
    """
    Merge an approved queue item into vehicle_documents.

    Args:
        queue_item: The approved queue item
        admin_id: Admin who approved
        edited_data: If admin edited inline before approving, this is the
                     modified data. If None, uses queue_item.full_data.

    Returns:
        The created or updated VehicleDocument.
    """
    final_data = edited_data if edited_data is not None else queue_item.full_data

    # Extract vehicle identity from the scraped data
    make = final_data.get("make", "")
    model = final_data.get("model", "")
    year = final_data.get("year")

    if queue_item.vehicle_document_id:
        # ── UPDATE existing document ─────────────────────────────────
        doc = await _get_document(db, queue_item.vehicle_document_id)
        if doc is None:
            logger.error(
                "Vehicle document #%d not found for merge",
                queue_item.vehicle_document_id,
            )
            raise ValueError(
                f"VehicleDocument #{queue_item.vehicle_document_id} not found"
            )

        # Merge content: new data overwrites existing fields
        merged_content = {**doc.content, **final_data}
        doc.content = merged_content
        doc.version = doc.version + 1
        doc.updated_at = datetime.now(timezone.utc)

        await db.flush()
        await db.refresh(doc)
        logger.info(
            "Updated vehicle document #%d (v%d) for %s %s %s",
            doc.id, doc.version, make, model, year,
        )
    else:
        # ── CREATE new document ──────────────────────────────────────
        doc_type = "type_b" if year is None else "type_a"
        doc = VehicleDocument(
            make=make,
            model=model,
            year=year,
            fuel_type=final_data.get("fuel_type"),
            doc_type=doc_type,
            content=final_data,
            status="active",
        )
        db.add(doc)
        await db.flush()
        await db.refresh(doc)

        # Link queue item to new doc
        queue_item.vehicle_document_id = doc.id

        logger.info(
            "Created new vehicle document #%d (%s) for %s %s %s",
            doc.id, doc_type, make, model, year,
        )

    # ── Mark queue item as approved ──────────────────────────────────
    queue_item.status = "approved"
    queue_item.reviewed_by = admin_id
    queue_item.reviewed_at = datetime.now(timezone.utc)

    # Update full_data if admin edited it
    if edited_data is not None:
        queue_item.full_data = edited_data

    await db.flush()
    await db.refresh(queue_item)

    return doc


async def _get_document(
    db: AsyncSession, doc_id: int
) -> VehicleDocument | None:
    """Get vehicle document by ID."""
    result = await db.execute(
        select(VehicleDocument).where(VehicleDocument.id == doc_id)
    )
    return result.scalar_one_or_none()
