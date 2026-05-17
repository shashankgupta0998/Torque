"""Maintenance knowledge-base models — MOD-025 (SPECS §19.3).

MaintenanceSchedule: the manufacturer baseline. Type A = make+model+year
specific; Type B = year NULL (general). The rules engine (#16) resolves a
vehicle against these. Schedule data is human-sourced (HITL) — never generated.
"""
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    func,
)
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class MaintenanceSchedule(Base):
    """Manufacturer baseline service schedule for a task (SPECS §19.3)."""

    __tablename__ = "maintenance_schedules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    vehicle_type: Mapped[str] = mapped_column(String(20), nullable=False)
    make: Mapped[str] = mapped_column(String(100), nullable=False)
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    # NULL year → Type B (general); a set year → Type A (specific)
    year: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    task_code: Mapped[str] = mapped_column(String(50), nullable=False)
    task_label: Mapped[str] = mapped_column(String(150), nullable=False)
    normal_interval_km: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    normal_interval_months: Mapped[Optional[int]] = mapped_column(
        Integer, nullable=True
    )
    severe_interval_km: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    severe_interval_months: Mapped[Optional[int]] = mapped_column(
        Integer, nullable=True
    )
    typical_cost_min: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(12, 2), nullable=True
    )
    typical_cost_max: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(12, 2), nullable=True
    )
    source_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("knowledge_sources.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "vehicle_type IN ('car','two_wheeler')",
            name="ck_maintenance_schedules_vehicle_type",
        ),
        Index(
            "idx_maintenance_schedules_lookup",
            "vehicle_type", "make", "model", "year",
        ),
    )
