"""
Agent schemas — MOD-023B (TASK-V1.1-018)

Request/response models for the vehicle maintenance agent endpoints.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field


# ── Request DTOs ──────────────────────────────────────────────────────


class AgentMessageDTO(BaseModel):
    """Request schema for sending a message to the agent."""

    message: str = Field(..., min_length=1, max_length=2000)
    session_id: str | None = Field(
        None,
        description="Existing session ID. Omit for first message.",
    )
    vehicle_id: int | None = Field(
        None,
        description="Vehicle ID for context. Optional.",
    )


# ── Response schemas ─────────────────────────────────────────────────


class CitationOut(BaseModel):
    """A trust-tiered knowledge source backing an agent answer (ARCH-026)."""

    source_name: str
    trust_tier: str
    claim_type: str
    content: str
    is_marketing: bool


class AgentMessageResponse(BaseModel):
    """Response schema for an agent reply."""

    session_id: str
    reply: str
    card: dict[str, Any] | None = None
    quick_replies: list[str] | None = None
    citations: list[CitationOut] = []
    is_streaming: bool = False


class SessionMessageResponse(BaseModel):
    """A single message within a session."""

    role: str
    content: str
    card: dict[str, Any] | None = None
    quick_replies: list[str] | None = None
    ts: str | None = None


class AgentSessionResponse(BaseModel):
    """Response schema for session details."""

    session_id: str
    vehicle_context: str | None = None
    messages: list[dict[str, Any]] = []
    started_at: str | None = None
    status: str


class AgentSessionListItem(BaseModel):
    """Response schema for a session list entry."""

    session_id: str
    vehicle_context: str | None = None
    status: str
    started_at: str | None = None
    last_active_at: str | None = None
    message_count: int = 0


class EndSessionResponse(BaseModel):
    """Response schema for ending a session."""

    success: bool
    message: str


# ── Admin-specific schemas ────────────────────────────────────────────


class CustomerMemoryResponse(BaseModel):
    """Response schema for a customer memory summary (admin view)."""

    id: int
    customer_id: int
    session_id: str
    summary: dict[str, Any]
    created_at: datetime

    model_config = {"from_attributes": True}
