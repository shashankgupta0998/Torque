"""WhatsApp conversation service — MOD-027 (SPECS §19.5, ARCH-024).

Owns the opt-in gate and the 24-hour-window rule:
  - no message is sent unless the customer has opted in;
  - inside the window a free-form text is sent;
  - once the window has closed, a pre-approved template is used instead.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Awaitable, Callable

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.integrations import whatsapp
from app.models.whatsapp import WhatsAppConversation
from app.repositories import whatsapp_repo

WINDOW_HOURS = 24

# Injected message senders — the integration functions by default.
TextSender = Callable[[str, str], Awaitable[dict]]
TemplateSender = Callable[[str, str, list[str]], Awaitable[dict]]


@dataclass(frozen=True)
class SendResult:
    """The outcome of a send attempt."""

    sent: bool
    mode: str | None      # "free_form" | "template"
    reason: str | None    # "not_opted_in" when sent is False


def _now(now: datetime | None) -> datetime:
    return now or datetime.now(timezone.utc)


def is_window_open(window_expires_at: datetime | None, now: datetime) -> bool:
    """True when a free-form message may still be sent (ARCH-024)."""
    return window_expires_at is not None and window_expires_at > now


async def opt_in(
    db: AsyncSession, customer_id: int, wa_phone: str
) -> WhatsAppConversation:
    """Record a customer's explicit WhatsApp opt-in. Caller commits."""
    now = datetime.now(timezone.utc)
    return await whatsapp_repo.upsert(
        db, customer_id, wa_phone, opted_in=True, opted_in_at=now
    )


async def opt_out(db: AsyncSession, customer_id: int) -> None:
    """Withdraw a customer's WhatsApp opt-in. Caller commits."""
    conversation = await whatsapp_repo.get_by_customer(db, customer_id)
    if conversation is not None:
        conversation.opted_in = False
        await db.flush()


async def record_inbound(
    db: AsyncSession, wa_phone: str, now: datetime | None = None
) -> None:
    """Refresh the 24-hour window after an inbound customer message. Caller
    commits. An inbound message from an unknown number is ignored."""
    conversation = await whatsapp_repo.get_by_wa_phone(db, wa_phone)
    if conversation is None:
        return
    moment = _now(now)
    conversation.last_inbound_at = moment
    conversation.window_expires_at = moment + timedelta(hours=WINDOW_HOURS)
    await db.flush()


async def send_to_customer(
    db: AsyncSession,
    customer_id: int,
    text: str,
    *,
    now: datetime | None = None,
    send_text: TextSender = whatsapp.send_text,
    send_template: TemplateSender = whatsapp.send_template,
) -> SendResult:
    """Send a WhatsApp message to a customer, honouring opt-in and the window.

    Refuses unless the customer has opted in (AC4). Inside the 24-hour window
    a free-form text is sent; once it has closed a pre-approved template is
    used instead (AC3).
    """
    conversation = await whatsapp_repo.get_by_customer(db, customer_id)
    if conversation is None or not conversation.opted_in:
        return SendResult(sent=False, mode=None, reason="not_opted_in")

    if is_window_open(conversation.window_expires_at, _now(now)):
        await send_text(conversation.wa_phone, text)
        return SendResult(sent=True, mode="free_form", reason=None)

    await send_template(
        conversation.wa_phone, settings.WHATSAPP_TEMPLATE_NAME, [text]
    )
    return SendResult(sent=True, mode="template", reason=None)
