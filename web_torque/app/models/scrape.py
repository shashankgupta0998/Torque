"""
Scrape pipeline models — MOD-023A

ScrapeSource: URLs to scrape per vehicle per source type.
ScrapeFingerprint: SHA-256 content hashes for deduplication.
ScrapeApprovalQueue: Admin review items before merge to vehicle_documents.

RULE-V1.1-003: Scraping uses SHA-256 hash comparison for idempotency.
RULE-V1.1-007: Scraping job runs on Celery Beat schedule only.
RULE-V1.1-008: Pending data never reaches the agent.
"""
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import (
    Boolean,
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
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class ScrapeSource(Base):
    __tablename__ = "scrape_sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    make: Mapped[str] = mapped_column(String(100), nullable=False)
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    year: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    fuel_type: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    source_type: Mapped[str] = mapped_column(String(50), nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, server_default=text("TRUE"), nullable=False
    )
    last_scraped_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )

    # ── Relationships ────────────────────────────────────────────────
    fingerprints: Mapped[list["ScrapeFingerprint"]] = relationship(
        back_populates="source"
    )

    __table_args__ = (
        CheckConstraint(
            "source_type IN ('manufacturer','carwale','zigwheels','teambhp')",
            name="ck_scrape_sources_source_type",
        ),
        Index("idx_scrape_sources_vehicle", "make", "model", "year"),
        Index("idx_scrape_sources_active", "is_active", "source_type"),
    )


class ScrapeFingerprint(Base):
    __tablename__ = "scrape_fingerprints"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("scrape_sources.id", ondelete="CASCADE"),
        nullable=False,
    )
    content_hash: Mapped[str] = mapped_column(
        String(64), nullable=False
    )  # SHA-256 hex
    raw_content: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    scraped_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )

    # ── Relationships ────────────────────────────────────────────────
    source: Mapped["ScrapeSource"] = relationship(back_populates="fingerprints")

    __table_args__ = (
        Index("idx_scrape_fingerprints_source", "source_id", "scraped_at"),
        Index("idx_scrape_fingerprints_hash", "source_id", "content_hash"),
    )


class ScrapeApprovalQueue(Base):
    __tablename__ = "scrape_approval_queue"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    vehicle_document_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("vehicle_documents.id", ondelete="SET NULL"),
        nullable=True,  # NULL for brand-new documents
    )
    source_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("scrape_sources.id", ondelete="CASCADE"),
        nullable=False,
    )
    fingerprint_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("scrape_fingerprints.id", ondelete="CASCADE"),
        nullable=False,
    )
    diff_data: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False
    )  # only changed fields
    full_data: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False
    )  # full scraped data
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="pending"
    )
    admin_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )

    # ── Relationships ────────────────────────────────────────────────
    vehicle_document: Mapped[Optional["VehicleDocument"]] = relationship()  # noqa: F821
    source: Mapped["ScrapeSource"] = relationship()
    fingerprint: Mapped["ScrapeFingerprint"] = relationship()

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','approved','rejected')",
            name="ck_scrape_approval_queue_status",
        ),
        Index("idx_scrape_approval_queue_status", "status"),
        Index("idx_scrape_approval_queue_vehicle_doc", "vehicle_document_id"),
    )
