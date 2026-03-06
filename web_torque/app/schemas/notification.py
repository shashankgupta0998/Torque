"""
Notification schemas — MOD-014, SPECS §4.11.

NotificationResponse and UnreadCountResponse DTOs for the notifications API.
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict


class NotificationResponse(BaseModel):
    """Single notification — GET /notifications list item."""

    id: int
    user_id: int
    event_type: str
    title: str
    body: str
    booking_id: Optional[int] = None
    is_read: bool
    read_at: Optional[datetime] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class UnreadCountResponse(BaseModel):
    """GET /notifications/unread-count — polling target (30 s interval)."""

    count: int
