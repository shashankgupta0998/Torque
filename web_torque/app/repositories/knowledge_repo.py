"""Knowledge curation repository — MOD-029 (ARCH-004, ARCH-028)."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.knowledge import (
    ExpertCurationLog,
    KnowledgeItem,
    KnowledgeSource,
)


async def add_pending_item(
    db: AsyncSession,
    *,
    source_id: int,
    content: str,
    claim_type: str,
    trust_tier: str,
    classifier_flags: list,
    make: str | None = None,
    model: str | None = None,
    year: int | None = None,
) -> KnowledgeItem:
    """Ingest a scraped item as `pending` with its classifier proposals."""
    item = KnowledgeItem(
        source_id=source_id,
        content=content,
        claim_type=claim_type,
        trust_tier=trust_tier,
        classifier_flags=classifier_flags,
        make=make,
        model=model,
        year=year,
        ingestion_status="pending",
    )
    db.add(item)
    await db.flush()
    return item


async def get_item(db: AsyncSession, item_id: int) -> KnowledgeItem | None:
    return await db.get(KnowledgeItem, item_id)


async def list_pending(db: AsyncSession) -> list[KnowledgeItem]:
    """The expert curation queue — items awaiting review, oldest first."""
    result = await db.execute(
        select(KnowledgeItem)
        .where(KnowledgeItem.ingestion_status == "pending")
        .order_by(KnowledgeItem.created_at.asc())
    )
    return list(result.scalars().all())


async def list_query_visible(db: AsyncSession) -> list[KnowledgeItem]:
    """Items usable as chatbot sources — ONLY approved ones (BR-EXP-003)."""
    result = await db.execute(
        select(KnowledgeItem).where(KnowledgeItem.ingestion_status == "approved")
    )
    return list(result.scalars().all())


async def list_relevant_approved(
    db: AsyncSession, *, make: str
) -> list[tuple[KnowledgeItem, str]]:
    """Approved knowledge items applicable to a vehicle, with their source name.

    Scope: items whose `make` is NULL (general) or matches the vehicle. Only
    approved items are returned — pending/rejected content is never cited
    (ARCH-028). Each row is paired with its human-readable source name for
    citation display.
    """
    result = await db.execute(
        select(KnowledgeItem, KnowledgeSource.name)
        .join(KnowledgeSource, KnowledgeItem.source_id == KnowledgeSource.id)
        .where(
            KnowledgeItem.ingestion_status == "approved",
            or_(KnowledgeItem.make.is_(None), KnowledgeItem.make == make),
        )
    )
    return [(item, name) for item, name in result.all()]


def log_curation_action(
    db: AsyncSession,
    *,
    expert_id: int,
    action: str,
    entity_id: int,
    entity_type: str = "knowledge_item",
    note: str | None = None,
) -> None:
    """Append an expert_curation_log row (BR-EXP-002 — call BEFORE the action).

    `entity_type` defaults to `knowledge_item`; maintenance-rule curation
    passes `maintenance_rule`.
    """
    db.add(
        ExpertCurationLog(
            expert_id=expert_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            note=note,
        )
    )


def mark_approved(
    item: KnowledgeItem,
    *,
    expert_id: int,
    claim_type: str | None,
    trust_tier: str | None,
) -> None:
    """Approve an item, optionally correcting its claim type / trust tier."""
    if claim_type is not None:
        item.claim_type = claim_type
    if trust_tier is not None:
        item.trust_tier = trust_tier
    item.ingestion_status = "approved"
    item.approved_by = expert_id
    item.approved_at = datetime.now(timezone.utc)


def mark_rejected(item: KnowledgeItem) -> None:
    """Reject an item — it stays out of every query-visible result."""
    item.ingestion_status = "rejected"
