"""
Invoice and MonthlyInvoice models — SPECS §7.1
HDQ-016: invoice_number added to both tables.
BR-GST-003/004: booking_fee_gst_amount snapshotted, never recomputed.
BR-PAY-007: Monthly invoices idempotent via UNIQUE(provider_id, month, year).
"""
from datetime import date, datetime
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
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Invoice(Base):
    """Per-booking invoice — generated when ops_manager transitions to 'ready'."""

    __tablename__ = "invoices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    booking_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("bookings.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )
    # HDQ-016: invoice_number added for GST compliance
    invoice_number: Mapped[str] = mapped_column(
        String(50), nullable=False, unique=True
    )
    repair_cost: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    booking_fee: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    booking_fee_gst_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, server_default="0"
    )  # BR-GST-004
    total_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False
    )  # repair_cost + booking_fee + GST
    additional_issue_note: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True
    )  # populated when updated quote rejected/expired (BR-UPDQ-005)
    payment_mode: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    issued_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )
    paid_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )

    __table_args__ = (
        CheckConstraint(
            "payment_mode IN ('online','at_garage')",
            name="ck_invoices_payment_mode",
        ),
    )


class MonthlyInvoice(Base):
    """Torqe → Provider monthly platform fee invoice — SPECS §7.1"""

    __tablename__ = "monthly_invoices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    provider_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("service_providers.id"),
        nullable=False,
    )
    month: Mapped[int] = mapped_column(Integer, nullable=False)
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    total_bookings: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    slab_applied: Mapped[Optional[dict]] = mapped_column(
        JSONB, nullable=True
    )  # snapshot of slab at generation time
    # HDQ-016: invoice_number added for GST compliance
    invoice_number: Mapped[str] = mapped_column(
        String(50), nullable=False, unique=True
    )
    invoice_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=0
    )
    gst_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=0
    )  # BR-GST-010
    total_amount_with_gst: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=0
    )  # BR-GST-011
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    grace_extended_until: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    settled_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "month >= 1 AND month <= 12",
            name="ck_monthly_invoices_month",
        ),
        CheckConstraint(
            "status IN ('pending','settled','overdue','suspended')",
            name="ck_monthly_invoices_status",
        ),
        # Celery job idempotency (PRD §25.1)
        UniqueConstraint("provider_id", "month", "year", name="uq_monthly_invoices_provider_period"),
        Index("idx_monthly_invoices_status_due", "status", "due_date"),
    )
