"""WhatsApp conversation repository — MOD-027 (ARCH-004)."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.whatsapp import WhatsAppConversation


async def get_by_customer(
    db: AsyncSession, customer_id: int
) -> WhatsAppConversation | None:
    """The WhatsApp conversation row for a customer, or None."""
    result = await db.execute(
        select(WhatsAppConversation).where(
            WhatsAppConversation.customer_id == customer_id
        )
    )
    return result.scalar_one_or_none()


async def get_by_wa_phone(
    db: AsyncSession, wa_phone: str
) -> WhatsAppConversation | None:
    """Find a conversation by its WhatsApp number — the inbound-webhook lookup."""
    result = await db.execute(
        select(WhatsAppConversation).where(
            WhatsAppConversation.wa_phone == wa_phone
        )
    )
    return result.scalar_one_or_none()


async def upsert(
    db: AsyncSession,
    customer_id: int,
    wa_phone: str,
    **fields: Any,
) -> WhatsAppConversation:
    """Create or update a customer's conversation row. Caller commits."""
    conversation = await get_by_customer(db, customer_id)
    if conversation is None:
        conversation = WhatsAppConversation(
            customer_id=customer_id, wa_phone=wa_phone, **fields
        )
        db.add(conversation)
    else:
        conversation.wa_phone = wa_phone
        for key, value in fields.items():
            setattr(conversation, key, value)
    await db.flush()
    return conversation
