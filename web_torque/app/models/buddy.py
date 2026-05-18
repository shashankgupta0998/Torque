"""Buddy conversation model — MOD-028 (SPECS §19.6).

BuddyConversation persists the bounded check-in engine's state per customer.
A partial unique index enforces at most one OPEN conversation per customer.
"""
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class BuddyConversation(Base):
    """A monthly buddy check-in conversation with one customer (SPECS §19.6).

    `state` is the serialized engine `BuddyState`. `status` is `open` while
    the conversation is in progress, `completed` once it ends — at most one
    `open` row per customer (partial unique index).
    """

    __tablename__ = "buddy_conversations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    vehicle_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("vehicles.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(20), server_default="open", nullable=False
    )
    state: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('open','completed')",
            name="ck_buddy_conversations_status",
        ),
        Index(
            "uq_buddy_conversations_open_per_customer",
            "customer_id",
            unique=True,
            postgresql_where=text("status = 'open'"),
        ),
    )
