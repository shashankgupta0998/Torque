"""Expert router — MOD-029 (SPECS §19.7).

The protected `/expert` namespace for the independent expert role. This issue
stands up the namespace with a stub section endpoint; the curation queue and
maintenance-rule tools arrive with later MOD-029 issues.
"""
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.errors import AppException
from app.dependencies.auth import require_expert
from app.models.user import User
from app.repositories import knowledge_repo, maintenance_rules_repo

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


# ── Maintenance-rule overrides (MOD-025, ARCH-027) ───────────────────


def _validate_rule_shape(
    is_not_needed: bool,
    override_interval_km: int | None,
    override_interval_months: int | None,
):
    """A rule is either a not_needed flag OR an interval override — never both,
    never neither."""
    has_intervals = bool(override_interval_km or override_interval_months)
    if is_not_needed and has_intervals:
        raise ValueError(
            "a not_needed rule cannot also set override intervals"
        )
    if not is_not_needed and not has_intervals:
        raise ValueError(
            "an interval-override rule must set at least one override interval"
        )


class CreateRuleDTO(BaseModel):
    """POST /expert/maintenance-rules — a new expert override."""

    vehicle_type: Literal["car", "two_wheeler"]
    make: str = Field(min_length=1, max_length=100)
    model: str = Field(min_length=1, max_length=100)
    year: int | None = None
    task_code: str = Field(min_length=1, max_length=50)
    is_not_needed: bool = False
    override_interval_km: int | None = Field(default=None, gt=0)
    override_interval_months: int | None = Field(default=None, gt=0)
    reason: str = Field(min_length=1)

    @model_validator(mode="after")
    def _check_shape(self) -> "CreateRuleDTO":
        _validate_rule_shape(
            self.is_not_needed,
            self.override_interval_km,
            self.override_interval_months,
        )
        return self


class EditRuleDTO(BaseModel):
    """PUT /expert/maintenance-rules/{id} — a new version of an existing rule.

    The logical scope (vehicle + task) is the rule's identity and cannot change.
    """

    is_not_needed: bool = False
    override_interval_km: int | None = Field(default=None, gt=0)
    override_interval_months: int | None = Field(default=None, gt=0)
    reason: str = Field(min_length=1)

    @model_validator(mode="after")
    def _check_shape(self) -> "EditRuleDTO":
        _validate_rule_shape(
            self.is_not_needed,
            self.override_interval_km,
            self.override_interval_months,
        )
        return self


class RetireRuleDTO(BaseModel):
    """POST /expert/maintenance-rules/{id}/retire."""

    note: str | None = None


class _RuleOut(BaseModel):
    """A persisted maintenance-rule version."""

    id: int
    vehicle_type: str
    make: str
    model: str
    year: int | None
    task_code: str
    is_not_needed: bool
    override_interval_km: int | None
    override_interval_months: int | None
    reason: str
    version: int
    status: str


@router.get("/expert/maintenance-rules", response_model=list[_RuleOut])
async def list_maintenance_rules(
    user: User = Depends(require_expert),
    db: AsyncSession = Depends(get_db),
):
    """GET /expert/maintenance-rules — every rule, every version."""
    rules = await maintenance_rules_repo.list_all(db)
    return [_RuleOut.model_validate(r, from_attributes=True) for r in rules]


@router.post(
    "/expert/maintenance-rules", response_model=_RuleOut, status_code=201
)
async def create_maintenance_rule(
    body: CreateRuleDTO,
    user: User = Depends(require_expert),
    db: AsyncSession = Depends(get_db),
):
    """POST /expert/maintenance-rules — create version 1 of a rule (ARCH-027).

    Rejects a duplicate: one active version per logical scope. Writes an
    expert_curation_log row in the same transaction.
    """
    existing = await maintenance_rules_repo.get_active_for_scope(
        db,
        vehicle_type=body.vehicle_type,
        make=body.make,
        model=body.model,
        year=body.year,
        task_code=body.task_code,
    )
    if existing is not None:
        raise AppException(
            409, "CONFLICT",
            "An active rule already covers this vehicle scope and task — "
            "edit it instead",
        )
    rule = await maintenance_rules_repo.create_rule(
        db,
        vehicle_type=body.vehicle_type,
        make=body.make,
        model=body.model,
        year=body.year,
        task_code=body.task_code,
        is_not_needed=body.is_not_needed,
        override_interval_km=body.override_interval_km,
        override_interval_months=body.override_interval_months,
        reason=body.reason,
        expert_id=user.id,
    )
    knowledge_repo.log_curation_action(
        db, expert_id=user.id, action="rule_create",
        entity_id=rule.id, entity_type="maintenance_rule", note=body.reason,
    )
    await db.commit()
    await db.refresh(rule)
    return _RuleOut.model_validate(rule, from_attributes=True)


@router.put("/expert/maintenance-rules/{rule_id}", response_model=_RuleOut)
async def edit_maintenance_rule(
    rule_id: int,
    body: EditRuleDTO,
    user: User = Depends(require_expert),
    db: AsyncSession = Depends(get_db),
):
    """PUT /expert/maintenance-rules/{id} — supersede the active row, insert
    version+1. log-before-act (BR-EXP-002)."""
    current = await maintenance_rules_repo.get_rule(db, rule_id)
    if current is None:
        raise AppException(404, "NOT_FOUND", "Maintenance rule not found")
    if current.status != "active":
        raise AppException(
            409, "CONFLICT",
            f"Rule is {current.status}; only an active rule can be edited",
        )
    knowledge_repo.log_curation_action(
        db, expert_id=user.id, action="rule_edit",
        entity_id=rule_id, entity_type="maintenance_rule", note=body.reason,
    )
    new = await maintenance_rules_repo.supersede_and_create(
        db, current,
        is_not_needed=body.is_not_needed,
        override_interval_km=body.override_interval_km,
        override_interval_months=body.override_interval_months,
        reason=body.reason,
        expert_id=user.id,
    )
    await db.commit()
    await db.refresh(new)
    return _RuleOut.model_validate(new, from_attributes=True)


@router.post(
    "/expert/maintenance-rules/{rule_id}/retire", response_model=_RuleOut
)
async def retire_maintenance_rule(
    rule_id: int,
    body: RetireRuleDTO,
    user: User = Depends(require_expert),
    db: AsyncSession = Depends(get_db),
):
    """POST /expert/maintenance-rules/{id}/retire — the rule stops applying.
    log-before-act (BR-EXP-002)."""
    current = await maintenance_rules_repo.get_rule(db, rule_id)
    if current is None:
        raise AppException(404, "NOT_FOUND", "Maintenance rule not found")
    if current.status != "active":
        raise AppException(
            409, "CONFLICT",
            f"Rule is {current.status}; only an active rule can be retired",
        )
    knowledge_repo.log_curation_action(
        db, expert_id=user.id, action="rule_retire",
        entity_id=rule_id, entity_type="maintenance_rule", note=body.note,
    )
    maintenance_rules_repo.retire_rule(current)
    await db.commit()
    await db.refresh(current)
    return _RuleOut.model_validate(current, from_attributes=True)
