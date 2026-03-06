"""
Booking schemas — SPECS §4.8, §5.1.

CreateBookingDTO, BookingDetail, BookingSummary, UpdatedQuote DTOs,
CancellationRequest DTOs, InvoiceResponse.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, Field


class BookingStatus(str, Enum):
    """PRD §7.1 — canonical booking statuses only."""

    pending = "pending"
    confirmed = "confirmed"
    in_progress = "in_progress"
    awaiting_approval = "awaiting_approval"
    ready = "ready"
    completed = "completed"
    cancelled = "cancelled"


class CreateBookingDTO(BaseModel):
    """POST /bookings request body — SPECS §4.8.

    BR-BOOK-002: scheduled_at must be ≥ now_ist + 2h, rounded to next full hour.
    BR-BOOK-013: pickup_address AES-256 encrypted at rest.
    """

    provider_id: int
    service_id: int
    vehicle_id: int
    scheduled_at: datetime  # IST, must be >= now_ist + 2h, rounded to next full hour
    delivery_mode: Literal["self_dropoff", "pickup"]
    pickup_address: str | None = None  # required when delivery_mode=pickup
    pickup_time: datetime | None = None  # required when delivery_mode=pickup
    repair_payment_mode: Literal["online", "at_garage"] = "online"
    idempotency_key: str  # "{customer_id}:{provider_id}:{scheduled_at_epoch}"


class CreateBookingResponse(BaseModel):
    """POST /bookings response — returns Razorpay order for booking fee payment.

    BR-BOOK-001: Booking record created only after payment.captured webhook.
    """

    razorpay_order_id: str
    booking_draft_id: str  # idempotency key stored in Redis
    amount: Decimal
    currency: str = "INR"


class BookingDetail(BaseModel):
    """Full booking detail — GET /customers/me/bookings/{id}."""

    id: int
    customer_id: int
    provider_id: int
    vehicle_id: int
    service_id: int | None
    booking_type: str | None
    status: str
    delivery_mode: str | None
    pickup_time: datetime | None
    scheduled_at: datetime
    booking_fee: Decimal
    booking_fee_gst_amount: Decimal
    repair_cost: Decimal
    repair_payment_mode: str | None
    repair_payment_status: str
    booking_fee_refunded: bool
    idempotency_key: str
    version: int
    cancellation_reason: str | None
    cancelled_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime | None

    model_config = {"from_attributes": True}


class BookingSummary(BaseModel):
    """Booking summary for provider/admin list views."""

    id: int
    customer_id: int
    provider_id: int
    vehicle_id: int
    service_id: int | None
    booking_type: str | None
    status: str
    delivery_mode: str | None
    scheduled_at: datetime
    booking_fee: Decimal
    repair_cost: Decimal
    repair_payment_mode: str | None
    repair_payment_status: str
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Action DTOs ──────────────────────────────────────────────────────


class CancelBookingDTO(BaseModel):
    """POST /bookings/{id}/cancel."""

    reason: str | None = None


class RejectBookingDTO(BaseModel):
    """POST /bookings/{id}/reject."""

    reason: str


class UpdateBookingStatusDTO(BaseModel):
    """PUT /bookings/{id}/status."""

    status: str  # target status from BookingStatus enum


# ── Updated Quotes (mid-repair) ─────────────────────────────────────


class UpdatedQuoteDTO(BaseModel):
    """POST /bookings/{id}/updated-quote — SPECS §6.6.

    BR-UPDQ-001: Only while booking.status = in_progress.
    BR-UPDQ-002: Only one pending per booking.
    """

    issue_description: str = Field(..., max_length=1000)
    extra_cost: Decimal = Field(..., gt=0)


class UpdatedQuoteResponse(BaseModel):
    """Updated quote response."""

    id: int
    booking_id: int
    provider_id: int
    issue_description: str
    extra_cost: Decimal
    status: str
    sent_at: datetime
    expires_at: datetime
    responded_at: datetime | None

    model_config = {"from_attributes": True}


class UpdatedQuoteRespondDTO(BaseModel):
    """POST /bookings/{id}/updated-quote/respond."""

    action: Literal["approve", "reject"]


# ── Repair Payment ──────────────────────────────────────────────────


class RepairPaymentResponse(BaseModel):
    """POST /bookings/{id}/payment response."""

    razorpay_order_id: str
    amount: Decimal


# ── Cancellation Requests ───────────────────────────────────────────


class CancellationRequestDTO(BaseModel):
    """POST /provider/bookings/{id}/cancellation-request."""

    reason: str


class CancellationRequestResponse(BaseModel):
    """Cancellation request detail."""

    id: int
    booking_id: int
    provider_id: int
    reason: str
    status: str
    admin_note: str | None
    reviewed_by: int | None
    reviewed_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


class AdminCancellationActionDTO(BaseModel):
    """PUT /admin/bookings/{id}/cancellation-request."""

    action: Literal["approve", "reject"]
    note: str | None = None


# ── Invoice ─────────────────────────────────────────────────────────


class InvoiceResponse(BaseModel):
    """Invoice response — POST /bookings/{id}/invoice."""

    id: int
    booking_id: int
    invoice_number: str
    repair_cost: Decimal
    booking_fee: Decimal
    booking_fee_gst_amount: Decimal
    total_amount: Decimal
    additional_issue_note: str | None
    payment_mode: str | None
    issued_at: datetime
    paid_at: datetime | None

    model_config = {"from_attributes": True}
