"""
Review schemas — MOD-015, SPECS §4.12.

CreateReviewDTO, ReviewResponse, ReportReviewDTO, AdminReviewActionDTO.
BR-REV-004: Rating 1-5 (required), comment max 500 chars.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class CreateReviewDTO(BaseModel):
    """POST /reviews — customer submits a review.

    BR-REV-001: booking must be completed.
    BR-REV-002: one review per booking+reviewee (unique constraint).
    BR-REV-004: rating 1-5, comment max 500 chars.
    """

    booking_id: int
    reviewee_type: Literal["provider", "driver"]
    reviewee_id: int
    rating: int = Field(..., ge=1, le=5)
    comment: Optional[str] = Field(None, max_length=500)


class ReviewResponse(BaseModel):
    """Review detail — returned from all review endpoints."""

    id: int
    booking_id: int
    customer_id: int
    reviewee_type: str
    reviewee_id: int
    rating: int
    comment: Optional[str] = None
    status: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ReportReviewDTO(BaseModel):
    """POST /reviews/{id}/report — provider/driver reports a review."""

    reason: str = Field(..., max_length=500)


class AdminReviewActionDTO(BaseModel):
    """PUT /admin/reviews/{id} — admin publish or remove a review."""

    action: Literal["publish", "remove"]
