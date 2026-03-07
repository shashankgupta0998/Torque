"""
Scrape pipeline schemas — MOD-023A (TASK-V1.1-011)

Request/response models for admin scrape queue and vehicle document endpoints.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field


# ── Vehicle Document schemas ─────────────────────────────────────────


class VehicleDocumentResponse(BaseModel):
    """Response schema for a vehicle document."""

    id: int
    make: str
    model: str
    year: int | None
    fuel_type: str | None
    doc_type: str
    content: dict[str, Any]
    status: str
    version: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class VehicleDocumentCreateDTO(BaseModel):
    """Request schema for creating a vehicle document manually."""

    make: str = Field(..., max_length=100)
    model: str = Field(..., max_length=100)
    year: int | None = None
    fuel_type: str | None = Field(None, max_length=50)
    content: dict[str, Any]


class VehicleDocumentUpdateDTO(BaseModel):
    """Request schema for updating a vehicle document."""

    content: dict[str, Any] | None = None
    status: str | None = Field(None, pattern="^(active|archived)$")


# ── Scrape Approval Queue schemas ────────────────────────────────────


class ScrapeQueueItemResponse(BaseModel):
    """Response schema for a scrape approval queue item."""

    id: int
    vehicle_document_id: int | None
    source_id: int
    fingerprint_id: int
    diff_data: dict[str, Any]
    full_data: dict[str, Any]
    status: str
    admin_notes: str | None
    reviewed_by: int | None
    reviewed_at: datetime | None
    created_at: datetime

    # Enriched from source join
    make: str | None = None
    model: str | None = None
    year: int | None = None
    source_type: str | None = None
    source_url: str | None = None

    model_config = {"from_attributes": True}


class ScrapeQueueActionDTO(BaseModel):
    """Request schema for approve/reject actions on a queue item."""

    action: str = Field(..., pattern="^(approve|reject)$")
    admin_notes: str | None = None
    edited_data: dict[str, Any] | None = None  # Admin inline edits before approve


# ── Scrape Source schemas ────────────────────────────────────────────


class ScrapeSourceResponse(BaseModel):
    """Response schema for a scrape source."""

    id: int
    make: str
    model: str
    year: int | None
    fuel_type: str | None
    source_type: str
    url: str
    is_active: bool
    last_scraped_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}
