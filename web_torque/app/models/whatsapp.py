"""WhatsApp channel models — MOD-027 (SPECS §19.5, ARCH-024).

WhatsAppConversation: one row per customer — opt-in state and the rolling
24-hour customer-service window that governs free-form vs template sends.
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, ForeignKey, Index, Integer, String, func, text
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class WhatsAppConversation(Base):
    """A customer's WhatsApp channel state (SPECS §19.5).

    `window_expires_at` is set 24 hours after each inbound customer message;
    while it is in the future a free-form message may be sent, otherwise a
    pre-approved template must be used (ARCH-024). No message is ever sent
    unless `opted_in` is true.
    """

    __tablename__ = "whatsapp_conversations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False, unique=True,
    )
    # The customer's E.164 WhatsApp number — the routable channel identity.
    wa_phone: Mapped[str] = mapped_column(String(20), nullable=False)
    opted_in: Mapped[bool] = mapped_column(
        Boolean, server_default=text("false"), nullable=False
    )
    opted_in_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    last_inbound_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    window_expires_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("idx_whatsapp_conversations_wa_phone", "wa_phone"),
    )
