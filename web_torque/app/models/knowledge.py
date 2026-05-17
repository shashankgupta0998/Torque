"""Knowledge curation models — MOD-029 (SPECS §19.7, ARCH-028).

KnowledgeSource: registry of where chatbot content comes from.
KnowledgeItem:   trust-tagged content gated by ingestion_status.
ExpertCurationLog: append-only audit of expert curation actions.
"""
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class KnowledgeSource(Base):
    """A registered source of chatbot knowledge (SPECS §19.7)."""

    __tablename__ = "knowledge_sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    source_type: Mapped[str] = mapped_column(String(30), nullable=False)
    trust_tier: Mapped[str] = mapped_column(String(20), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "source_type IN ('manufacturer','owner_community','torqe_data','editorial')",
            name="ck_knowledge_sources_type",
        ),
        CheckConstraint(
            "trust_tier IN ('gold','high','baseline','low')",
            name="ck_knowledge_sources_tier",
        ),
    )


class KnowledgeItem(Base):
    """Trust-tagged chatbot content, gated by ingestion_status (ARCH-028).

    Query-visible only when ingestion_status = 'approved' (BR-EXP-003).
    """

    __tablename__ = "knowledge_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("knowledge_sources.id", ondelete="CASCADE"), nullable=False
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    claim_type: Mapped[str] = mapped_column(String(20), nullable=False)
    trust_tier: Mapped[str] = mapped_column(String(20), nullable=False)
    # vehicle scope — NULL = applies generally
    make: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    model: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    year: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    ingestion_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="pending"
    )
    classifier_flags: Mapped[list[Any]] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb"), nullable=False
    )
    approved_by: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "claim_type IN ('spec','reliability','cost','subjective','marketing')",
            name="ck_knowledge_items_claim_type",
        ),
        CheckConstraint(
            "trust_tier IN ('gold','high','baseline','low')",
            name="ck_knowledge_items_tier",
        ),
        CheckConstraint(
            "ingestion_status IN ('pending','approved','rejected')",
            name="ck_knowledge_items_status",
        ),
        Index("idx_knowledge_items_status", "ingestion_status"),
        Index("idx_knowledge_items_scope", "make", "model", "year"),
    )


class ExpertCurationLog(Base):
    """Append-only audit of expert curation actions (SPECS §19.7, BR-EXP-002)."""

    __tablename__ = "expert_curation_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    expert_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(30), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(30), nullable=False)
    entity_id: Mapped[int] = mapped_column(Integer, nullable=False)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "action IN ('rule_create','rule_edit','rule_retire',"
            "'knowledge_approve','knowledge_reject')",
            name="ck_expert_curation_log_action",
        ),
        Index("idx_expert_curation_log_expert", "expert_id"),
    )
