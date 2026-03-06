"""
KYC repository — DB operations for CustomerKYC and DriverKYC.

ARCH-004: All DB queries go through the repository layer.
BR-KYC-011: Idempotency check via get_customer_kyc before writes.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.driver_kyc import DriverKYC
from app.models.user import CustomerKYC, User


# ── CustomerKYC ──────────────────────────────────────────────────────


async def get_customer_kyc(
    db: AsyncSession, customer_id: int
) -> CustomerKYC | None:
    """Fetch CustomerKYC by customer_id.

    Used for idempotency checks (BR-KYC-011) and fuzzy name matching (BR-VEH-004).
    """
    result = await db.execute(
        select(CustomerKYC).where(CustomerKYC.customer_id == customer_id)
    )
    return result.scalar_one_or_none()


async def aadhaar_masked_exists(
    db: AsyncSession, masked: str
) -> bool:
    """Check if a masked Aadhaar is already linked to any account.

    BR-KYC-005: One Aadhaar per platform account.
    Also used for BR-DKYC-004 cross-check.
    """
    result = await db.execute(
        select(CustomerKYC.id).where(
            CustomerKYC.aadhaar_number_masked == masked
        )
    )
    return result.scalar_one_or_none() is not None


async def create_customer_kyc(
    db: AsyncSession,
    *,
    customer_id: int,
    aadhaar_number_masked: str,
    verified_name: str,
    date_of_birth: str,
    gender: str | None,
    surepass_request_id: str | None,
) -> CustomerKYC:
    """Create a CustomerKYC record and set user.kyc_status = 'verified'.

    BR-KYC-003: masked Aadhaar only.
    BR-KYC-007: verified_name and date_of_birth encrypted via EncryptedString.
    """
    kyc = CustomerKYC(
        customer_id=customer_id,
        aadhaar_number_masked=aadhaar_number_masked,
        verified_name=verified_name,
        date_of_birth=date_of_birth,
        gender=gender,
        verified_at=datetime.now(timezone.utc),
        surepass_request_id=surepass_request_id,
    )
    db.add(kyc)

    # Update user.kyc_status atomically
    await db.execute(
        update(User)
        .where(User.id == customer_id)
        .values(kyc_status="verified")
    )

    await db.flush()
    return kyc


async def flag_customer_kyc(
    db: AsyncSession, customer_id: int, action: str
) -> None:
    """Admin flag/unflag a customer's KYC.

    BR-KYC-010: Admin can flag KYC for fraud investigation.
    action: 'flag' or 'unflag'
    """
    new_status = "flagged" if action == "flag" else "verified"
    await db.execute(
        update(User)
        .where(User.id == customer_id)
        .values(kyc_status=new_status)
    )
    await db.flush()


# ── DriverKYC ────────────────────────────────────────────────────────


async def get_driver_kyc(
    db: AsyncSession, driver_id: int
) -> DriverKYC | None:
    """Fetch DriverKYC by driver_id."""
    result = await db.execute(
        select(DriverKYC).where(DriverKYC.driver_id == driver_id)
    )
    return result.scalar_one_or_none()


async def driver_aadhaar_masked_exists(
    db: AsyncSession, masked: str
) -> bool:
    """Check if a masked Aadhaar is already linked to a driver.

    BR-DKYC-004: One Aadhaar per platform user (cross-check with customer KYC).
    """
    result = await db.execute(
        select(DriverKYC.id).where(
            DriverKYC.aadhaar_number_masked == masked
        )
    )
    return result.scalar_one_or_none() is not None


async def create_or_update_driver_aadhaar(
    db: AsyncSession,
    *,
    driver_id: int,
    aadhaar_number_masked: str,
    verified_name: str,
    date_of_birth: str,
    gender: str | None,
    surepass_request_id: str | None,
) -> DriverKYC:
    """Create or update DriverKYC with Aadhaar verification data.

    BR-DKYC-013: Sets overall_status to 'aadhaar_verified' (not 'cleared').
    """
    existing = await get_driver_kyc(db, driver_id)

    if existing:
        existing.aadhaar_number_masked = aadhaar_number_masked
        existing.verified_name = verified_name
        existing.date_of_birth = date_of_birth
        existing.gender = gender
        existing.aadhaar_verified_at = datetime.now(timezone.utc)
        existing.aadhaar_surepass_request_id = surepass_request_id
        if existing.overall_status == "pending":
            existing.overall_status = "aadhaar_verified"
        await db.flush()
        return existing
    else:
        kyc = DriverKYC(
            driver_id=driver_id,
            aadhaar_number_masked=aadhaar_number_masked,
            verified_name=verified_name,
            date_of_birth=date_of_birth,
            gender=gender,
            aadhaar_verified_at=datetime.now(timezone.utc),
            aadhaar_surepass_request_id=surepass_request_id,
            overall_status="aadhaar_verified",
        )
        db.add(kyc)
        await db.flush()

        # Update user.kyc_status
        await db.execute(
            update(User)
            .where(User.id == driver_id)
            .values(kyc_status="verified")
        )
        await db.flush()
        return kyc


async def update_driver_dl(
    db: AsyncSession,
    driver_id: int,
    *,
    dl_number: str,
    dl_valid_until: str,
    dl_vehicle_classes: list[str],
) -> DriverKYC:
    """Update DriverKYC with DL verification data.

    BR-DKYC-006: DL verified via Surepass API.
    BR-DKYC-013: Progresses overall_status to 'dl_verified'.
    """
    kyc = await get_driver_kyc(db, driver_id)
    if kyc is None:
        from app.core.errors import AppException
        raise AppException(404, "NOT_FOUND", "Driver KYC record not found")

    kyc.dl_number = dl_number
    kyc.dl_valid_until = dl_valid_until  # type: ignore[assignment]
    kyc.dl_vehicle_classes = dl_vehicle_classes
    kyc.dl_verified_at = datetime.now(timezone.utc)

    if kyc.overall_status in ("aadhaar_verified", "pending"):
        kyc.overall_status = "dl_verified"

    await db.flush()
    return kyc


async def update_driver_police_verification(
    db: AsyncSession,
    driver_id: int,
    *,
    document_url: str,
) -> DriverKYC:
    """Update DriverKYC with police verification document.

    BR-DKYC-010: Status starts as 'submitted'.
    BR-DKYC-013: overall_status set to 'submitted'.
    """
    kyc = await get_driver_kyc(db, driver_id)
    if kyc is None:
        from app.core.errors import AppException
        raise AppException(404, "NOT_FOUND", "Driver KYC record not found")

    kyc.police_verification_document_url = document_url
    kyc.police_verification_status = "submitted"

    if kyc.overall_status in ("dl_verified", "aadhaar_verified"):
        kyc.overall_status = "submitted"

    await db.flush()
    return kyc


async def admin_clear_driver(
    db: AsyncSession,
    driver_id: int,
    admin_id: int,
) -> DriverKYC:
    """Admin clears driver KYC — all steps verified.

    BR-DKYC-012: Admin clears police verification.
    BR-DKYC-013: Sets overall_status = 'cleared' ONLY when all 3 steps complete.
    """
    from app.core.errors import AppException

    kyc = await get_driver_kyc(db, driver_id)
    if kyc is None:
        raise AppException(404, "NOT_FOUND", "Driver KYC record not found")

    # BR-DKYC-013: Validate all three steps are complete before clearing
    if kyc.aadhaar_verified_at is None:
        raise AppException(
            422,
            "UNPROCESSABLE",
            "Cannot clear driver KYC: Aadhaar verification not complete",
        )
    if kyc.dl_verified_at is None:
        raise AppException(
            422,
            "UNPROCESSABLE",
            "Cannot clear driver KYC: DL verification not complete",
        )
    if kyc.police_verification_status not in ("submitted", "cleared"):
        raise AppException(
            422,
            "UNPROCESSABLE",
            "Cannot clear driver KYC: police verification document not submitted",
        )

    kyc.police_verification_status = "cleared"
    kyc.police_cleared_at = datetime.now(timezone.utc)
    kyc.police_cleared_by = admin_id
    kyc.overall_status = "cleared"

    await db.flush()
    return kyc


async def admin_reject_driver(
    db: AsyncSession,
    driver_id: int,
    reason: str,
) -> DriverKYC:
    """Admin rejects driver KYC.

    BR-DKYC-015: Sets overall_status = 'rejected' with mandatory reason.
    """
    kyc = await get_driver_kyc(db, driver_id)
    if kyc is None:
        from app.core.errors import AppException
        raise AppException(404, "NOT_FOUND", "Driver KYC record not found")

    kyc.overall_status = "rejected"
    kyc.rejection_reason = reason

    # Also update user's kyc_status
    await db.execute(
        update(User)
        .where(User.id == driver_id)
        .values(kyc_status="failed")
    )

    await db.flush()
    return kyc
