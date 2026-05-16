"""
Chat session + customer memory models — MOD-023B (Vehicle Maintenance Agent)

ChatSession: Active/ended chat sessions with the agent (Agent spec §7.1).
CustomerMemory: Cross-session memory summaries (Agent spec §7.2).

RULE-V1.1-006: Memory summaries are NEVER deleted — they accumulate forever.
RULE-V1.1-005: Session store (Redis) vs persistent memory (this table) are separate.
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
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class ChatSession(Base):
    """Agent chat session — one per customer conversation thread."""

    __tablename__ = "chat_sessions"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True
    )  # UUID string (spec §7.1)
    customer_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    vehicle_context: Mapped[Optional[str]] = mapped_column(
        String(200), nullable=True
    )  # free-text vehicle being discussed
    vehicle_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("vehicles.id", ondelete="SET NULL"),
        nullable=True,
    )
    messages: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="active"
    )
    started_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )
    last_active_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )
    ended_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )

    # ── Relationships ────────────────────────────────────────────────
    memory_summaries: Mapped[list["CustomerMemory"]] = relationship(
        back_populates="session"
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('active','ended','summarised')",
            name="ck_chat_sessions_status",
        ),
        Index("idx_chat_sessions_customer", "customer_id"),
        Index("idx_chat_sessions_status", "status"),
    )


class CustomerMemory(Base):
    """
    Cross-session memory summary — one per completed session.
    NEVER deleted (RULE-V1.1-006).
    """

    __tablename__ = "customer_memory"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    session_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("chat_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    summary: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False
    )  # structured memory summary
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )

    # ── Relationships ────────────────────────────────────────────────
    session: Mapped["ChatSession"] = relationship(back_populates="memory_summaries")

    __table_args__ = (
        Index("idx_customer_memory_customer", "customer_id"),
        Index("idx_customer_memory_session", "session_id"),
    )
