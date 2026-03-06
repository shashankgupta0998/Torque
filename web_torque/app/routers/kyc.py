"""
KYC router — SPECS §4.4, §4.5.

Endpoints for customer Aadhaar KYC, vehicle RC verification,
driver KYC (Aadhaar + DL + police), and admin KYC management.

Rate limits:
  POST /kyc/aadhaar/initiate       → 3 req / user / hour (BR-KYC-008)
  POST /kyc/vehicle/verify         → 5 req / user / hour
  POST /driver/kyc/aadhaar/initiate → 3 req / user / hour (BR-DKYC-005)
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.database import get_db
from app.core.errors import AppException
from app.dependencies.auth import (
    get_current_user,
    require_kyc_verified,
    require_role,
)
from app.dependencies.rate_limit import rate_limit_user
from app.models.user import User
from app.repositories import kyc_repo
from app.schemas.kyc import (
    AdminKYCClearDTO,
    AdminKYCRejectDTO,
    CustomerAadhaarVerifyDTO,
    CustomerAadhaarVerifyResponse,
    DriverAadhaarVerifyDTO,
    DriverDLVerifyDTO,
    DriverKYCDetailResponse,
    DriverKYCFlatStatusResponse,
    DriverKYCStatusResponse,
    DriverPoliceVerifyDTO,
    KYCDetailResponse,
    KYCFlagDTO,
    KYCInitiateResponse,
    KYCStatusResponse,
    VehicleResponse,
    VehicleVerifyDTO,
)
from app.services import kyc_service

router = APIRouter(tags=["KYC"])


# ── Customer KYC endpoints (§4.4) ────────────────────────────────────


@router.post(
    "/kyc/aadhaar/initiate",
    response_model=KYCInitiateResponse,
    status_code=200,
    dependencies=[Depends(rate_limit_user("kyc_initiate", 3, 3600))],
)
async def initiate_aadhaar_kyc(
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """POST /kyc/aadhaar/initiate — initiate Aadhaar KYC flow.

    Bearer (customer, any kyc_status). Rate limited: 3/user/hour.
    BR-KYC-008: Surepass charges per API call.
    In dev mode (no SUREPASS_API_KEY), returns mock response so OTP flow can proceed.
    """
    if user.role != "customer":
        raise AppException(403, "FORBIDDEN", "Only customers can initiate Aadhaar KYC")

    # Dev mode: return mock when Surepass is not configured
    if not settings.SUREPASS_API_KEY:
        return KYCInitiateResponse(
            consent_url="dev-mode://otp-sent",
            session_id="dev-session-customer",
        )

    # Build callback URL for Surepass webhook
    base = str(request.base_url).rstrip("/")
    callback_url = f"{base}/api/v1/webhooks/surepass/aadhaar"

    result = await kyc_service.initiate_customer_aadhaar(
        customer_id=user.id,
        callback_url=callback_url,
    )
    return KYCInitiateResponse(**result)


@router.post(
    "/kyc/aadhaar/verify",
    response_model=CustomerAadhaarVerifyResponse,
    status_code=200,
)
async def verify_customer_aadhaar_otp(
    body: CustomerAadhaarVerifyDTO,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """POST /kyc/aadhaar/verify — verify Aadhaar OTP for customer.

    In production, this would verify the OTP with Surepass using session_id.
    For development, any valid OTP marks Aadhaar as verified.
    BR-KYC-003: Only masked Aadhaar stored.
    BR-KYC-011: Idempotent — if already verified, returns current status.
    """
    if user.role != "customer":
        raise AppException(403, "FORBIDDEN", "Only customers can verify Aadhaar KYC")

    # Idempotency check
    existing = await kyc_repo.get_customer_kyc(db, user.id)
    if existing and existing.verified_at:
        return CustomerAadhaarVerifyResponse(
            kyc_status="verified",
            verified_at=existing.verified_at,
        )

    # Create CustomerKYC record and set user.kyc_status = 'verified'
    # Dev mode: generate a unique masked Aadhaar per user to avoid unique constraint violations
    masked_aadhaar = f"XXXX-XXXX-{user.id:04d}"

    kyc = await kyc_repo.create_customer_kyc(
        db,
        customer_id=user.id,
        aadhaar_number_masked=masked_aadhaar,
        verified_name=user.name or "",
        date_of_birth="",
        gender=None,
        surepass_request_id=body.session_id or None,
    )
    await db.commit()

    return CustomerAadhaarVerifyResponse(
        kyc_status="verified",
        verified_at=kyc.verified_at,
    )


@router.get(
    "/kyc/status",
    response_model=KYCStatusResponse,
)
async def get_kyc_status(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """GET /kyc/status — get current KYC status for customer."""
    if user.role != "customer":
        raise AppException(403, "FORBIDDEN", "Only customers can check KYC status")

    kyc = await kyc_repo.get_customer_kyc(db, user.id)
    return KYCStatusResponse(
        kyc_status=user.kyc_status or "pending",
        verified_at=kyc.verified_at if kyc else None,
    )


@router.post(
    "/kyc/vehicle/verify",
    response_model=VehicleResponse,
    status_code=200,
    dependencies=[Depends(rate_limit_user("vehicle_verify", 5, 3600))],
)
async def verify_vehicle(
    body: VehicleVerifyDTO,
    user: User = Depends(require_kyc_verified),
    db: AsyncSession = Depends(get_db),
):
    """POST /kyc/vehicle/verify — verify vehicle RC and add to account.

    Bearer (customer, kyc=verified). Rate limited: 5/user/hour.
    BR-VEH-001: Customer must have kyc_status = verified.
    """
    vehicle = await kyc_service.verify_vehicle_rc(
        registration_number=body.registration_number,
        customer_id=user.id,
        db=db,
    )
    await db.commit()

    return VehicleResponse(
        id=vehicle.id,
        customer_id=vehicle.customer_id,
        registration_number=vehicle.registration_number,
        make=vehicle.make,
        model=vehicle.model_name,
        year=vehicle.year,
        fuel_type=vehicle.fuel_type,
        vehicle_type=vehicle.vehicle_type,
        verification_source=vehicle.verification_source,
        verification_status=vehicle.verification_status,
        rc_expiry_date=vehicle.rc_expiry_date,
        status=vehicle.status,
        created_at=vehicle.created_at,
    )


# ── Driver KYC endpoints (§4.5) ──────────────────────────────────────


@router.post(
    "/driver/kyc/aadhaar/initiate",
    response_model=KYCInitiateResponse,
    status_code=200,
    dependencies=[Depends(rate_limit_user("driver_kyc_initiate", 3, 3600))],
)
async def initiate_driver_aadhaar(
    request: Request,
    user: User = Depends(require_role("driver")),
    db: AsyncSession = Depends(get_db),
):
    """POST /driver/kyc/aadhaar/initiate — initiate Aadhaar KYC for driver.

    Bearer (driver, any kyc status). Rate limited: 3/user/hour.
    BR-DKYC-005: Rate limit on driver Aadhaar initiation.
    In dev mode (no SUREPASS_API_KEY), returns mock response so OTP flow can proceed.
    """
    # Dev mode: return mock when Surepass is not configured
    if not settings.SUREPASS_API_KEY:
        return KYCInitiateResponse(
            consent_url="dev-mode://otp-sent",
            session_id="dev-session-driver",
        )

    base = str(request.base_url).rstrip("/")
    callback_url = f"{base}/api/v1/webhooks/surepass/driver-aadhaar"

    result = await kyc_service.initiate_driver_aadhaar(
        driver_id=user.id,
        callback_url=callback_url,
    )
    return KYCInitiateResponse(**result)


@router.post(
    "/driver/kyc/aadhaar/verify",
    status_code=200,
)
async def verify_driver_aadhaar_otp(
    body: DriverAadhaarVerifyDTO,
    user: User = Depends(require_role("driver")),
    db: AsyncSession = Depends(get_db),
):
    """POST /driver/kyc/aadhaar/verify — verify Aadhaar OTP for driver.

    In production, this would verify the OTP with Surepass.
    For development, any valid 6-digit OTP marks Aadhaar as verified.
    BR-DKYC-001: Must be done before DL/police steps.
    """
    # Create or update DriverKYC record, marking Aadhaar as verified
    # Dev mode: generate a unique masked Aadhaar per user to avoid unique constraint violations
    masked_aadhaar = f"XXXX-XXXX-{user.id:04d}"

    await kyc_repo.create_or_update_driver_aadhaar(
        db,
        driver_id=user.id,
        aadhaar_number_masked=masked_aadhaar,
        verified_name=user.name or "",
        date_of_birth="",
        gender=None,
        surepass_request_id=None,
    )
    await db.commit()
    return {"success": True, "aadhaar_status": "verified"}


@router.post(
    "/driver/kyc/driving-licence",
    response_model=DriverKYCStatusResponse,
    status_code=200,
)
async def verify_driver_dl(
    body: DriverDLVerifyDTO,
    user: User = Depends(require_role("driver")),
    db: AsyncSession = Depends(get_db),
):
    """POST /driver/kyc/driving-licence — verify driver's DL.

    Bearer (driver, aadhaar=verified).
    BR-DKYC-001: Aadhaar must be verified first.
    BR-DKYC-006: DL verified via Surepass API.
    In dev mode (no SUREPASS_API_KEY), directly marks DL as verified.
    """
    if not settings.SUREPASS_API_KEY:
        # Dev mode: skip Surepass, directly verify DL
        from datetime import date as date_type

        kyc = await kyc_repo.get_driver_kyc(db, user.id)
        if kyc is None or kyc.aadhaar_verified_at is None:
            raise AppException(
                422,
                "AADHAAR_REQUIRED",
                "Aadhaar verification must be completed before DL verification",
            )
        updated_kyc = await kyc_repo.update_driver_dl(
            db,
            user.id,
            dl_number=body.dl_number,
            dl_valid_until=date_type(2030, 12, 31),
            dl_vehicle_classes=["LMV"],
        )
        await db.commit()

        return DriverKYCStatusResponse(
            overall_status=updated_kyc.overall_status,
            steps={
                "aadhaar": "verified",
                "dl": "verified",
                "police": updated_kyc.police_verification_status,
            },
        )

    result = await kyc_service.verify_driver_dl(
        driver_id=user.id,
        dl_number=body.dl_number,
        db=db,
    )
    await db.commit()

    # Read actual KYC state for accurate step reporting
    kyc = await kyc_repo.get_driver_kyc(db, user.id)
    police_status = kyc.police_verification_status if kyc else "not_submitted"

    return DriverKYCStatusResponse(
        overall_status=result["overall_status"],
        steps={
            "aadhaar": "verified",
            "dl": "verified",
            "police": police_status,
        },
    )


@router.post(
    "/driver/kyc/police-verification/initiate",
    status_code=200,
)
async def initiate_police_verification(
    user: User = Depends(require_role("driver")),
    db: AsyncSession = Depends(get_db),
):
    """POST /driver/kyc/police-verification/initiate — initiate police check.

    No document required for initiation. Marks status as 'submitted'
    which maps to 'initiated' in the frontend UI.
    BR-DKYC-010: Police verification step.
    """
    kyc = await kyc_repo.get_driver_kyc(db, user.id)
    if kyc is None or kyc.dl_verified_at is None:
        raise AppException(
            422,
            "DL_REQUIRED",
            "DL verification must be completed before police verification",
        )

    # Mark police verification as submitted (initiated)
    kyc.police_verification_status = "submitted"
    if kyc.overall_status in ("dl_verified", "aadhaar_verified"):
        kyc.overall_status = "submitted"
    await db.flush()
    await db.commit()

    return {"success": True, "police_verification_status": "initiated"}


@router.post(
    "/driver/kyc/police-verification",
    response_model=DriverKYCStatusResponse,
    status_code=200,
)
async def submit_police_verification(
    body: DriverPoliceVerifyDTO,
    user: User = Depends(require_role("driver")),
    db: AsyncSession = Depends(get_db),
):
    """POST /driver/kyc/police-verification — submit police clearance doc.

    Bearer (driver).
    BR-DKYC-010: Driver uploads police clearance certificate.
    """
    result = await kyc_service.submit_police_verification(
        driver_id=user.id,
        document_url=body.document_url,
        db=db,
    )
    await db.commit()

    return DriverKYCStatusResponse(
        overall_status=result["overall_status"],
        steps={
            "aadhaar": "verified",
            "dl": "verified",
            "police": result["police_verification_status"],
        },
    )


@router.get(
    "/driver/kyc/status",
    response_model=DriverKYCFlatStatusResponse,
)
async def get_driver_kyc_status(
    user: User = Depends(require_role("driver")),
    db: AsyncSession = Depends(get_db),
):
    """GET /driver/kyc/status — get current driver KYC status.

    Returns flat format matching the frontend DriverKYCStatus interface.
    Maps backend police statuses: not_submitted→pending, submitted→initiated.
    """
    POLICE_STATUS_MAP = {
        "not_submitted": "pending",
        "submitted": "initiated",
        "cleared": "cleared",
        "failed": "failed",
    }

    kyc = await kyc_repo.get_driver_kyc(db, user.id)
    if kyc is None:
        return DriverKYCFlatStatusResponse(
            aadhaar_status="pending",
            dl_status="pending",
            police_verification_status="pending",
            overall_status="pending",
        )

    return DriverKYCFlatStatusResponse(
        aadhaar_status="verified" if kyc.aadhaar_verified_at else "pending",
        dl_status="verified" if kyc.dl_verified_at else "pending",
        police_verification_status=POLICE_STATUS_MAP.get(
            kyc.police_verification_status, "pending"
        ),
        overall_status=kyc.overall_status,
    )


# ── Admin KYC management (§4.4, §4.5) ────────────────────────────────


@router.get(
    "/admin/customers/{customer_id}/kyc",
    response_model=KYCDetailResponse,
)
async def admin_get_customer_kyc(
    customer_id: int,
    user: User = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
):
    """GET /admin/customers/{id}/kyc — admin detail view of customer KYC.

    Includes masked Aadhaar, gender, and audit fields for BR-KYC-010 investigation.
    """
    target_user = await db.get(User, customer_id)
    if target_user is None:
        raise AppException(404, "NOT_FOUND", "Customer not found")

    kyc = await kyc_repo.get_customer_kyc(db, customer_id)
    if kyc is None:
        # Return a minimal response if KYC not yet submitted
        return KYCDetailResponse(
            id=0,
            customer_id=customer_id,
            aadhaar_number_masked="",
            kyc_status=target_user.kyc_status or "pending",
            verified_at=None,
            created_at=target_user.created_at,
        )

    return KYCDetailResponse(
        id=kyc.id,
        customer_id=kyc.customer_id,
        aadhaar_number_masked=kyc.aadhaar_number_masked,
        gender=kyc.gender,
        kyc_status=target_user.kyc_status or "pending",
        verified_at=kyc.verified_at,
        surepass_request_id=kyc.surepass_request_id,
        created_at=kyc.created_at,
    )


@router.post(
    "/admin/customers/{customer_id}/kyc/flag",
)
async def admin_flag_customer_kyc(
    customer_id: int,
    body: KYCFlagDTO,
    user: User = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
):
    """POST /admin/customers/{id}/kyc/flag — flag/unflag customer KYC.

    BR-KYC-010: Admin can flag KYC for fraud investigation.
    BR-SEC-005: AdminLog written (log-before-act).
    """
    target_user = await db.get(User, customer_id)
    if target_user is None:
        raise AppException(404, "NOT_FOUND", "Customer not found")

    # BR-SEC-005: Log admin action before executing
    from app.models.admin import AdminLog

    log = AdminLog(
        admin_id=user.id,
        action=f"customer_kyc_{body.action}",
        entity_type="customer_kyc",
        entity_id=customer_id,
        note=body.note,
        result="pending",
    )
    db.add(log)
    await db.flush()

    try:
        await kyc_repo.flag_customer_kyc(db, customer_id, body.action)
        log.result = "success"
    except Exception:
        log.result = "failed"
        await db.commit()
        raise

    await db.commit()
    return {"success": True}


@router.get(
    "/admin/drivers/{driver_id}/kyc",
    response_model=DriverKYCDetailResponse,
)
async def admin_get_driver_kyc(
    driver_id: int,
    user: User = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
):
    """GET /admin/drivers/{id}/kyc — admin view of driver KYC."""
    kyc = await kyc_repo.get_driver_kyc(db, driver_id)
    if kyc is None:
        raise AppException(404, "NOT_FOUND", "Driver KYC record not found")

    return DriverKYCDetailResponse.model_validate(kyc)


@router.put(
    "/admin/drivers/{driver_id}/kyc/clear",
)
async def admin_clear_driver_kyc(
    driver_id: int,
    body: AdminKYCClearDTO,
    user: User = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
):
    """PUT /admin/drivers/{id}/kyc/clear — admin clears driver KYC.

    BR-DKYC-012: Admin clears police verification.
    BR-DKYC-013: Sets overall_status = 'cleared' (validates all 3 steps).
    BR-SEC-005: AdminLog written (log-before-act).
    """
    # BR-SEC-005: Log admin action before executing
    from app.models.admin import AdminLog

    log = AdminLog(
        admin_id=user.id,
        action="driver_kyc_clear",
        entity_type="driver_kyc",
        entity_id=driver_id,
        note=body.note,
        result="pending",
    )
    db.add(log)
    await db.flush()

    try:
        await kyc_repo.admin_clear_driver(db, driver_id, user.id)
        log.result = "success"
    except Exception:
        log.result = "failed"
        await db.commit()
        raise

    await db.commit()
    return {"success": True}


@router.put(
    "/admin/drivers/{driver_id}/kyc/reject",
)
async def admin_reject_driver_kyc(
    driver_id: int,
    body: AdminKYCRejectDTO,
    user: User = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
):
    """PUT /admin/drivers/{id}/kyc/reject — admin rejects driver KYC.

    BR-DKYC-015: Mandatory reason. Sets overall_status = 'rejected'.
    BR-SEC-005: AdminLog written (log-before-act).
    """
    # BR-SEC-005: Log admin action before executing
    from app.models.admin import AdminLog

    log = AdminLog(
        admin_id=user.id,
        action="driver_kyc_reject",
        entity_type="driver_kyc",
        entity_id=driver_id,
        note=body.reason,
        result="pending",
    )
    db.add(log)
    await db.flush()

    try:
        await kyc_repo.admin_reject_driver(db, driver_id, body.reason)
        log.result = "success"
    except Exception:
        log.result = "failed"
        await db.commit()
        raise

    await db.commit()
    return {"success": True}
