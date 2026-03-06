"""
Admin portal Pydantic DTOs — MOD-016 + MOD-017 + MOD-019 + MOD-020, SPECS SS4.14.

Schemas for monthly invoices, provider slabs, disputes, dispute messages,
provider management, booking management, platform config, audit trail,
and reconciliation alerts.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Optional

from pydantic import BaseModel, Field


# ── Monthly Invoices ─────────────────────────────────────────────────


class InvoiceListItem(BaseModel):
    """Per-booking invoice summary for admin list views."""

    id: int
    booking_id: int
    invoice_number: str
    repair_cost: Decimal
    booking_fee: Decimal
    booking_fee_gst_amount: Decimal
    total_amount: Decimal
    payment_mode: Optional[str] = None
    issued_at: datetime
    paid_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class MonthlyInvoiceResponse(BaseModel):
    """Torqe -> Provider monthly platform fee invoice response."""

    id: int
    provider_id: int
    month: int
    year: int
    total_bookings: int
    slab_applied: Optional[dict] = None
    invoice_number: str
    invoice_amount: Decimal
    gst_amount: Decimal
    total_amount_with_gst: Decimal
    due_date: date
    grace_extended_until: Optional[date] = None
    status: str
    settled_at: Optional[datetime] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class SettleInvoiceDTO(BaseModel):
    """Body for PUT /admin/invoices/{id}/settle."""

    note: Optional[str] = None


class ExtendGraceDTO(BaseModel):
    """Body for PUT /admin/invoices/{id}/extend-grace."""

    new_due_date: date
    note: str = Field(..., min_length=1)


# ── Provider Slabs ───────────────────────────────────────────────────


class SlabEntry(BaseModel):
    """Single slab entry within ProviderSlabDTO."""

    min_bookings: int
    max_bookings: Optional[int] = None
    fee_per_booking: Decimal


class ProviderSlabDTO(BaseModel):
    """Body for POST /admin/providers/{id}/slabs — full slab replacement."""

    slabs: list[SlabEntry]


# ── Disputes ─────────────────────────────────────────────────────────


class DisputeResponse(BaseModel):
    """Dispute detail response."""

    id: int
    booking_id: int
    raised_by_user_id: int
    raised_by_role: str
    description: str
    status: str
    resolution: Optional[str] = None
    resolved_by: Optional[int] = None
    created_at: datetime
    resolved_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class CreateDisputeDTO(BaseModel):
    """Body for POST /disputes."""

    booking_id: int
    description: str = Field(..., max_length=2000)


class UpdateDisputeDTO(BaseModel):
    """Body for PUT /admin/disputes/{id}."""

    status: Literal["under_review", "resolved"]
    resolution: Optional[str] = None


# ── Dispute Messages ─────────────────────────────────────────────────


class DisputeMessageDTO(BaseModel):
    """Body for POST /admin/disputes/{id}/message."""

    message: str = Field(..., max_length=2000)


class DisputeMessageResponse(BaseModel):
    """Dispute message response."""

    id: int
    dispute_id: int
    sender_id: int
    sender_role: str
    message: str
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Provider Management ─────────────────────────────────────────────


class CreateProviderDTO(BaseModel):
    """Body for POST /admin/providers."""

    email: str = Field(..., max_length=255)
    business_name: str = Field(..., max_length=255)
    address: str = Field(..., max_length=500)
    city: str = Field(..., max_length=100)
    phone: Optional[str] = None


class UpdateProviderDTO(BaseModel):
    """Body for PUT /admin/providers/{id}."""

    business_name: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    status: Optional[Literal["active", "inactive"]] = None
    verification_status: Optional[Literal["pending", "verified", "rejected", "suspended"]] = None
    note: str = Field(..., min_length=1)  # mandatory note for admin actions


class ProviderListResponse(BaseModel):
    """Provider summary for admin list views."""

    id: int
    user_id: int
    business_name: str
    city: str
    status: str
    verification_status: str
    invoice_status: str
    rating_score: Decimal
    review_count: int
    ranking_score: float
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Booking Management ──────────────────────────────────────────────


class BookingOverrideDTO(BaseModel):
    """Body for PUT /admin/bookings/{id}/status."""

    status: str
    note: str = Field(..., min_length=1)  # mandatory note for admin override


class AdminBookingResponse(BaseModel):
    """Booking detail for admin views — includes status_history."""

    id: int
    customer_id: int
    provider_id: int
    vehicle_id: int
    service_id: Optional[int] = None
    booking_type: Optional[str] = None
    status: str
    delivery_mode: Optional[str] = None
    scheduled_at: datetime
    booking_fee: Decimal
    booking_fee_gst_amount: Decimal
    repair_cost: Decimal
    repair_payment_status: str
    booking_fee_refunded: bool
    cancellation_reason: Optional[str] = None
    cancelled_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Platform Config ─────────────────────────────────────────────────


class PlatformConfigResponse(BaseModel):
    """Platform config key-value entry response."""

    id: int
    key: str
    value: str
    updated_by: Optional[int] = None
    updated_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class UpsertConfigDTO(BaseModel):
    """Body for PUT /admin/config."""

    key: str = Field(..., max_length=100)
    value: str
    note: str = Field(..., min_length=1)  # for AdminLog


# ── Admin Logs ──────────────────────────────────────────────────────


class AdminLogResponse(BaseModel):
    """Admin log entry response."""

    id: int
    admin_id: int
    action: str
    entity_type: str
    entity_id: int
    note: Optional[str] = None
    result: str
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Reconciliation Alerts ───────────────────────────────────────────


class ReconciliationAlertResponse(BaseModel):
    """Reconciliation alert response."""

    id: int
    alert_type: str
    booking_id: Optional[int] = None
    gateway_ref: Optional[str] = None
    description: str
    status: str
    resolved_at: Optional[datetime] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class ResolveAlertDTO(BaseModel):
    """Body for PUT /admin/reconciliation/{id}/resolve."""

    note: str = Field(..., min_length=1)


# ── Failed Jobs ─────────────────────────────────────────────────────


class FailedJobResponse(BaseModel):
    """Failed job entry response."""

    id: int
    job_name: str
    payload: dict
    error: str
    retry_count: int
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Provider Slab Response ──────────────────────────────────────────


class ProviderSlabResponse(BaseModel):
    """Provider slab entry response (for POST /admin/providers/{id}/slabs)."""

    min_bookings: int
    max_bookings: Optional[int] = None
    fee_per_booking: str


# ── Analytics Dashboard ─────────────────────────────────────────────


class PlatformMetrics(BaseModel):
    active_providers: int
    active_customers: int
    total_bookings: int


class RevenueMetrics(BaseModel):
    total_platform_fee_collected: str
    avg_repair_cost: str
    avg_booking_fee: str


class Bookings30dMetrics(BaseModel):
    completed: int
    cancelled: int
    created: int
    completion_rate_pct: float


class ProviderMetrics(BaseModel):
    suspended_count: int
    avg_rating: str
    with_pending_invoices: int


class PaymentMetrics(BaseModel):
    successful_count: int
    failed_count: int
    refunded_amount: str


class QualityMetrics(BaseModel):
    avg_customer_rating: str
    disputes_open: int
    disputes_resolved_30d: int


class SystemMetrics(BaseModel):
    failed_jobs_count: int
    reconciliation_alerts_open: int


class AnalyticsDashboard(BaseModel):
    """Top-level analytics dashboard response."""

    platform: PlatformMetrics
    revenue: RevenueMetrics
    bookings_30d: Bookings30dMetrics
    providers: ProviderMetrics
    payments: PaymentMetrics
    quality: QualityMetrics
    system: SystemMetrics


class AnalyticsDashboardResponse(BaseModel):
    """Wrapper for GET /admin/analytics response."""

    data: AnalyticsDashboard
