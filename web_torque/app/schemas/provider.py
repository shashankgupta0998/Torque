"""
Provider schemas — MOD-008.

DTOs for provider profile, search, staff management, and provider setup.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field


# ── Provider public profile (for discovery) ──────────────────────────


class ProviderPublicProfile(BaseModel):
    """Public provider representation — returned by GET /providers/{id}."""

    id: int
    business_name: str
    address: str
    city: str
    lat: Optional[Decimal] = None
    lng: Optional[Decimal] = None
    description: Optional[str] = None
    photos: Optional[list] = None
    working_hours: Optional[dict] = None
    blocked_dates: Optional[list] = None
    gst_number: Optional[str] = None
    bay_count: int = 1
    pickup_radius_km: int = 10
    pickup_enabled: bool = False
    rating_score: Decimal = Decimal("0.00")
    review_count: int = 0
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Provider profile update ──────────────────────────────────────────


class ProviderProfileUpdateDTO(BaseModel):
    """Request for PUT /provider/profile."""

    business_name: Optional[str] = Field(None, min_length=1, max_length=255)
    address: Optional[str] = Field(None, min_length=1, max_length=500)
    city: Optional[str] = Field(None, min_length=1, max_length=100)
    description: Optional[str] = None
    photos: Optional[list] = None  # up to 10 S3 URLs
    pickup_radius_km: Optional[int] = Field(None, ge=1, le=100)
    gst_number: Optional[str] = Field(None, max_length=20)


class ProviderWorkingHoursDTO(BaseModel):
    """Request for PUT /provider/working-hours."""

    working_hours: dict  # {mon: {open: "09:00", close: "18:00"}, sun: null, ...}


class ProviderBlockedDatesDTO(BaseModel):
    """Request for PUT /provider/blocked-dates."""

    blocked_dates: list[str]  # ["2026-12-25", ...]


class ProviderBayCountDTO(BaseModel):
    """Request for PUT /provider/bay-count.

    BR-SLOT-004: bay_count set by Provider Owner only.
    """

    bay_count: int = Field(..., ge=1, le=50)


class ProviderPickupToggleDTO(BaseModel):
    """Request for PUT /provider/pickup.

    Provider must accept insurance declaration before enabling pickup.
    """

    enabled: bool
    insurance_accepted: bool = False  # Must be True when enabling


# ── Provider staff management ─────────────────────────────────────────


class CreateStaffDTO(BaseModel):
    """Request for POST /provider/staff."""

    name: str = Field(..., min_length=1, max_length=100)
    email: str  # EmailStr
    phone: str = Field(..., min_length=10, max_length=15)
    role: str = Field(
        ...,
        pattern="^(provider_pricing_manager|provider_operations_manager|driver)$",
    )


class StaffResponse(BaseModel):
    """Staff member representation."""

    id: int
    name: str
    email: str
    role: str
    status: str
    must_change_password: bool = False
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Provider slab management ─────────────────────────────────────────


class ProviderSlabDTO(BaseModel):
    """Single slab entry."""

    bookings_from: int = Field(..., ge=0)
    bookings_to: Optional[int] = None
    fee_amount: Decimal = Field(..., ge=0)


class ReplaceSlabsDTO(BaseModel):
    """Request for POST /admin/providers/{id}/slabs.

    Full replace — not append.
    """

    slabs: list[ProviderSlabDTO] = Field(..., min_length=1)


class ProviderSlabResponse(BaseModel):
    """Slab representation."""

    id: int
    provider_id: int
    bookings_from: int
    bookings_to: Optional[int] = None
    fee_amount: Decimal
    created_at: datetime

    model_config = {"from_attributes": True}
