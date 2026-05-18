"""Buddy conversation repository — MOD-028 (ARCH-004)."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.buddy import BuddyConversation


async def get_open_for_customer(
    db: AsyncSession, customer_id: int
) -> BuddyConversation | None:
    """The customer's currently-open buddy conversation, or None."""
    result = await db.execute(
        select(BuddyConversation).where(
            BuddyConversation.customer_id == customer_id,
            BuddyConversation.status == "open",
        )
    )
    return result.scalar_one_or_none()
