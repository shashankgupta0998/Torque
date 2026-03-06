"""
DriverKYC model — SPECS §7.1 (three-step verification).
Step 1: Aadhaar  |  Step 2: Driving Licence  |  Step 3: Police Verification
BR-DKYC-013: overall_status = 'cleared' only when all three steps done.
BR-DKYC-014: Driver with overall_status != 'cleared' cannot be assigned tasks.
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
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.security import EncryptedString
from app.models.base import Base


class DriverKYC(Base):
    __tablename__ = "driver_kyc"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    driver_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )

    # ── Step 1: Aadhaar ───────────────────────────────────────────────
    aadhaar_number_masked: Mapped[Optional[str]] = mapped_column(
        String(20), nullable=True
    )  # "XXXX-XXXX-1234" — full Aadhaar NEVER stored (BR-DKYC-002)
    verified_name: Mapped[Optional[str]] = mapped_column(
        EncryptedString, nullable=True
    )  # AES-256 (BR-DKYC-003)
    date_of_birth: Mapped[Optional[str]] = mapped_column(
        EncryptedString, nullable=True
    )  # AES-256 (BR-DKYC-003)
    gender: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    aadhaar_verified_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    aadhaar_surepass_request_id: Mapped[Optional[str]] = mapped_column(
        String(100), nullable=True
    )

    # ── Step 2: Driving Licence ───────────────────────────────────────
    dl_number: Mapped[Optional[str]] = mapped_column(
        String(50), nullable=True
    )  # Plain text — BR-DKYC-009: not PII-sensitive
    dl_valid_until: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    dl_vehicle_classes: Mapped[Optional[dict]] = mapped_column(
        JSONB, nullable=True
    )  # e.g. ["LMV", "MCWG"]
    dl_verified_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )

    # ── Step 3: Police Verification ───────────────────────────────────
    police_verification_status: Mapped[str] = mapped_column(
        String(20), default="not_submitted"
    )
    police_verification_document_url: Mapped[Optional[str]] = mapped_column(
        String(500), nullable=True
    )  # S3 URL
    police_cleared_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    police_cleared_by: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=True
    )  # admin who cleared

    # ── Overall ───────────────────────────────────────────────────────
    overall_status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="pending"
    )
    rejection_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), onupdate=func.now()
    )

    # ── Relationships ─────────────────────────────────────────────────
    driver: Mapped["User"] = relationship(foreign_keys=[driver_id])  # noqa: F821
    cleared_by_admin: Mapped[Optional["User"]] = relationship(  # noqa: F821
        foreign_keys=[police_cleared_by]
    )

    __table_args__ = (
        CheckConstraint(
            "police_verification_status IN "
            "('not_submitted','submitted','cleared','failed')",
            name="ck_driver_kyc_police_status",
        ),
        CheckConstraint(
            "overall_status IN "
            "('pending','aadhaar_verified','dl_verified','submitted','cleared','rejected')",
            name="ck_driver_kyc_overall_status",
        ),
        Index("idx_driver_kyc_driver", "driver_id", unique=True),
        Index("idx_driver_kyc_status", "overall_status"),
    )
