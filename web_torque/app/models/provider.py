"""
ServiceProvider and ProviderSlab models — SPECS §7.1
HDQ-004: verification_status column added.
HDQ-005: pickup_enabled + insurance_declaration_at included in initial CREATE.
"""
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class ServiceProvider(Base):
    __tablename__ = "service_providers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id"),
        nullable=False,
    )  # Owner
    business_name: Mapped[str] = mapped_column(String(255), nullable=False)
    address: Mapped[str] = mapped_column(String(500), nullable=False)
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    lat: Mapped[Optional[Decimal]] = mapped_column(Numeric(9, 6), nullable=True)
    lng: Mapped[Optional[Decimal]] = mapped_column(Numeric(9, 6), nullable=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    photos: Mapped[Optional[list]] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb")
    )  # up to 10 S3 URLs
    working_hours: Mapped[Optional[dict]] = mapped_column(
        JSONB, nullable=True
    )  # {mon:{open:"09:00",close:"18:00"}, sun:null, ...}
    blocked_dates: Mapped[Optional[list]] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb")
    )  # ["2026-12-25", ...]
    contract_document_url: Mapped[Optional[str]] = mapped_column(
        String(500), nullable=True
    )  # S3 URL
    gst_number: Mapped[Optional[str]] = mapped_column(
        String(20), nullable=True
    )  # provider's own GST (optional — BR-GST-008)
    bay_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    pickup_radius_km: Mapped[int] = mapped_column(
        Integer, default=10
    )  # max pickup distance in km

    # HDQ-005: included from §12 ALTER into initial CREATE
    pickup_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    insurance_declaration_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )

    # ── Denormalised ranking signals (updated nightly by Celery) ──────
    ranking_score: Mapped[float] = mapped_column(
        Float, default=0.0
    )  # 60% base score only (BR-RANK-001)
    rating_score: Mapped[Decimal] = mapped_column(
        Numeric(3, 2), default=0.00
    )  # Bayesian avg rating
    review_count: Mapped[int] = mapped_column(Integer, default=0)
    acceptance_rate_30d: Mapped[float] = mapped_column(Float, default=1.0)
    cancellation_strikes_30d: Mapped[int] = mapped_column(Integer, default=0)
    flagged_for_review: Mapped[bool] = mapped_column(Boolean, default=False)

    # ── HDQ-004: verification_status added ────────────────────────────
    verification_status: Mapped[str] = mapped_column(
        String(20), default="pending"
    )

    # ── Billing ───────────────────────────────────────────────────────
    invoice_status: Mapped[str] = mapped_column(String(20), default="active")
    status: Mapped[str] = mapped_column(String(20), default="active")

    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), onupdate=func.now()
    )

    # ── Relationships ─────────────────────────────────────────────────
    owner: Mapped["User"] = relationship(foreign_keys=[user_id])  # noqa: F821
    services: Mapped[list["Service"]] = relationship(  # noqa: F821
        back_populates="provider"
    )
    slabs: Mapped[list["ProviderSlab"]] = relationship(back_populates="provider")

    __table_args__ = (
        CheckConstraint(
            "verification_status IN ('pending','verified','rejected','suspended')",
            name="ck_providers_verification_status",
        ),
        CheckConstraint(
            "invoice_status IN ('active','suspended')",
            name="ck_providers_invoice_status",
        ),
        CheckConstraint(
            "status IN ('active','inactive')",
            name="ck_providers_status",
        ),
        Index("idx_providers_search", "city", "status", "invoice_status"),
        Index(
            "idx_providers_ranking",
            ranking_score.desc(),
            postgresql_where="status = 'active' AND invoice_status = 'active'",
        ),
    )


class ProviderSlab(Base):
    """Volume-based discounts on Booking Fee — SPECS §7.1"""

    __tablename__ = "provider_slabs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    provider_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("service_providers.id"),
        nullable=False,
    )
    bookings_from: Mapped[int] = mapped_column(Integer, nullable=False)
    bookings_to: Mapped[Optional[int]] = mapped_column(
        Integer, nullable=True
    )  # NULL = open-ended upper limit
    fee_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )

    # ── Relationships ─────────────────────────────────────────────────
    provider: Mapped["ServiceProvider"] = relationship(back_populates="slabs")

    __table_args__ = (
        Index("idx_provider_slabs_provider", "provider_id"),
    )
