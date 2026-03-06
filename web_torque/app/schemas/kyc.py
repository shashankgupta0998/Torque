"""
KYC schemas — MOD-006.

DTOs for customer Aadhaar KYC, vehicle RC verification, and driver KYC.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel, Field


# ── Customer KYC ──────────────────────────────────────────────────────


class KYCInitiateResponse(BaseModel):
    """Response from POST /kyc/aadhaar/initiate.

    consent_url: Surepass redirect URL (or dev-mode placeholder).
    session_id: Surepass session ID used for OTP verification.
    """

    consent_url: str
    session_id: str


class CustomerAadhaarVerifyDTO(BaseModel):
    """Request for POST /kyc/aadhaar/verify — customer OTP verification step."""

    otp: str = Field(..., min_length=4, max_length=10)
    session_id: str = Field(default="", description="Surepass session ID from initiate step")


class CustomerAadhaarVerifyResponse(BaseModel):
    """Response from POST /kyc/aadhaar/verify."""

    kyc_status: str
    verified_at: Optional[datetime] = None


class KYCStatusResponse(BaseModel):
    """Response from GET /kyc/status."""

    kyc_status: str
    verified_at: Optional[datetime] = None


class KYCDetailResponse(BaseModel):
    """Admin view of customer KYC — GET /admin/customers/{id}/kyc.

    Includes masked Aadhaar and audit fields for fraud investigation (BR-KYC-010).
    """

    id: int
    customer_id: int
    aadhaar_number_masked: str
    gender: Optional[str] = None
    kyc_status: str
    verified_at: Optional[datetime] = None
    surepass_request_id: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Vehicle RC Verification ───────────────────────────────────────────


class VehicleVerifyDTO(BaseModel):
    """Request for POST /kyc/vehicle/verify.

    BR-VEH-003: registration_number normalised server-side.
    """

    registration_number: str = Field(
        ..., min_length=4, max_length=20, description="Vehicle registration number"
    )


class VehicleResponse(BaseModel):
    """Public vehicle representation.

    BR-VEH-011: rc_owner_name NEVER included.
    """

    id: int
    customer_id: int
    registration_number: str
    make: str
    model: str  # mapped from model_name attr
    year: int
    fuel_type: str = "petrol"
    vehicle_type: str = "car"
    verification_source: str = "digilocker"
    verification_status: str
    rc_expiry_date: Optional[date] = None
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Driver KYC ────────────────────────────────────────────────────────


class DriverAadhaarVerifyDTO(BaseModel):
    """Request for POST /driver/kyc/aadhaar/verify — OTP verification step."""

    otp: str = Field(..., min_length=4, max_length=10)


class DriverDLVerifyDTO(BaseModel):
    """Request for POST /driver/kyc/driving-licence."""

    dl_number: str = Field(..., min_length=5, max_length=50)
    date_of_birth: Optional[str] = None  # Accepted from frontend, not used by Surepass


class DriverPoliceVerifyDTO(BaseModel):
    """Request for POST /driver/kyc/police-verification."""

    document_url: str = Field(..., min_length=10, max_length=500)


class DriverKYCFlatStatusResponse(BaseModel):
    """Flat response from GET /driver/kyc/status — matches frontend DriverKYCStatus interface."""

    aadhaar_status: str
    dl_status: str
    police_verification_status: str
    overall_status: str


class DriverKYCStatusResponse(BaseModel):
    """Legacy nested response from driver KYC endpoints."""

    overall_status: str
    steps: dict  # { aadhaar: "verified", dl: "verified", police: "cleared" }


class DriverKYCDetailResponse(BaseModel):
    """Admin view of driver KYC — all fields for admin review.

    No sensitive data exposed (verified_name and date_of_birth excluded).
    """

    id: int
    driver_id: int
    aadhaar_number_masked: Optional[str] = None
    gender: Optional[str] = None
    aadhaar_verified_at: Optional[datetime] = None
    overall_status: str
    dl_number: Optional[str] = None
    dl_valid_until: Optional[date] = None
    dl_vehicle_classes: Optional[list] = None
    dl_verified_at: Optional[datetime] = None
    police_verification_status: str
    police_verification_document_url: Optional[str] = None
    police_cleared_at: Optional[datetime] = None
    police_cleared_by: Optional[int] = None
    rejection_reason: Optional[str] = None
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


# ── Admin KYC ─────────────────────────────────────────────────────────


class KYCFlagDTO(BaseModel):
    """Request for POST /admin/customers/{id}/kyc/flag."""

    action: str = Field(..., pattern="^(flag|unflag)$")
    note: str = Field(..., min_length=1, max_length=500)


class AdminKYCClearDTO(BaseModel):
    """Request for PUT /admin/drivers/{id}/kyc/clear."""

    note: str = Field(..., min_length=1, max_length=500)


class AdminKYCRejectDTO(BaseModel):
    """Request for PUT /admin/drivers/{id}/kyc/reject."""

    reason: str = Field(..., min_length=1, max_length=500)
