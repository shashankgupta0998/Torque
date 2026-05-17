"""
Customer schemas — MOD-007.

DTOs for customer profile, address management, and booking listing.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Optional, Literal

from pydantic import BaseModel, Field


# ── Customer profile ──────────────────────────────────────────────────


class CustomerProfile(BaseModel):
    """Customer profile — returned by GET /customers/me."""

    id: int
    name: str
    email: str
    role: str
    kyc_status: Optional[str] = None
    is_email_verified: bool = False
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


class UpdateCustomerProfileDTO(BaseModel):
    """Request for PUT /customers/me."""

    name: Optional[str] = Field(None, min_length=1, max_length=100)


# ── Addresses ─────────────────────────────────────────────────────────


class AddressDTO(BaseModel):
    """Request for POST /customers/me/addresses."""

    label: str = Field(..., min_length=1, max_length=50)  # e.g. "Home", "Work"
    address_line1: str = Field(..., min_length=1, max_length=500)
    address_line2: Optional[str] = Field(None, max_length=500)
    city: str = Field(..., min_length=1, max_length=100)
    state: str = Field(..., min_length=1, max_length=100)
    pincode: str = Field(..., min_length=6, max_length=6)
    lat: Optional[float] = None
    lng: Optional[float] = None


class AddressResponse(BaseModel):
    """Address representation."""

    id: int
    customer_id: int
    label: str
    address_line1: str
    address_line2: Optional[str] = None
    city: str
    state: str
    pincode: str
    lat: Optional[float] = None
    lng: Optional[float] = None
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Vehicle response (from existing kyc schemas) ─────────────────────


class VehicleListResponse(BaseModel):
    """Vehicle in list view — excludes rc_owner_name (BR-VEH-011)."""

    id: int
    customer_id: int
    registration_number: str
    make: str
    model: str
    year: int
    fuel_type: Literal["petrol", "diesel", "electric", "cng"] = "petrol"
    vehicle_type: Literal["car", "two_wheeler"] = "car"
    terrain_profile: str | None = None
    monthly_km_band: str | None = None
    verification_source: str = "digilocker"
    verification_status: str = "verified"
    rc_expiry_date: Optional[date] = None
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Booking list response ────────────────────────────────────────────


class BookingListItem(BaseModel):
    """Booking summary for customer listing."""

    id: int
    provider_id: int
    vehicle_id: int
    service_id: Optional[int] = None
    booking_type: Optional[str] = None
    status: str
    delivery_mode: Optional[str] = None
    scheduled_at: datetime
    booking_fee: Decimal
    repair_cost: Decimal
    created_at: datetime

    model_config = {"from_attributes": True}
