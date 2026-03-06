"""
Admin repository — DB operations for AdminLog, PlatformConfig, FailedJob,
and ReconciliationAlert.

ARCH-004: All DB queries go through the repository layer.
ARCH-008: AdminLog is append-only; no FK cascades (RULE-DB-008).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Sequence

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppException
from app.models.admin import AdminLog, FailedJob, PlatformConfig
from app.models.payment import ReconciliationAlert


# ── AdminLog ────────────────────────────────────────────────────────


async def get_admin_logs(
    db: AsyncSession,
    *,
    entity_type: str | None = None,
    entity_id: int | None = None,
    admin_id: int | None = None,
    limit: int = 50,
    offset: int = 0,
) -> Sequence[AdminLog]:
    """Fetch admin logs ordered by created_at DESC with optional filters."""
    query = select(AdminLog)
    if entity_type:
        query = query.where(AdminLog.entity_type == entity_type)
    if entity_id:
        query = query.where(AdminLog.entity_id == entity_id)
    if admin_id:
        query = query.where(AdminLog.admin_id == admin_id)
    query = query.order_by(AdminLog.created_at.desc()).limit(limit).offset(offset)
    result = await db.execute(query)
    return result.scalars().all()


async def count_admin_logs(
    db: AsyncSession,
    *,
    entity_type: str | None = None,
    entity_id: int | None = None,
    admin_id: int | None = None,
) -> int:
    """Count admin logs with optional filters."""
    query = select(func.count(AdminLog.id))
    if entity_type:
        query = query.where(AdminLog.entity_type == entity_type)
    if entity_id:
        query = query.where(AdminLog.entity_id == entity_id)
    if admin_id:
        query = query.where(AdminLog.admin_id == admin_id)
    result = await db.execute(query)
    return result.scalar() or 0


# ── PlatformConfig ──────────────────────────────────────────────────


async def get_all_configs(db: AsyncSession) -> Sequence[PlatformConfig]:
    """Return all platform config entries."""
    result = await db.execute(select(PlatformConfig))
    return result.scalars().all()


async def get_by_key(db: AsyncSession, key: str) -> PlatformConfig | None:
    """Fetch a single platform config entry by key."""
    result = await db.execute(
        select(PlatformConfig).where(PlatformConfig.key == key)
    )
    return result.scalar_one_or_none()


async def upsert_config(
    db: AsyncSession,
    key: str,
    value: str,
    admin_id: int,
) -> PlatformConfig:
    """Create or update a platform config entry.

    Sets updated_by and updated_at on every write.
    """
    result = await db.execute(
        select(PlatformConfig).where(PlatformConfig.key == key)
    )
    config = result.scalar_one_or_none()

    now = datetime.now(timezone.utc)

    if config is None:
        config = PlatformConfig(
            key=key,
            value=value,
            updated_by=admin_id,
            updated_at=now,
        )
        db.add(config)
    else:
        config.value = value
        config.updated_by = admin_id
        config.updated_at = now

    await db.flush()
    return config


# ── FailedJob ───────────────────────────────────────────────────────


async def get_failed_jobs(
    db: AsyncSession,
    *,
    limit: int = 50,
    offset: int = 0,
) -> Sequence[FailedJob]:
    """Fetch failed jobs ordered by created_at DESC."""
    query = (
        select(FailedJob)
        .order_by(FailedJob.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    result = await db.execute(query)
    return result.scalars().all()


async def count_failed_jobs(db: AsyncSession) -> int:
    """Count all failed jobs."""
    result = await db.execute(select(func.count(FailedJob.id)))
    return result.scalar() or 0


# ── ReconciliationAlert ─────────────────────────────────────────────


async def get_open_alerts(
    db: AsyncSession,
    *,
    limit: int = 50,
    offset: int = 0,
) -> Sequence[ReconciliationAlert]:
    """Fetch open reconciliation alerts ordered by created_at DESC."""
    query = (
        select(ReconciliationAlert)
        .where(ReconciliationAlert.status == "open")
        .order_by(ReconciliationAlert.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    result = await db.execute(query)
    return result.scalars().all()


async def count_open_alerts(db: AsyncSession) -> int:
    """Count open reconciliation alerts."""
    result = await db.execute(
        select(func.count(ReconciliationAlert.id)).where(
            ReconciliationAlert.status == "open"
        )
    )
    return result.scalar() or 0


async def get_alert_or_404(
    db: AsyncSession, alert_id: int
) -> ReconciliationAlert:
    """Fetch a reconciliation alert by ID or raise 404."""
    alert = await db.get(ReconciliationAlert, alert_id)
    if alert is None:
        raise AppException(404, "NOT_FOUND", "Reconciliation alert not found")
    return alert


async def resolve_alert(
    db: AsyncSession,
    alert: ReconciliationAlert,
    note: str,
) -> ReconciliationAlert:
    """Mark a reconciliation alert as resolved.

    Sets status='resolved' and resolved_at=now().
    The note is not stored on the alert itself — it should be
    logged via AdminLog by the caller (ARCH-008: log-before-act).
    """
    alert.status = "resolved"
    alert.resolved_at = datetime.now(timezone.utc)
    await db.flush()
    return alert
