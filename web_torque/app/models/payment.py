"""
PaymentEvent and ReconciliationAlert models — SPECS §7.1
ARCH-016: gateway_event_id is the idempotency key for webhooks.
BR-PAY-003: Webhook idempotency via gateway_event_id UNIQUE check.
"""
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class PaymentEvent(Base):
    """Razorpay webhook idempotency store — PRD §11.2"""

    __tablename__ = "payment_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    gateway_event_id: Mapped[str] = mapped_column(
        String(100), nullable=False, unique=True
    )  # Razorpay payment_id — globally unique (ARCH-016)
    event_type: Mapped[str] = mapped_column(
        String(50), nullable=False
    )  # "payment.captured" | "payment.failed" | "refund.processed"
    booking_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("bookings.id", ondelete="SET NULL"),
        nullable=True,
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    processed_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )
    raw_payload: Mapped[dict] = mapped_column(JSONB, nullable=False)

    __table_args__ = (
        Index("idx_payment_events_gateway", "gateway_event_id", unique=True),
        Index("idx_payment_events_booking", "booking_id"),
    )


class ReconciliationAlert(Base):
    """Daily reconciliation mismatches — PRD §11.5, Impl Plan Area 3"""

    __tablename__ = "reconciliation_alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    alert_type: Mapped[str] = mapped_column(String(50), nullable=False)
    booking_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("bookings.id", ondelete="SET NULL"),
        nullable=True,
    )
    gateway_ref: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="open")
    resolved_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('open','resolved')",
            name="ck_reconciliation_alerts_status",
        ),
        Index("idx_reconciliation_alerts_status", "status", "created_at"),
    )
