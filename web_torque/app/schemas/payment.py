"""
Payment schemas — MOD-004.

DTOs for Razorpay order creation responses and payment event queries.
ARCH-005: All monetary values as Decimal (never float).
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel


class PaymentOrderResponse(BaseModel):
    """Returned when a Razorpay order is created for the client-side checkout."""

    razorpay_order_id: str
    amount: Decimal
    currency: str = "INR"


class PaymentEventResponse(BaseModel):
    """Public representation of a PaymentEvent record."""

    id: int
    gateway_event_id: str
    event_type: str
    booking_id: Optional[int] = None
    amount: Decimal
    status: str
    processed_at: datetime

    model_config = {"from_attributes": True}


class ReconciliationAlertResponse(BaseModel):
    """Public representation of a ReconciliationAlert record."""

    id: int
    alert_type: str
    booking_id: Optional[int] = None
    gateway_ref: Optional[str] = None
    description: str
    status: str
    resolved_at: Optional[datetime] = None
    created_at: datetime

    model_config = {"from_attributes": True}
