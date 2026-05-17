"""Expert router — MOD-029 (SPECS §19.7).

The protected `/expert` namespace for the independent expert role. This issue
stands up the namespace with a stub section endpoint; the curation queue and
maintenance-rule tools arrive with later MOD-029 issues.
"""
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.errors import AppException
from app.dependencies.auth import require_expert
from app.models.user import User
from app.repositories import knowledge_repo

router = APIRouter(tags=["Expert"])


@router.get("/expert/section")
async def expert_section(user: User = Depends(require_expert)):
    """GET /expert/section — the expert's landing section.

    Stub: confirms the authenticated user is an expert and names the tools
    that later MOD-029 issues will fill in.
    """
    return {
        "role": "expert",
        "section": "expert_curation",
        "tools": ["knowledge_curation_queue", "maintenance_rules"],
        "status": "stub",
    }


# ── Knowledge ingestion gate (MOD-029, ARCH-028) ─────────────────────


class _CurationItem(BaseModel):
    """A knowledge item with its classifier proposals."""

    id: int
    source_id: int
    content: str
    claim_type: str
    trust_tier: str
    classifier_flags: list
    ingestion_status: str


class ApproveItemDTO(BaseModel):
    """POST /expert/curation/{id}/approve — optional expert corrections."""

    claim_type: (
        Literal["spec", "reliability", "cost", "subjective", "marketing"] | None
    ) = None
    trust_tier: Literal["gold", "high", "baseline", "low"] | None = None
    note: str | None = None


class RejectItemDTO(BaseModel):
    """POST /expert/curation/{id}/reject."""

    note: str | None = None


@router.get("/expert/curation/queue", response_model=list[_CurationItem])
async def curation_queue(
    user: User = Depends(require_expert),
    db: AsyncSession = Depends(get_db),
):
    """GET /expert/curation/queue — pending knowledge items with proposals."""
    items = await knowledge_repo.list_pending(db)
    return [_CurationItem.model_validate(it, from_attributes=True) for it in items]


@router.post("/expert/curation/{item_id}/approve", response_model=_CurationItem)
async def approve_item(
    item_id: int,
    body: ApproveItemDTO,
    user: User = Depends(require_expert),
    db: AsyncSession = Depends(get_db),
):
    """POST /expert/curation/{id}/approve — approve, optionally correcting tags.

    BR-EXP-002: the expert_curation_log row is written BEFORE the mutation.
    AC-EXP-003: approval records approved_by + approved_at + a log row.
    """
    item = await knowledge_repo.get_item(db, item_id)
    if item is None:
        raise AppException(404, "NOT_FOUND", "Knowledge item not found")
    if item.ingestion_status != "pending":
        raise AppException(409, "CONFLICT", f"Item already {item.ingestion_status}")

    # log-before-act (BR-EXP-002)
    knowledge_repo.log_curation_action(
        db, expert_id=user.id, action="knowledge_approve",
        entity_id=item_id, note=body.note,
    )
    knowledge_repo.mark_approved(
        item, expert_id=user.id,
        claim_type=body.claim_type, trust_tier=body.trust_tier,
    )
    await db.commit()
    await db.refresh(item)
    return _CurationItem.model_validate(item, from_attributes=True)


@router.post("/expert/curation/{item_id}/reject", response_model=_CurationItem)
async def reject_item(
    item_id: int,
    body: RejectItemDTO,
    user: User = Depends(require_expert),
    db: AsyncSession = Depends(get_db),
):
    """POST /expert/curation/{id}/reject — reject a pending item."""
    item = await knowledge_repo.get_item(db, item_id)
    if item is None:
        raise AppException(404, "NOT_FOUND", "Knowledge item not found")
    if item.ingestion_status != "pending":
        raise AppException(409, "CONFLICT", f"Item already {item.ingestion_status}")

    knowledge_repo.log_curation_action(
        db, expert_id=user.id, action="knowledge_reject",
        entity_id=item_id, note=body.note,
    )
    knowledge_repo.mark_rejected(item)
    await db.commit()
    await db.refresh(item)
    return _CurationItem.model_validate(item, from_attributes=True)
