"""Maintenance-rule repository — MOD-025 (ARCH-004, ARCH-027).

Versioned expert overrides over the manufacturer baseline. A logical rule is
keyed by (vehicle_type, make, model, year, task_code); each persisted row is
one immutable version. An edit supersedes the active row and inserts version+1;
a retire marks the active row retired.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.maintenance import MaintenanceRule


async def list_active_for_vehicle(
    db: AsyncSession, *, vehicle_type: str, make: str, model: str
) -> list[MaintenanceRule]:
    """Every `active` rule for a vehicle's make/model — Type A and Type B alike.

    Ordered deterministically so override resolution over the result is
    reproducible.
    """
    result = await db.execute(
        select(MaintenanceRule)
        .where(
            MaintenanceRule.status == "active",
            MaintenanceRule.vehicle_type == vehicle_type,
            MaintenanceRule.make == make,
            MaintenanceRule.model == model,
        )
        .order_by(
            MaintenanceRule.task_code.asc(),
            MaintenanceRule.year.asc().nullslast(),
            MaintenanceRule.id.asc(),
        )
    )
    return list(result.scalars().all())


async def list_all(db: AsyncSession) -> list[MaintenanceRule]:
    """Every rule, every version — the expert's full rule history."""
    result = await db.execute(
        select(MaintenanceRule).order_by(
            MaintenanceRule.vehicle_type.asc(),
            MaintenanceRule.make.asc(),
            MaintenanceRule.model.asc(),
            MaintenanceRule.task_code.asc(),
            MaintenanceRule.version.asc(),
        )
    )
    return list(result.scalars().all())


async def get_rule(db: AsyncSession, rule_id: int) -> MaintenanceRule | None:
    return await db.get(MaintenanceRule, rule_id)


async def get_active_for_scope(
    db: AsyncSession,
    *,
    vehicle_type: str,
    make: str,
    model: str,
    year: int | None,
    task_code: str,
) -> MaintenanceRule | None:
    """The active rule covering an exact logical scope — used to reject a
    duplicate create (one active version per logical rule)."""
    query = select(MaintenanceRule).where(
        MaintenanceRule.status == "active",
        MaintenanceRule.vehicle_type == vehicle_type,
        MaintenanceRule.make == make,
        MaintenanceRule.model == model,
        MaintenanceRule.task_code == task_code,
    )
    query = query.where(
        MaintenanceRule.year.is_(None)
        if year is None
        else MaintenanceRule.year == year
    )
    return (await db.execute(query)).scalar_one_or_none()


async def create_rule(
    db: AsyncSession,
    *,
    vehicle_type: str,
    make: str,
    model: str,
    year: int | None,
    task_code: str,
    is_not_needed: bool,
    override_interval_km: int | None,
    override_interval_months: int | None,
    reason: str,
    expert_id: int,
) -> MaintenanceRule:
    """Persist version 1 of a new logical rule. The caller commits."""
    rule = MaintenanceRule(
        vehicle_type=vehicle_type,
        make=make,
        model=model,
        year=year,
        task_code=task_code,
        is_not_needed=is_not_needed,
        override_interval_km=override_interval_km,
        override_interval_months=override_interval_months,
        reason=reason,
        version=1,
        status="active",
        created_by=expert_id,
    )
    db.add(rule)
    await db.flush()
    return rule


async def supersede_and_create(
    db: AsyncSession,
    current: MaintenanceRule,
    *,
    is_not_needed: bool,
    override_interval_km: int | None,
    override_interval_months: int | None,
    reason: str,
    expert_id: int,
) -> MaintenanceRule:
    """Edit a rule: mark the active row `superseded`, insert version+1 active.

    The logical scope (vehicle + task) is the rule's identity and is copied
    unchanged from `current`. The caller commits.
    """
    current.status = "superseded"
    new = MaintenanceRule(
        vehicle_type=current.vehicle_type,
        make=current.make,
        model=current.model,
        year=current.year,
        task_code=current.task_code,
        is_not_needed=is_not_needed,
        override_interval_km=override_interval_km,
        override_interval_months=override_interval_months,
        reason=reason,
        version=current.version + 1,
        status="active",
        created_by=expert_id,
    )
    db.add(new)
    await db.flush()
    return new


def retire_rule(current: MaintenanceRule) -> None:
    """Retire the active version — it stops applying to the engine."""
    current.status = "retired"
