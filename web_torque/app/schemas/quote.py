"""
Quote request schemas — SPECS §4.9, §6.7.

CreateQuoteRequestDTO, QuoteRequestResponse, QuoteRespondDTO,
QuoteApproveResponse, S3UploadRequestDTO.
"""

from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
from typing import Literal, Optional

from pydantic import BaseModel, Field


class CreateQuoteRequestDTO(BaseModel):
    """POST /quote-requests — SPECS §4.9.

    BR-CREQ-001: One active quote request per vehicle at a time.
    BR-CREQ-002: problem_description max 1000 chars.
    BR-CREQ-003: Expires 48h after creation.
    """

    provider_id: int
    vehicle_id: int
    problem_description: str = Field(..., max_length=1000)
    preferred_date: date
    preferred_time: time
    delivery_mode: Literal["self_dropoff", "pickup"] = "self_dropoff"


class QuoteRequestResponse(BaseModel):
    """Quote request response — full detail."""

    id: int
    customer_id: int
    provider_id: int
    vehicle_id: int
    problem_description: str
    attachment_urls: list[str] | None = None
    preferred_date: date
    preferred_time: time
    delivery_mode: str | None
    status: str
    quoted_price: Decimal | None
    quoted_duration_mins: int | None
    quote_sent_at: datetime | None
    expires_at: datetime
    responded_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


class QuoteRespondDTO(BaseModel):
    """POST /quote-requests/{id}/respond — provider responds with price.

    BR-CREQ-004: Once responded, price cannot be revised.
    """

    quoted_price: Decimal = Field(..., gt=0)
    quoted_duration_mins: int = Field(..., gt=0)


class QuoteApproveResponse(BaseModel):
    """POST /quote-requests/{id}/approve response.

    BR-CREQ-005: Triggers Razorpay Booking Fee order.
    """

    razorpay_order_id: str
    amount: Decimal


class S3UploadRequestDTO(BaseModel):
    """POST /quote-requests/{id}/s3-upload-url.

    BR-CREQ-002: Up to 5 photo attachments via pre-signed URL.
    """

    filename: str
    content_type: str
