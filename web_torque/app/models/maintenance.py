"""Maintenance knowledge-base models — MOD-025 (SPECS §19.3).

MaintenanceSchedule: the manufacturer baseline. Type A = make+model+year
specific; Type B = year NULL (general). The rules engine (#16) resolves a
vehicle against these. Schedule data is human-sourced (HITL) — never generated.

MaintenanceRule: expert-authored override layered on the baseline (ARCH-027).
Each row is one immutable version of a logical rule; an edit supersedes the
active row and inserts version+1.
"""
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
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


class MaintenanceRule(Base):
    """Expert override layered on the manufacturer baseline (ARCH-027).

    A rule either flips a task to `not_needed` (the anti-upsell outcome) or
    replaces its service intervals — always with a stated `reason`. Each row
    is one immutable version of a logical rule keyed by
    (vehicle_type, make, model, year, task_code); an edit supersedes the
    active row and inserts version+1. Only the `expert` role writes rules.
    """

    __tablename__ = "maintenance_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    vehicle_type: Mapped[str] = mapped_column(String(20), nullable=False)
    make: Mapped[str] = mapped_column(String(100), nullable=False)
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    # NULL year → Type B (general); a set year → Type A (specific)
    year: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    task_code: Mapped[str] = mapped_column(String(50), nullable=False)
    is_not_needed: Mapped[bool] = mapped_column(
        Boolean, server_default=text("false"), nullable=False
    )
    override_interval_km: Mapped[Optional[int]] = mapped_column(
        Integer, nullable=True
    )
    override_interval_months: Mapped[Optional[int]] = mapped_column(
        Integer, nullable=True
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    # active = the live version; superseded = replaced by an edit; retired
    status: Mapped[str] = mapped_column(
        String(20), server_default="active", nullable=False
    )
    created_by: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "vehicle_type IN ('car','two_wheeler')",
            name="ck_maintenance_rules_vehicle_type",
        ),
        CheckConstraint(
            "status IN ('active','retired','superseded')",
            name="ck_maintenance_rules_status",
        ),
        Index(
            "idx_maintenance_rules_lookup",
            "vehicle_type", "make", "model", "status",
        ),
    )


class MaintenanceInsight(Base):
    """A precomputed proactive maintenance insight for one task (SPECS §19.4).

    Written per-vehicle by a scheduled Celery job (ARCH-021): the rules engine
    decides `status`/intervals; a cheap-tier model renders `recommendation` and
    `reason`. One row per (vehicle, task); the job replaces a vehicle's rows
    wholesale on each run.
    """

    __tablename__ = "maintenance_insights"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    vehicle_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("vehicles.id", ondelete="CASCADE"), nullable=False
    )
    task_code: Mapped[str] = mapped_column(String(50), nullable=False)
    task_label: Mapped[str] = mapped_column(String(150), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    schedule_variant: Mapped[str] = mapped_column(String(20), nullable=False)
    recommendation: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    interval_km: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    interval_months: Mapped[Optional[int]] = mapped_column(
        Integer, nullable=True
    )
    generated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('due','due_soon','not_due','not_needed')",
            name="ck_maintenance_insights_status",
        ),
        UniqueConstraint(
            "vehicle_id", "task_code",
            name="uq_maintenance_insights_vehicle_task",
        ),
        Index("idx_maintenance_insights_vehicle", "vehicle_id"),
    )
