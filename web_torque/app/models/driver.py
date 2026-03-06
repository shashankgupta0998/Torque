"""
DriverTask model — SPECS §7.1
Driver pickup/drop-off workflow — 6 status values starting at 'assigned'.
BR-DKYC-014: Driver must have overall_status='cleared' before assignment.
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
)
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class DriverTask(Base):
    __tablename__ = "driver_tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    booking_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("bookings.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )  # PRD §25.1 — one task per booking
    driver_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(40), nullable=False, default="assigned"
    )
    assigned_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('assigned','en_route_to_customer','vehicle_picked_up',"
            "'delivered_to_garage','en_route_return','returned_to_customer')",
            name="ck_driver_tasks_status",
        ),
        Index("idx_driver_tasks_booking", "booking_id", unique=True),
        Index("idx_driver_tasks_driver_status", "driver_id", "status"),
    )
