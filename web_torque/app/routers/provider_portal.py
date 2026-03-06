"""
Provider portal router — MOD-008.

Endpoints for provider self-service: profile, working hours, staff, bay count, pickup,
and driver management.
Used by provider_owner and operations_manager roles.

ARCH-001: RBAC via Depends() on every route.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.errors import AppException
from app.dependencies.auth import require_role
from app.models.user import User
from app.repositories import provider_repo
from app.schemas.provider import (
    CreateStaffDTO,
    ProviderBayCountDTO,
    ProviderBlockedDatesDTO,
    ProviderPickupToggleDTO,
    ProviderProfileUpdateDTO,
    ProviderPublicProfile,
    ProviderSlabResponse,
    ProviderWorkingHoursDTO,
    StaffResponse,
)
from app.services import provider_service


# ── Driver management schemas ──────────────────────────────────────


class AddDriverDTO(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=100)
    phone: str = Field(..., min_length=10, max_length=15)
    password: str = Field(..., min_length=8)

router = APIRouter(prefix="/provider", tags=["Provider Portal"])


# ── Profile ──────────────────────────────────────────────────────────


@router.get(
    "/profile",
    response_model=ProviderPublicProfile,
)
async def get_provider_profile(
    user: User = Depends(
        require_role("provider_owner", "provider_operations_manager", "provider_pricing_manager")
    ),
    db: AsyncSession = Depends(get_db),
):
    """GET /provider/profile — get own provider profile."""
    provider = await provider_service.get_provider_for_user(user, db)
    return ProviderPublicProfile.model_validate(provider)


@router.put(
    "/profile",
    response_model=ProviderPublicProfile,
)
async def update_provider_profile(
    body: ProviderProfileUpdateDTO,
    user: User = Depends(require_role("provider_owner")),
    db: AsyncSession = Depends(get_db),
):
    """PUT /provider/profile — update provider profile.

    Only provider_owner can update profile.
    """
    provider = await provider_service.get_provider_for_user(user, db)

    updates = body.model_dump(exclude_unset=True)
    if updates:
        provider = await provider_service.update_profile(provider, db, **updates)

    await db.commit()
    return ProviderPublicProfile.model_validate(provider)


# ── Working hours ────────────────────────────────────────────────────


@router.put(
    "/working-hours",
    response_model=ProviderPublicProfile,
)
async def update_working_hours(
    body: ProviderWorkingHoursDTO,
    user: User = Depends(require_role("provider_owner")),
    db: AsyncSession = Depends(get_db),
):
    """PUT /provider/working-hours — set working hours (JSONB).

    Format: {mon: {open: "09:00", close: "18:00"}, sun: null, ...}
    """
    provider = await provider_service.get_provider_for_user(user, db)
    provider = await provider_service.update_working_hours(
        provider.id, body.working_hours, db
    )
    await db.commit()
    return ProviderPublicProfile.model_validate(provider)


# ── Blocked dates ────────────────────────────────────────────────────


@router.put(
    "/blocked-dates",
    response_model=ProviderPublicProfile,
)
async def update_blocked_dates(
    body: ProviderBlockedDatesDTO,
    user: User = Depends(require_role("provider_owner")),
    db: AsyncSession = Depends(get_db),
):
    """PUT /provider/blocked-dates — set blocked dates.

    BR-SLOT-006: Blocked dates yield zero slots.
    """
    provider = await provider_service.get_provider_for_user(user, db)
    provider = await provider_service.update_blocked_dates(
        provider.id, body.blocked_dates, db
    )
    await db.commit()
    return ProviderPublicProfile.model_validate(provider)


# ── Bay count ────────────────────────────────────────────────────────


@router.put(
    "/bay-count",
    response_model=ProviderPublicProfile,
)
async def update_bay_count(
    body: ProviderBayCountDTO,
    user: User = Depends(require_role("provider_owner")),
    db: AsyncSession = Depends(get_db),
):
    """PUT /provider/bay-count — set bay count.

    BR-SLOT-004: bay_count set by Provider Owner only. Admin cannot modify.
    """
    provider = await provider_service.get_provider_for_user(user, db)
    provider = await provider_service.update_bay_count(
        provider.id, body.bay_count, db
    )
    await db.commit()
    return ProviderPublicProfile.model_validate(provider)


# ── Pickup toggle ────────────────────────────────────────────────────


@router.put(
    "/pickup",
    response_model=ProviderPublicProfile,
)
async def toggle_pickup(
    body: ProviderPickupToggleDTO,
    user: User = Depends(require_role("provider_owner")),
    db: AsyncSession = Depends(get_db),
):
    """PUT /provider/pickup — enable/disable pickup.

    SPECS §12.2: insurance_declaration_at and pickup_enabled must be set
    before pickup delivery mode is available.
    """
    provider = await provider_service.get_provider_for_user(user, db)
    provider = await provider_service.toggle_pickup(
        provider, body.enabled, body.insurance_accepted, db
    )
    await db.commit()
    return ProviderPublicProfile.model_validate(provider)


# ── Staff management ────────────────────────────────────────────────


@router.get(
    "/staff",
    response_model=list[StaffResponse],
)
async def list_staff(
    user: User = Depends(require_role("provider_owner")),
    db: AsyncSession = Depends(get_db),
):
    """GET /provider/staff — list all staff for this provider."""
    provider = await provider_service.get_provider_for_user(user, db)
    staff = await provider_repo.get_staff_members(db, provider.id)
    return [StaffResponse.model_validate(s) for s in staff]


@router.post(
    "/staff",
    response_model=dict,
    status_code=201,
)
async def create_staff(
    body: CreateStaffDTO,
    user: User = Depends(require_role("provider_owner")),
    db: AsyncSession = Depends(get_db),
):
    """POST /provider/staff — create a staff member.

    BR-AUTH-007: Auto-generated password. Staff must change on first login.
    BR-AUTH-008: Created by provider_owner.

    Response includes temp_password (shown ONCE to the creator).
    """
    provider = await provider_service.get_provider_for_user(user, db)

    staff_user, temp_password = await provider_service.create_staff_member(
        provider=provider,
        name=body.name,
        email=body.email,
        phone=body.phone,
        role=body.role,
        db=db,
    )

    await db.commit()

    return {
        "user": StaffResponse.model_validate(staff_user).model_dump(),
        "temp_password": temp_password,
    }


# ── Slabs (read-only for providers — admin replaces) ─────────────────


@router.get(
    "/slabs",
    response_model=list[ProviderSlabResponse],
)
async def get_slabs(
    user: User = Depends(
        require_role("provider_owner", "provider_pricing_manager")
    ),
    db: AsyncSession = Depends(get_db),
):
    """GET /provider/slabs — view current slab structure."""
    provider = await provider_service.get_provider_for_user(user, db)
    slabs = await provider_repo.get_slabs(db, provider.id)
    return [ProviderSlabResponse.model_validate(s) for s in slabs]


# ── Driver management ──────────────────────────────────────────────


async def _build_driver_response(driver_user: User, db: AsyncSession) -> dict:
    """Build a driver response dict with KYC status and task count."""
    from app.models.driver_kyc import DriverKYC
    from app.models.driver import DriverTask

    # Get KYC status
    kyc_result = await db.execute(
        select(DriverKYC.overall_status).where(DriverKYC.driver_id == driver_user.id)
    )
    kyc_status = kyc_result.scalar_one_or_none() or "pending"

    # Count active tasks
    task_count_result = await db.execute(
        select(func.count(DriverTask.id)).where(
            DriverTask.driver_id == driver_user.id,
            DriverTask.status.notin_(["returned_to_customer"]),
        )
    )
    task_count = task_count_result.scalar() or 0

    return {
        "id": driver_user.id,
        "user_id": driver_user.id,
        "full_name": driver_user.name,
        "phone": driver_user.phone,
        "kyc_overall_status": kyc_status,
        "status": driver_user.status,
        "assigned_tasks_count": task_count,
        "created_at": driver_user.created_at.isoformat() if driver_user.created_at else None,
        "updated_at": driver_user.updated_at.isoformat() if driver_user.updated_at else None,
    }


@router.get(
    "/drivers",
    response_model=list[dict],
)
async def list_drivers(
    user: User = Depends(
        require_role("provider_owner", "provider_operations_manager")
    ),
    db: AsyncSession = Depends(get_db),
):
    """GET /provider/drivers — list all drivers for this provider.

    Returns drivers with KYC status and active task count.
    """
    provider = await provider_service.get_provider_for_user(user, db)

    result = await db.execute(
        select(User)
        .where(
            User.provider_id == provider.id,
            User.role == "driver",
        )
        .order_by(User.created_at.desc())
    )
    drivers = result.scalars().all()

    return [await _build_driver_response(d, db) for d in drivers]


@router.post(
    "/drivers",
    response_model=dict,
    status_code=201,
)
async def add_driver(
    body: AddDriverDTO,
    user: User = Depends(
        require_role("provider_owner", "provider_operations_manager")
    ),
    db: AsyncSession = Depends(get_db),
):
    """POST /provider/drivers — add a new driver to this provider.

    Creates a user with role='driver', provider_id set to the authenticated
    provider, and kyc_status='pending'. Uses the provided password (not
    auto-generated) so the provider can share it with the driver.

    BR-AUTH-008: Created by the role directly above them.
    """
    from app.core.security import hash_password

    provider = await provider_service.get_provider_for_user(user, db)

    # Check email/phone uniqueness — drivers use phone as identifier
    existing = await db.execute(
        select(User.id).where(User.phone == body.phone)
    )
    if existing.scalar_one_or_none() is not None:
        raise AppException(
            409, "CONFLICT", "A user with this phone number already exists"
        )

    # Create the driver user with an email derived from phone
    # (drivers typically don't have email — use phone@driver.torqe.in as placeholder)
    driver_email = f"{body.phone}@driver.torqe.in"

    # Also check email uniqueness
    email_check = await db.execute(
        select(User.id).where(func.lower(User.email) == driver_email.lower())
    )
    if email_check.scalar_one_or_none() is not None:
        raise AppException(
            409, "CONFLICT", "A user with this phone number already exists"
        )

    driver_user = User(
        name=body.full_name,
        email=driver_email,
        phone=body.phone,
        password_hash=hash_password(body.password),
        role="driver",
        provider_id=provider.id,
        kyc_status="pending",
        must_change_password=False,  # Provider sets the password
        status="active",
    )
    db.add(driver_user)
    await db.flush()
    await db.commit()
    await db.refresh(driver_user)

    return await _build_driver_response(driver_user, db)


@router.put(
    "/drivers/{driver_id}/toggle-status",
    response_model=dict,
)
async def toggle_driver_status(
    driver_id: int,
    user: User = Depends(
        require_role("provider_owner", "provider_operations_manager")
    ),
    db: AsyncSession = Depends(get_db),
):
    """PUT /provider/drivers/{id}/toggle-status — toggle driver active/inactive.

    Only drivers belonging to the same provider can be toggled.
    """
    provider = await provider_service.get_provider_for_user(user, db)

    driver_user = await db.get(User, driver_id)
    if driver_user is None or driver_user.role != "driver":
        raise AppException(404, "NOT_FOUND", "Driver not found")
    if driver_user.provider_id != provider.id:
        raise AppException(403, "FORBIDDEN", "Driver does not belong to your provider")

    # Toggle status
    driver_user.status = "inactive" if driver_user.status == "active" else "active"
    await db.flush()
    await db.commit()
    await db.refresh(driver_user)

    return await _build_driver_response(driver_user, db)
