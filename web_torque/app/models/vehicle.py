"""
Vehicle model — SPECS §7.1
HDQ-022: updated_at added.
BR-VEH-002: All fields auto-populated from DigiLocker RC response.
BR-VEH-003: registration_number normalised (uppercase, no spaces/hyphens).
BR-VEH-008: registration_number unique platform-wide.
BR-VEH-011: rc_owner_name AES-256 encrypted, NEVER in API responses.
"""
from datetime import date, datetime
from typing import Optional

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
)
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.security import EncryptedString
from app.models.base import Base


class Vehicle(Base):
    __tablename__ = "vehicles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    registration_number: Mapped[str] = mapped_column(
        String(20), nullable=False
    )  # normalised: uppercase, no spaces/hyphens
    make: Mapped[str] = mapped_column(String(100), nullable=False)
    model_name: Mapped[str] = mapped_column(
        "model", String(100), nullable=False
    )  # column name "model" in DB; Python attr avoids shadowing
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    fuel_type: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    vehicle_type: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    rc_owner_name: Mapped[str] = mapped_column(
        EncryptedString, nullable=False
    )  # AES-256 — NEVER in responses (BR-VEH-011)
    verification_source: Mapped[str] = mapped_column(
        String(20), default="digilocker"
    )
    verification_status: Mapped[str] = mapped_column(
        String(20), default="verified"
    )
    rc_expiry_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="active")
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )
    # HDQ-022: updated_at added
    updated_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), onupdate=func.now()
    )

    # ── Relationships ─────────────────────────────────────────────────
    customer: Mapped["User"] = relationship(back_populates="vehicles")  # noqa: F821

    __table_args__ = (
        CheckConstraint(
            "fuel_type IN ('petrol','diesel','electric','cng')",
            name="ck_vehicles_fuel_type",
        ),
        CheckConstraint(
            "vehicle_type IN ('car','two_wheeler')",
            name="ck_vehicles_vehicle_type",
        ),
        CheckConstraint(
            "status IN ('active','deleted')",
            name="ck_vehicles_status",
        ),
        Index("idx_vehicles_reg_number", "registration_number", unique=True),
        Index("idx_vehicles_customer_status", "customer_id", "status"),
    )
