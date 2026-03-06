"""
Driver task schemas — SPECS §4.10, §5.2.

DriverTaskResponse, UpdateDriverTaskStatusDTO, AssignDriverDTO, ReassignDriverDTO.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel


class DriverTaskResponse(BaseModel):
    """Driver task detail response."""

    id: int
    booking_id: int
    driver_id: int
    status: str
    assigned_at: datetime
    completed_at: datetime | None

    model_config = {"from_attributes": True}


class UpdateDriverTaskStatusDTO(BaseModel):
    """PUT /driver/tasks/{id}/status — SPECS §5.2.

    Valid transitions per §5.2:
      assigned → en_route_to_customer
      en_route_to_customer → vehicle_picked_up
      vehicle_picked_up → delivered_to_garage
      delivered_to_garage → en_route_return (requires booking.status = ready)
      en_route_return → returned_to_customer
    """

    status: Literal[
        "en_route_to_customer",
        "vehicle_picked_up",
        "delivered_to_garage",
        "en_route_return",
        "returned_to_customer",
    ]


class AssignDriverDTO(BaseModel):
    """POST /provider/bookings/{id}/assign-driver.

    BR-DKYC-014: Driver must have overall_status = 'cleared'.
    """

    driver_id: int


class ReassignDriverDTO(BaseModel):
    """PUT /provider/bookings/{id}/reassign-driver.

    Can only reassign while task status = 'assigned'.
    """

    driver_id: int
