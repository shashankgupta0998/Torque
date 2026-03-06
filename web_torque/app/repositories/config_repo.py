"""
Platform config repository — reads from PlatformConfig table.

Used by payment_service for GST snapshotting (Pattern 6)
and other services needing platform-level configuration.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.admin import PlatformConfig


async def get_value(db: AsyncSession, key: str) -> str:
    """Get a platform config value by key.

    Raises ValueError if the key does not exist.
    """
    result = await db.execute(
        select(PlatformConfig.value).where(PlatformConfig.key == key)
    )
    value = result.scalar_one_or_none()
    if value is None:
        raise ValueError(f"Missing PlatformConfig key: {key}")
    return value


async def get_value_or_default(
    db: AsyncSession, key: str, default: str
) -> str:
    """Get a platform config value, returning default if key does not exist."""
    result = await db.execute(
        select(PlatformConfig.value).where(PlatformConfig.key == key)
    )
    value = result.scalar_one_or_none()
    return value if value is not None else default
