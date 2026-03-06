"""
Booking, BookingStatusHistory, CancellationRequest — SPECS §7.1
HDQ-008: completed_at added to bookings.
HDQ-009: repair_payment_status keeps ('pending','paid') — no 'failed'.
HDQ-010: UNIQUE on both razorpay order ID columns.
ARCH-014: Optimistic locking via version column (BR-BOOK-011).
RULE-DB-007: booking_status_history is append-only.
"""
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.security import EncryptedString
from app.models.base import Base


class Booking(Base):
    __tablename__ = "bookings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    provider_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("service_providers.id", ondelete="RESTRICT"),
        nullable=False,
    )
    vehicle_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("vehicles.id", ondelete="RESTRICT"),
        nullable=False,
    )
    service_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("services.id"),
        nullable=True,
    )  # NULL for custom bookings
    booking_type: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    # Status — 7 values only; no "cancellation_requested" (PRD §7.1)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    delivery_mode: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    pickup_address: Mapped[Optional[str]] = mapped_column(
        EncryptedString, nullable=True
    )  # AES-256; required if pickup (BR-BOOK-013)
    pickup_time: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    scheduled_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False
    )

    # ── Financials — all snapshotted at creation ──────────────────────
    booking_fee: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False
    )  # snapshotted from PlatformConfig (BR-BOOK-009)
    booking_fee_gst_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, server_default=text("0")
    )  # snapshotted at creation — NEVER recomputed (BR-GST-003)
    repair_cost: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False
    )  # set at creation = service.price or quoted_price (BR-BOOK-008)
    repair_payment_mode: Mapped[Optional[str]] = mapped_column(
        String(20), nullable=True
    )  # online | at_garage
    # HDQ-009: stays 'pending' on payment failure — no 'failed' state
    repair_payment_status: Mapped[str] = mapped_column(
        String(20), default="pending"
    )
    booking_fee_refunded: Mapped[bool] = mapped_column(Boolean, default=False)
    # HDQ-010: UNIQUE on razorpay order IDs
    booking_fee_razorpay_order_id: Mapped[Optional[str]] = mapped_column(
        String(100), nullable=True, unique=True
    )
    repair_cost_razorpay_order_id: Mapped[Optional[str]] = mapped_column(
        String(100), nullable=True, unique=True
    )

    # ── Concurrency + idempotency ─────────────────────────────────────
    idempotency_key: Mapped[str] = mapped_column(
        String(200), nullable=False, unique=True
    )  # PRD §25.1
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1
    )  # optimistic locking (ARCH-014, BR-BOOK-011)

    # ── Driver assignment (pickup flow) ────────────────────────────────
    driver_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )  # Assigned driver for pickup (set by provider)
    driver_reminder_sent: Mapped[bool] = mapped_column(
        Boolean, default=False
    )  # Idempotency flag for pickup_reminder_driver task

    cancellation_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    cancelled_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    # HDQ-008: completed_at added for BR-REV-005 spam detection
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), onupdate=func.now()
    )

    # ── Relationships ─────────────────────────────────────────────────
    customer: Mapped["User"] = relationship(foreign_keys=[customer_id])  # noqa: F821
    provider: Mapped["ServiceProvider"] = relationship(  # noqa: F821
        foreign_keys=[provider_id]
    )
    vehicle: Mapped["Vehicle"] = relationship(foreign_keys=[vehicle_id])  # noqa: F821
    service: Mapped[Optional["Service"]] = relationship(  # noqa: F821
        foreign_keys=[service_id]
    )
    status_history: Mapped[list["BookingStatusHistory"]] = relationship(
        back_populates="booking"
    )
    cancellation_request: Mapped[Optional["CancellationRequest"]] = relationship(
        back_populates="booking", uselist=False
    )

    __table_args__ = (
        CheckConstraint(
            "booking_type IN ('standard','custom')",
            name="ck_bookings_booking_type",
        ),
        CheckConstraint(
            "status IN ('pending','confirmed','in_progress',"
            "'awaiting_approval','ready','completed','cancelled')",
            name="ck_bookings_status",
        ),
        CheckConstraint(
            "delivery_mode IN ('self_dropoff','pickup')",
            name="ck_bookings_delivery_mode",
        ),
        CheckConstraint(
            "repair_payment_mode IN ('online','at_garage')",
            name="ck_bookings_repair_payment_mode",
        ),
        CheckConstraint(
            "repair_payment_status IN ('pending','paid')",
            name="ck_bookings_repair_payment_status",
        ),
        Index("idx_bookings_idempotency", "idempotency_key", unique=True),
        Index("idx_bookings_provider_status", "provider_id", "status", "scheduled_at"),
        Index("idx_bookings_customer_status", "customer_id", "status"),
        Index("idx_bookings_scheduled_status", "scheduled_at", "status"),
        # Partial index for slot availability queries
        Index(
            "idx_bookings_slot_lookup",
            "provider_id",
            "scheduled_at",
            "status",
            postgresql_where=text("status != 'cancelled'"),
        ),
    )


class BookingStatusHistory(Base):
    """Append-only audit trail — RULE-DB-007: No UPDATE or DELETE ever."""

    __tablename__ = "booking_status_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    booking_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("bookings.id", ondelete="RESTRICT"),
        nullable=False,
    )
    from_status: Mapped[Optional[str]] = mapped_column(
        String(30), nullable=True
    )  # NULL for the first "pending" entry
    to_status: Mapped[str] = mapped_column(String(30), nullable=False)
    actor_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    actor_role: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )

    # ── Relationships ─────────────────────────────────────────────────
    booking: Mapped["Booking"] = relationship(back_populates="status_history")

    __table_args__ = (
        Index("idx_booking_status_history_booking", "booking_id", "created_at"),
    )


class CancellationRequest(Base):
    """Provider post-confirmation cancellation — SPECS §7.1, PRD §13."""

    __tablename__ = "cancellation_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    booking_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("bookings.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )
    provider_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("service_providers.id"),
        nullable=False,
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    admin_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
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

    # ── Relationships ─────────────────────────────────────────────────
    booking: Mapped["Booking"] = relationship(back_populates="cancellation_request")

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','approved','rejected')",
            name="ck_cancellation_requests_status",
        ),
        Index("idx_cancellation_requests_booking", "booking_id"),
        Index("idx_cancellation_requests_provider", "provider_id", "status"),
    )
