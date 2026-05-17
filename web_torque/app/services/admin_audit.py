"""Admin audit — the single owner of the ARCH-008 / BR-SEC-005 "log-before-act"
ritual. An AdminLog row is written with result="pending" BEFORE the action; on
success it becomes "success", on any exception it becomes "failed" and the
exception is re-raised. The failed audit row is committed regardless — the
audit trail is permanent.

Replaces the ritual previously hand-copied across 16 admin handlers.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.admin import AdminLog


@asynccontextmanager
async def admin_action(
    db: AsyncSession,
    *,
    admin_id: int,
    action: str,
    entity_type: str,
    entity_id: int,
    note: str | None,
) -> AsyncIterator[AdminLog]:
    """Wrap an admin mutation in the log-before-act ritual.

    Writes a `pending` AdminLog row and flushes it, then yields the row so the
    caller can run the action (and backfill `entity_id` for create actions).
    On clean exit the row is marked `success` and the transaction committed; on
    any exception it is marked `failed`, committed, and the exception re-raised.
    """
    log = AdminLog(
        admin_id=admin_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        note=note,
        result="pending",
    )
    db.add(log)
    await db.flush()

    try:
        yield log
    except Exception:
        log.result = "failed"
        await db.commit()
        raise
    else:
        log.result = "success"
        await db.commit()
