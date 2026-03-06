"""
ServiceCategory and Service models — SPECS §7.1
HDQ-012: service_categories.name UNIQUE.
HDQ-013: services.category_id NOT NULL.
HDQ-014: UNIQUE(provider_id, name) on services.
HDQ-015: services.updated_at added.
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
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class ServiceCategory(Base):
    __tablename__ = "service_categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # HDQ-012: UNIQUE added
    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(20), default="active")
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )

    # ── Relationships ─────────────────────────────────────────────────
    services: Mapped[list["Service"]] = relationship(back_populates="category")

    __table_args__ = (
        CheckConstraint(
            "status IN ('active','inactive')",
            name="ck_service_categories_status",
        ),
    )


class Service(Base):
    __tablename__ = "services"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    provider_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("service_providers.id"),
        nullable=False,
    )
    # HDQ-013: NOT NULL
    category_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("service_categories.id"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    price: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False
    )  # INR — NEVER Float (RULE-DB-001)
    estimated_duration_mins: Mapped[int] = mapped_column(Integer, nullable=False)
    vehicle_types: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="active")
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )
    # HDQ-015: updated_at added
    updated_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), onupdate=func.now()
    )

    # ── Relationships ─────────────────────────────────────────────────
    provider: Mapped["ServiceProvider"] = relationship(  # noqa: F821
        back_populates="services"
    )
    category: Mapped["ServiceCategory"] = relationship(back_populates="services")

    __table_args__ = (
        CheckConstraint(
            "vehicle_types IN ('car','two_wheeler','both')",
            name="ck_services_vehicle_types",
        ),
        CheckConstraint(
            "status IN ('active','inactive')",
            name="ck_services_status",
        ),
        # HDQ-014: prevent duplicate service names per provider
        UniqueConstraint("provider_id", "name", name="uq_services_provider_name"),
        Index("idx_services_provider", "provider_id", "status"),
    )
