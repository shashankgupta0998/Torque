"""
Service schemas — MOD-009.

DTOs for service categories, service CRUD, and service listings.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Optional, Literal

from pydantic import BaseModel, Field


# ── Service Category ──────────────────────────────────────────────────


class ServiceCategoryResponse(BaseModel):
    """Service category representation."""

    id: int
    name: str
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Service Listing (public) ─────────────────────────────────────────


class ServiceListing(BaseModel):
    """Public service listing — returned by GET /providers/{id}/services.

    Visible to all users (no auth required).
    """

    id: int
    provider_id: int
    category_id: int
    category_name: Optional[str] = None
    name: str
    description: Optional[str] = None
    price: Decimal
    estimated_duration_mins: int
    vehicle_types: Optional[str] = None  # "car" | "two_wheeler" | "both"
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Service CRUD (provider portal) ──────────────────────────────────


class CreateServiceDTO(BaseModel):
    """Request for POST /provider/services."""

    category_id: int
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    price: Decimal = Field(..., ge=0)
    estimated_duration_mins: int = Field(..., ge=1)
    vehicle_types: Optional[Literal["car", "two_wheeler", "both"]] = "both"


class UpdateServiceDTO(BaseModel):
    """Request for PUT /provider/services/{id}."""

    name: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = None
    price: Optional[Decimal] = Field(None, ge=0)
    estimated_duration_mins: Optional[int] = Field(None, ge=1)
    vehicle_types: Optional[Literal["car", "two_wheeler", "both"]] = None
    status: Optional[Literal["active", "inactive"]] = None


class ServiceResponse(BaseModel):
    """Service representation for provider portal."""

    id: int
    provider_id: int
    category_id: int
    name: str
    description: Optional[str] = None
    price: Decimal
    estimated_duration_mins: int
    vehicle_types: Optional[str] = None
    status: str
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = {"from_attributes": True}
