"""
Discovery schemas — MOD-010, MOD-022.

DTOs for provider search, public profiles, slot availability,
and AI-powered search (MOD-022).
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Optional, Literal

from pydantic import BaseModel, Field


# ── Search parameters ────────────────────────────────────────────────


class SearchProvidersParams(BaseModel):
    """Query parameters for GET /providers.

    SPECS §4.7: public search with city, query, service_type, rating,
    vehicle_type, availability, and proximity filters.
    """

    city: Optional[str] = None
    query: Optional[str] = None  # free-text search on business_name
    service_type: Optional[str] = None  # filter by service category name
    min_rating: Optional[float] = Field(None, ge=0, le=5)
    vehicle_type: Optional[Literal["car", "two_wheeler"]] = None
    available_today: bool = False
    available_this_week: bool = False
    lat: Optional[float] = Field(None, ge=-90, le=90)  # for haversine proximity sort
    lng: Optional[float] = Field(None, ge=-180, le=180)
    page: int = Field(1, ge=1)
    page_size: int = Field(20, ge=1, le=100)


# ── Provider public profile ─────────────────────────────────────────


class ProviderSearchResult(BaseModel):
    """Provider in search results."""

    id: int
    business_name: str
    address: str
    city: str
    lat: Optional[Decimal] = None
    lng: Optional[Decimal] = None
    description: Optional[str] = None
    photos: Optional[list] = None
    bay_count: int = 1
    pickup_enabled: bool = False
    pickup_radius_km: int = 10
    rating_score: Decimal = Decimal("0.00")
    review_count: int = 0
    ranking_score: float = 0.0
    distance_km: Optional[float] = None  # populated when lat/lng provided
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


class ProviderDetailPublic(BaseModel):
    """Full public provider profile — returned by GET /providers/{id}."""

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


# ── Time slots ───────────────────────────────────────────────────────


class TimeSlot(BaseModel):
    """Slot availability — returned by GET /providers/{id}/slots.

    SPECS §4.7: computed on-the-fly from working hours and bookings.
    """

    time: str  # "09:00", "10:00" etc.
    available: bool
    reason: Optional[str] = None  # "advance_window" | "fully_booked" | "blocked_date"


# ── AI Search (MOD-022) ─────────────────────────────────────────────


class AISearchRequest(BaseModel):
    """POST /providers/ai-search request body.

    §6.5: Customer-only endpoint for natural language provider search.
    """

    query: str = Field(..., min_length=2, max_length=500)
    vehicle_id: Optional[int] = None  # null if no-vehicle flow
    vehicle_hint: Optional[str] = Field(None, max_length=200)  # only if vehicle_id is null
    city: str = Field(..., min_length=1, max_length=100)


class AISearchProviderItem(BaseModel):
    """Single provider in AI search results."""

    id: int
    name: str
    rating: float
    distance_km: Optional[float] = None
    services: list[str] = []
    ai_summary: Optional[str] = None
    has_ai_summary: bool = False


class AISearchResponse(BaseModel):
    """POST /providers/ai-search response.

    §6.5: Includes ranked providers, optional reasoning, and session ID.
    """

    providers: list[AISearchProviderItem] = []
    reasoning: Optional[str] = None
    show_reasoning: bool = False
    fallback_used: bool = False
    search_session_id: Optional[int] = None
