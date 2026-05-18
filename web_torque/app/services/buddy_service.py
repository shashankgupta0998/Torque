"""Buddy-over-WhatsApp service — MOD-028 (SPECS §19.6).

Bridges the bounded conversation engine (`app.buddy.conversation`) to the
persisted `buddy_conversations` row and the WhatsApp channel:
  - `start_checkin` opens a conversation (one open per customer);
  - `advance` runs one engine turn against an inbound customer message and
    sends the buddy's reply over WhatsApp.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Awaitable, Callable

from sqlalchemy.ext.asyncio import AsyncSession

from app.buddy import llm as buddy_llm
from app.buddy.conversation import BuddyState, step
from app.buddy.persist import persist_buddy_data
from app.models.buddy import BuddyConversation
from app.repositories import buddy_repo
from app.services import whatsapp_service

# Injected WhatsApp sender — `whatsapp_service.send_to_customer` by default.
Sender = Callable[..., Awaitable[object]]


def _state_to_dict(state: BuddyState) -> dict:
    return {
        "gathered": dict(state.gathered),
        "turns": state.turns,
        "asked_field": state.asked_field,
    }


def _state_from_dict(data: dict) -> BuddyState:
    return BuddyState(
        gathered=dict(data.get("gathered", {})),
        turns=data.get("turns", 0),
        asked_field=data.get("asked_field"),
    )


async def start_checkin(
    db: AsyncSession, customer_id: int, vehicle_id: int
) -> BuddyConversation | None:
    """Open a buddy conversation for a customer's vehicle. Caller commits.

    Returns the new conversation, or `None` if one is already open — at most
    one open conversation per customer (AC4).
    """
    if await buddy_repo.get_open_for_customer(db, customer_id) is not None:
        return None
    conversation = BuddyConversation(
        customer_id=customer_id,
        vehicle_id=vehicle_id,
        status="open",
        state=_state_to_dict(BuddyState()),
    )
    db.add(conversation)
    await db.flush()
    return conversation


async def advance(
    db: AsyncSession,
    customer_id: int,
    message_text: str,
    *,
    send: Sender = whatsapp_service.send_to_customer,
) -> BuddyConversation | None:
    """Advance the customer's open buddy conversation by one turn. Caller commits.

    Runs the engine against `message_text`, persists the new state, and sends
    the buddy's reply over WhatsApp. On completion the gathered data is written
    to `vehicle_usage` / `customer_context` and the conversation is closed.
    Returns the conversation, or `None` when the customer has none open.
    """
    conversation = await buddy_repo.get_open_for_customer(db, customer_id)
    if conversation is None:
        return None

    state = _state_from_dict(conversation.state)
    turn = await step(
        state, message_text,
        extract=buddy_llm.extract, compose=buddy_llm.compose,
    )
    conversation.state = _state_to_dict(turn.state)

    if turn.done:
        conversation.status = "completed"
        conversation.completed_at = datetime.now(timezone.utc)
        await persist_buddy_data(
            turn.state, conversation.vehicle_id, customer_id, db
        )
    await db.flush()

    await send(db, customer_id, turn.message)
    return conversation
