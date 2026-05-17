"""
User and CustomerKYC models — SPECS §7.1
HDQ-002: kyc_status nullable + CHECK tied to role
HDQ-003: No deleted_at — soft delete via status only
HDQ-023: must_change_password for BR-AUTH-007
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.security import EncryptedString
from app.models.base import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    phone: Mapped[str] = mapped_column(EncryptedString, nullable=False)  # AES-256 → BYTEA
    password_hash: Mapped[str] = mapped_column(
        String(255), nullable=False
    )  # bcrypt cost 12 — NEVER in responses (RULE-DB-005)
    role: Mapped[str] = mapped_column(String(50), nullable=False)
    provider_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("service_providers.id", ondelete="RESTRICT"),
        nullable=True,
    )
    # HDQ-002: nullable; CHECK ties valid values to role
    # Default 'pending' for customer/driver roles per SPECS §7.1 line 722;
    # the CHECK constraint enforces NULL for non-customer/driver roles,
    # so application code must NOT rely on this default for admin/provider roles.
    kyc_status: Mapped[Optional[str]] = mapped_column(
        String(20), nullable=True
    )
    is_email_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    # HDQ-023: BR-AUTH-007 — track auto-generated passwords for provider staff / drivers
    must_change_password: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    status: Mapped[str] = mapped_column(String(20), default="active")
    # HDQ-003: deleted_at removed — soft delete via status='inactive' only
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), onupdate=func.now()
    )

    # ── Relationships ─────────────────────────────────────────────────
    customer_kyc: Mapped[Optional["CustomerKYC"]] = relationship(
        back_populates="customer", uselist=False
    )
    vehicles: Mapped[list["Vehicle"]] = relationship(back_populates="customer")  # noqa: F821
    provider: Mapped[Optional["ServiceProvider"]] = relationship(  # noqa: F821
        foreign_keys=[provider_id]
    )

    __table_args__ = (
        CheckConstraint(
            "role IN ('customer','provider_owner','provider_pricing_manager',"
            "'provider_operations_manager','driver','admin','expert')",
            name="ck_users_role",
        ),
        CheckConstraint(
            "status IN ('active','inactive')",
            name="ck_users_status",
        ),
        # HDQ-002: kyc_status CHECK tied to role
        CheckConstraint(
            "(role IN ('customer','driver') AND kyc_status IS NOT NULL AND "
            "kyc_status IN ('pending','verified','failed','flagged')) "
            "OR "
            "(role NOT IN ('customer','driver') AND kyc_status IS NULL)",
            name="ck_users_kyc_status_role",
        ),
        Index("idx_users_email", func.lower(email), unique=True),
        Index("idx_users_role", "role"),
    )


class CustomerKYC(Base):
    """SPECS §7.1 — Customer Aadhaar KYC.
    HDQ-018: Redundant non-unique index dropped.
    HDQ-019: UNIQUE on aadhaar_number_masked only (PRD composite infeasible).
    """

    __tablename__ = "customer_kyc"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )
    aadhaar_number_masked: Mapped[str] = mapped_column(
        String(20), nullable=False
    )  # "XXXX-XXXX-1234" — full Aadhaar NEVER stored (BR-KYC-003)
    verified_name: Mapped[str] = mapped_column(
        EncryptedString, nullable=False
    )  # AES-256 (BR-KYC-007)
    date_of_birth: Mapped[str] = mapped_column(
        EncryptedString, nullable=False
    )  # AES-256 (BR-KYC-007)
    gender: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    verified_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), nullable=False
    )
    surepass_request_id: Mapped[Optional[str]] = mapped_column(
        String(100), nullable=True
    )  # support / audit reference
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )

    # ── Relationships ─────────────────────────────────────────────────
    customer: Mapped["User"] = relationship(back_populates="customer_kyc")

    __table_args__ = (
        # HDQ-018: Only the UNIQUE index — non-unique idx_customer_kyc_masked dropped
        # HDQ-019: UNIQUE on aadhaar_number_masked only (BR-KYC-005)
        Index("idx_customer_kyc_aadhaar", "aadhaar_number_masked", unique=True),
    )
