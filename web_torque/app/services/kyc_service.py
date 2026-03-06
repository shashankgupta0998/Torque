"""
KYC service — MOD-006.

CLAUDE.md Pattern 13: Surepass webhook callback (HMAC → idempotency → write).
CLAUDE.md Pattern 14: Vehicle RC verification with fuzzy name match.
BR-KYC-001 through BR-KYC-011, BR-VEH-001 through BR-VEH-012.
BR-DKYC-001 through BR-DKYC-015.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from thefuzz import fuzz
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppException
from app.integrations.surepass import (
    SurepassNotFoundError,
    SurepassServiceError,
)
from app.integrations import surepass
from app.models.vehicle import Vehicle
from app.repositories import config_repo, kyc_repo, vehicle_repo


# ── RTO vehicle class mapping (Impl Plan Area 2) ─────────────────────

RTO_CLASS_MAP = {
    "LMV": "car",
    "LMV-NT": "car",
    "MCWG": "two_wheeler",
    "HMV": "car",
    "HTV": "car",
    "MGV": "car",
    "LGV": "car",
    "TRANS": "car",
    "MCWOG": "two_wheeler",
    "2WN": "two_wheeler",
    "M/CYCLE": "two_wheeler",
    "FVG": "two_wheeler",
}


def normalise_registration(reg: str) -> str:
    """BR-VEH-003: Uppercase, strip spaces and hyphens.

    KA 01 AB-1234 → KA01AB1234
    """
    return re.sub(r"[\s\-]", "", reg.strip().upper())


def map_vehicle_type(rto_class: str) -> tuple[str, bool]:
    """Map RTO vehicle class code to Torqe vehicle_type.

    BR-VEH-012: Unknown codes default to 'car'; returns (type, is_unknown).
    """
    key = rto_class.upper().strip()
    mapped = RTO_CLASS_MAP.get(key)
    if mapped:
        return mapped, False
    return "car", True  # unknown → default car + flag for alert


# ── Customer Aadhaar KYC ──────────────────────────────────────────────


async def initiate_customer_aadhaar(
    customer_id: int,
    callback_url: str,
) -> dict:
    """Initiate Aadhaar KYC flow for a customer.

    BR-KYC-008: Rate limit enforced at router level (3/user/hour).
    BR-KYC-009: 10s timeout → 503.
    """
    try:
        result = await surepass.initiate_aadhaar_kyc(
            customer_id=customer_id,
            callback_url=callback_url,
        )
        return result
    except SurepassServiceError:
        raise AppException(
            503,
            "SERVICE_UNAVAILABLE",
            "Aadhaar verification service temporarily unavailable",
        )


# ── Customer Aadhaar callback processing ──────────────────────────────


async def process_aadhaar_callback(
    customer_id: int,
    aadhaar_data: dict,
    request_id: str | None,
    db: AsyncSession,
) -> None:
    """Process Surepass Aadhaar webhook for a customer.

    BR-KYC-003: Full Aadhaar NEVER stored. Only masked version.
    BR-KYC-005: Duplicate Aadhaar check (one per account).
    BR-KYC-011: Idempotent — skip if already verified.
    """
    # Idempotency check
    existing = await kyc_repo.get_customer_kyc(db, customer_id)
    if existing:
        return  # Already verified — idempotent skip

    # BR-KYC-003: mask Aadhaar number
    full_aadhaar = aadhaar_data.get("aadhaar_number", "")
    masked = "XXXX-XXXX-" + full_aadhaar[-4:] if len(full_aadhaar) >= 4 else "XXXX-XXXX-0000"

    # BR-KYC-005: check duplicate Aadhaar across customer accounts
    if await kyc_repo.aadhaar_masked_exists(db, masked):
        # Set KYC status to failed for this user
        from sqlalchemy import update
        from app.models.user import User

        await db.execute(
            update(User).where(User.id == customer_id).values(kyc_status="failed")
        )
        await db.flush()
        return

    # BR-DKYC-004: cross-check with driver KYC table
    if await kyc_repo.driver_aadhaar_masked_exists(db, masked):
        from sqlalchemy import update
        from app.models.user import User

        await db.execute(
            update(User).where(User.id == customer_id).values(kyc_status="failed")
        )
        await db.flush()
        return

    # Create CustomerKYC record
    await kyc_repo.create_customer_kyc(
        db,
        customer_id=customer_id,
        aadhaar_number_masked=masked,
        verified_name=aadhaar_data.get("name", ""),
        date_of_birth=aadhaar_data.get("date_of_birth", ""),
        gender=aadhaar_data.get("gender"),
        surepass_request_id=request_id,
    )


# ── Vehicle RC Verification ──────────────────────────────────────────


async def verify_vehicle_rc(
    registration_number: str,
    customer_id: int,
    db: AsyncSession,
) -> Vehicle:
    """Verify a vehicle RC and create a Vehicle record.

    CLAUDE.md Pattern 14: Full RC verification flow.
    BR-VEH-001: Customer must have kyc_status = verified (enforced by router dep).
    BR-VEH-002: All fields auto-populated from DigiLocker.
    BR-VEH-003: Registration normalised.
    BR-VEH-004: Fuzzy name match (token sort ratio ≥ threshold).
    BR-VEH-005: Threshold from PlatformConfig.
    BR-VEH-006: Below threshold → 422 RC_NAME_MISMATCH.
    BR-VEH-007: Expired RC → 422 RC_EXPIRED.
    BR-VEH-008: Unique registration number.
    BR-VEH-009: Max vehicles per account.
    BR-VEH-011: rc_owner_name encrypted, NEVER in response.
    BR-VEH-012: Unknown RTO class → 'car' + ReconciliationAlert.
    """
    normalised_reg = normalise_registration(registration_number)

    # BR-VEH-008: fail fast on duplicates
    if await vehicle_repo.registration_exists(db, normalised_reg):
        raise AppException(
            422,
            "VEHICLE_DUPLICATE",
            "Vehicle is already registered on another account",
        )

    # BR-VEH-009: max vehicles check
    max_vehicles = int(
        await config_repo.get_value_or_default(db, "max_vehicles_per_customer", "5")
    )
    current_count = await vehicle_repo.count_active_for_customer(db, customer_id)
    if current_count >= max_vehicles:
        raise AppException(
            422,
            "MAX_VEHICLES_REACHED",
            f"Maximum of {max_vehicles} vehicles allowed per account",
        )

    # Call Surepass RC API
    try:
        rc_data = await surepass.get_rc_full(normalised_reg)
    except SurepassNotFoundError:
        raise AppException(
            422,
            "RC_NOT_FOUND",
            "Vehicle's RC could not be found in DigiLocker",
        )
    except SurepassServiceError:
        raise AppException(
            503,
            "SERVICE_UNAVAILABLE",
            "RC verification service temporarily unavailable",
        )

    # BR-VEH-007: RC expiry check
    rc_expiry_str = rc_data.get("rc_expiry_date")
    if rc_expiry_str:
        try:
            expiry = date.fromisoformat(rc_expiry_str)
            if expiry < date.today():
                raise AppException(
                    422, "RC_EXPIRED", "Vehicle RC is expired or suspended"
                )
        except ValueError:
            pass  # If date parsing fails, skip expiry check

    # BR-VEH-004: Fuzzy name match
    kyc = await kyc_repo.get_customer_kyc(db, customer_id)
    if kyc is None:
        raise AppException(
            403,
            "KYC_REQUIRED",
            "Please complete identity verification first",
        )

    threshold = int(
        await config_repo.get_value_or_default(db, "kyc_name_match_threshold", "90")
    )
    owner_name = rc_data.get("owner_name", "")
    score = fuzz.token_sort_ratio(
        owner_name.lower(),
        kyc.verified_name.lower(),
    )

    if score < threshold:
        raise AppException(
            422,
            "RC_NAME_MISMATCH",
            "Registered owner does not match your verified identity",
        )

    # BR-VEH-012: Map vehicle type
    raw_class = rc_data.get("vehicle_class", "LMV")
    vehicle_type, is_unknown = map_vehicle_type(raw_class)

    # Log unknown RTO class for admin review
    if is_unknown:
        from app.repositories import payment_repo

        await payment_repo.create_reconciliation_alert(
            db,
            alert_type="unknown_rto_class",
            booking_id=None,
            gateway_ref=None,
            description=f"Unknown RTO class '{raw_class}' for vehicle {normalised_reg}. "
            f"Defaulted to 'car'.",
        )

    # Create vehicle record
    fuel_type = rc_data.get("fuel_type", "petrol")
    if isinstance(fuel_type, str):
        fuel_type = fuel_type.lower()
    # Normalise fuel type to valid enum
    valid_fuels = {"petrol", "diesel", "electric", "cng"}
    if fuel_type not in valid_fuels:
        fuel_type = "petrol"

    vehicle = await vehicle_repo.create_vehicle(
        db,
        customer_id=customer_id,
        registration_number=normalised_reg,
        make=rc_data.get("make", ""),
        model_name=rc_data.get("model", ""),
        year=rc_data.get("year_of_manufacture", 2020),
        fuel_type=fuel_type,
        vehicle_type=vehicle_type,
        rc_owner_name=owner_name,
        rc_expiry_date=rc_expiry_str,
    )

    return vehicle


# ── Driver KYC ────────────────────────────────────────────────────────


async def initiate_driver_aadhaar(
    driver_id: int,
    callback_url: str,
) -> dict:
    """Initiate Aadhaar KYC for a driver.

    BR-DKYC-001: Aadhaar must be done before DL/police steps.
    BR-DKYC-005: Rate limit at router level (3/user/hour).
    """
    try:
        result = await surepass.initiate_driver_aadhaar_kyc(
            driver_id=driver_id,
            callback_url=callback_url,
        )
        return result
    except SurepassServiceError:
        raise AppException(
            503,
            "SERVICE_UNAVAILABLE",
            "Aadhaar verification service temporarily unavailable",
        )


async def process_driver_aadhaar_callback(
    driver_id: int,
    aadhaar_data: dict,
    request_id: str | None,
    db: AsyncSession,
) -> None:
    """Process Surepass Aadhaar webhook for a driver.

    BR-DKYC-002: Full Aadhaar NEVER stored.
    BR-DKYC-004: Cross-check with customer KYC table.
    BR-DKYC-013: Sets overall_status = 'aadhaar_verified' (not cleared).
    """
    # Idempotency
    existing = await kyc_repo.get_driver_kyc(db, driver_id)
    if existing and existing.aadhaar_verified_at is not None:
        return

    # Mask Aadhaar
    full_aadhaar = aadhaar_data.get("aadhaar_number", "")
    masked = "XXXX-XXXX-" + full_aadhaar[-4:] if len(full_aadhaar) >= 4 else "XXXX-XXXX-0000"

    # BR-DKYC-004: cross-check with customer KYC
    if await kyc_repo.aadhaar_masked_exists(db, masked):
        return  # Aadhaar already linked to a customer account

    # BR-DKYC-004: check driver KYC duplicates
    if await kyc_repo.driver_aadhaar_masked_exists(db, masked):
        return  # Already linked to another driver

    await kyc_repo.create_or_update_driver_aadhaar(
        db,
        driver_id=driver_id,
        aadhaar_number_masked=masked,
        verified_name=aadhaar_data.get("name", ""),
        date_of_birth=aadhaar_data.get("date_of_birth", ""),
        gender=aadhaar_data.get("gender"),
        surepass_request_id=request_id,
    )


async def verify_driver_dl(
    driver_id: int,
    dl_number: str,
    db: AsyncSession,
) -> dict:
    """Verify a driver's driving licence.

    BR-DKYC-001: Aadhaar must be verified first.
    BR-DKYC-006: DL verified via Surepass API.
    BR-DKYC-007: DL valid_until must not be expired.
    BR-DKYC-008: dl_vehicle_classes stored.
    BR-DKYC-013: overall_status = 'dl_verified'.
    """
    # Check Aadhaar is verified
    kyc = await kyc_repo.get_driver_kyc(db, driver_id)
    if kyc is None or kyc.aadhaar_verified_at is None:
        raise AppException(
            422,
            "AADHAAR_REQUIRED",
            "Aadhaar verification must be completed before DL verification",
        )

    # Call Surepass DL API
    try:
        dl_data = await surepass.verify_driving_licence(dl_number)
    except SurepassNotFoundError:
        raise AppException(
            422,
            "DL_NOT_FOUND",
            "Driving licence not found in the records",
        )
    except SurepassServiceError:
        raise AppException(
            503,
            "SERVICE_UNAVAILABLE",
            "DL verification service temporarily unavailable",
        )

    # BR-DKYC-007: check DL validity
    valid_until_str = dl_data.get("valid_until", "")
    if valid_until_str:
        try:
            valid_until = date.fromisoformat(valid_until_str)
            if valid_until < date.today():
                raise AppException(
                    422,
                    "DL_EXPIRED",
                    "Driving licence is expired",
                )
        except ValueError:
            pass  # Unparseable date — skip validity check

    # Update DriverKYC
    updated_kyc = await kyc_repo.update_driver_dl(
        db,
        driver_id,
        dl_number=dl_data.get("dl_number", dl_number),
        dl_valid_until=valid_until_str,
        dl_vehicle_classes=dl_data.get("vehicle_classes", []),
    )

    return {
        "overall_status": updated_kyc.overall_status,
        "dl_number": updated_kyc.dl_number,
        "dl_valid_until": str(updated_kyc.dl_valid_until) if updated_kyc.dl_valid_until else None,
        "dl_vehicle_classes": updated_kyc.dl_vehicle_classes,
    }


async def submit_police_verification(
    driver_id: int,
    document_url: str,
    db: AsyncSession,
) -> dict:
    """Submit police verification document for a driver.

    BR-DKYC-010: Driver uploads police clearance certificate.
    BR-DKYC-011: Status starts as 'submitted'.
    """
    kyc = await kyc_repo.get_driver_kyc(db, driver_id)
    if kyc is None or kyc.dl_verified_at is None:
        raise AppException(
            422,
            "DL_REQUIRED",
            "DL verification must be completed before police verification",
        )

    updated_kyc = await kyc_repo.update_driver_police_verification(
        db,
        driver_id,
        document_url=document_url,
    )

    return {
        "overall_status": updated_kyc.overall_status,
        "police_verification_status": updated_kyc.police_verification_status,
    }
