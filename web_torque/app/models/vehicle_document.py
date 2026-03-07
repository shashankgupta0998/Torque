"""
VehicleDocument model — MOD-023A / MOD-023B

Knowledge base for the Vehicle Maintenance Agent.
Type A: specific (make + model + year).
Type B: general (make + model, year = NULL) — fallback.

RULE-V1.1-008: Agent only queries rows where status = 'active'.
"""
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import (
    CheckConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class VehicleDocument(Base):
    __tablename__ = "vehicle_documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    make: Mapped[str] = mapped_column(String(100), nullable=False)
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    year: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    fuel_type: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    doc_type: Mapped[str] = mapped_column(
        String(10), nullable=False, server_default="type_a"
    )
    content: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="active"
    )
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("1")
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "doc_type IN ('type_a','type_b')",
            name="ck_vehicle_documents_doc_type",
        ),
        CheckConstraint(
            "status IN ('active','archived')",
            name="ck_vehicle_documents_status",
        ),
        UniqueConstraint(
            "make", "model", "year", "fuel_type",
            name="uq_vehicle_documents_identity",
        ),
        Index("idx_vehicle_documents_lookup", "make", "model", "year", "status"),
        Index(
            "idx_vehicle_documents_type_b",
            "make", "model", "status",
            postgresql_where=text("year IS NULL"),
        ),
    )
