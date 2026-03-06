"""
QuoteRequest and UpdatedQuote models — SPECS §7.1
HDQ-011: UNIQUE partial index on updated_quotes(booking_id) WHERE status='pending'.
BR-UPDQ-002: Only one active updated quote per booking.
BR-CREQ-001: One active quote request per vehicle at a time (vehicle lock).
BR-CREQ-003: Quote request expires 48h after creation.
"""
from datetime import date, datetime, time
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    Time,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class UpdatedQuote(Base):
    """Mid-repair scope change — BR-UPDQ-*"""

    __tablename__ = "updated_quotes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    booking_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("bookings.id", ondelete="RESTRICT"),
        nullable=False,
    )
    provider_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("service_providers.id"),
        nullable=False,
    )
    issue_description: Mapped[str] = mapped_column(Text, nullable=False)
    extra_cost: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False
    )  # CHECK > 0 below
    status: Mapped[str] = mapped_column(String(20), default="pending")
    sent_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False
    )  # = sent_at + 24h (BR-UPDQ-003)
    responded_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint("extra_cost > 0", name="ck_updated_quotes_extra_cost"),
        CheckConstraint(
            "status IN ('pending','approved','rejected','expired')",
            name="ck_updated_quotes_status",
        ),
        Index("idx_updated_quotes_booking_status", "booking_id", "status"),
        # Expiry job query
        Index(
            "idx_updated_quotes_expiry",
            "expires_at",
            "status",
            postgresql_where=text("status = 'pending'"),
        ),
        # HDQ-011: enforce only one active updated quote per booking at DB level
        Index(
            "idx_updated_quotes_one_pending",
            "booking_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
    )


class QuoteRequest(Base):
    """Custom quote flow — BR-CREQ-*"""

    __tablename__ = "quote_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id"),
        nullable=False,
    )
    provider_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("service_providers.id"),
        nullable=False,
    )
    vehicle_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("vehicles.id"),
        nullable=False,
    )
    problem_description: Mapped[str] = mapped_column(
        Text, nullable=False
    )  # max 1000 chars — CHECK below (BR-CREQ-002)
    attachment_urls: Mapped[Optional[list]] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb")
    )  # up to 5 S3 URLs
    preferred_date: Mapped[date] = mapped_column(Date, nullable=False)
    preferred_time: Mapped[time] = mapped_column(Time, nullable=False)
    delivery_mode: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    quoted_price: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(12, 2), nullable=True
    )
    quoted_duration_mins: Mapped[Optional[int]] = mapped_column(
        Integer, nullable=True
    )
    quote_sent_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    expires_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False
    )  # = created_at + 48h (BR-CREQ-003)
    responded_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "length(problem_description) <= 1000",
            name="ck_quote_requests_description_length",
        ),
        CheckConstraint(
            "delivery_mode IN ('self_dropoff','pickup')",
            name="ck_quote_requests_delivery_mode",
        ),
        CheckConstraint(
            "status IN ('pending','quote_sent','approved','declined','expired')",
            name="ck_quote_requests_status",
        ),
        Index("idx_quote_requests_vehicle_status", "vehicle_id", "status"),
        Index("idx_quote_requests_provider", "provider_id", "status"),
        # Expiry job query
        Index(
            "idx_quote_requests_expiry",
            "expires_at",
            "status",
            postgresql_where=text("status IN ('pending','quote_sent')"),
        ),
    )
