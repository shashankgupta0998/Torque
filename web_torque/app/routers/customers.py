"""
Customer router — MOD-007, SPECS §4.6.

Endpoints for customer self-service: profile, addresses, vehicles, bookings.

ARCH-001: RBAC via Depends() on every route.
Auth levels per §4.6:
  GET/PUT /customers/me               → Bearer (customer)
  Addresses CRUD                      → Bearer (customer)
  GET /customers/me/vehicles          → Bearer (customer, kyc=verified)
  GET /customers/me/vehicles/{id}     → Bearer (customer)
  DELETE /customers/me/vehicles/{id}  → Bearer (customer)
  GET /customers/me/bookings          → Bearer (customer)
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from pydantic import BaseModel, Field

from app.core.database import get_db
from app.core.errors import AppException
from app.dependencies.auth import get_current_user, require_kyc_verified
from app.models.user import User
from app.models.vehicle import Vehicle
from app.models.vehicle_usage import VehicleUsage
from app.repositories import (
    booking_repo,
    insight_repo,
    user_repo,
    vehicle_repo,
    whatsapp_repo,
)
from app.services import whatsapp_service
from app.schemas.common import PaginatedResponse, PaginationMeta
from app.schemas.customer import (
    AddressDTO,
    AddressResponse,
    BookingListItem,
    CustomerProfile,
    UpdateCustomerProfileDTO,
    VehicleListResponse,
)

router = APIRouter(tags=["Customer"])


# ── Profile ──────────────────────────────────────────────────────────


@router.get(
    "/customers/me",
    response_model=CustomerProfile,
)
async def get_my_profile(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """GET /customers/me — get current customer profile.

    Bearer (customer). Does not require KYC — customer needs to see
    their own profile even before KYC.
    """
    if user.role != "customer":
        raise AppException(403, "FORBIDDEN", "Only customers can access this endpoint")
    return CustomerProfile.model_validate(user)


@router.put(
    "/customers/me",
    response_model=CustomerProfile,
)
async def update_my_profile(
    body: UpdateCustomerProfileDTO,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """PUT /customers/me — update customer profile.

    Bearer (customer). Only name can be updated (BR-KYC-006: verified_name
    is locked after KYC — but display name in User table is editable).
    """
    if user.role != "customer":
        raise AppException(403, "FORBIDDEN", "Only customers can access this endpoint")

    updates = body.model_dump(exclude_unset=True)
    if updates:
        user = await user_repo.update_profile(db, user, **updates)
    await db.commit()
    return CustomerProfile.model_validate(user)


# ── Addresses ────────────────────────────────────────────────────────


def _require_customer(user: User) -> None:
    """Inline role check for customer-only endpoints."""
    if user.role != "customer":
        raise AppException(403, "FORBIDDEN", "Only customers can access this endpoint")


@router.get(
    "/customers/me/addresses",
    response_model=list[AddressResponse],
)
async def list_addresses(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """GET /customers/me/addresses — list customer addresses.

    Bearer (customer). No KYC gate — per §4.6.
    """
    _require_customer(user)

    from app.models.address import Address

    result = await db.execute(
        select(Address)
        .where(Address.customer_id == user.id)
        .order_by(Address.created_at.desc())
    )
    addresses = result.scalars().all()
    return [AddressResponse.model_validate(a) for a in addresses]


@router.post(
    "/customers/me/addresses",
    response_model=AddressResponse,
    status_code=201,
)
async def create_address(
    body: AddressDTO,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """POST /customers/me/addresses — add a new address.

    Bearer (customer). No KYC gate — per §4.6.
    """
    _require_customer(user)

    from app.models.address import Address

    address = Address(
        customer_id=user.id,
        label=body.label,
        address_line1=body.address_line1,
        address_line2=body.address_line2,
        city=body.city,
        state=body.state,
        pincode=body.pincode,
        lat=body.lat,
        lng=body.lng,
    )
    db.add(address)
    await db.flush()
    await db.commit()
    return AddressResponse.model_validate(address)


@router.delete(
    "/customers/me/addresses/{address_id}",
)
async def delete_address(
    address_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """DELETE /customers/me/addresses/{id} — remove an address.

    Bearer (customer). No KYC gate — per §4.6.
    """
    _require_customer(user)

    from app.models.address import Address

    address = await db.get(Address, address_id)
    if address is None or address.customer_id != user.id:
        raise AppException(404, "NOT_FOUND", "Address not found")

    await db.delete(address)
    await db.commit()
    return {"success": True}


# ── Vehicles ─────────────────────────────────────────────────────────


class AddVehicleDTO(BaseModel):
    """Request for POST /customers/me/vehicles — add a vehicle manually.

    BR-USAGE-001: a minimal driving profile is mandatory at registration —
    a request without terrain_profile + monthly_km_band is rejected 422.
    """

    registration_number: str = Field(..., min_length=4, max_length=20)
    terrain_profile: Literal["city", "highway", "mixed", "rough"]
    monthly_km_band: Literal["lt_500", "500_1500", "1500_3000", "gt_3000"]


@router.post(
    "/customers/me/vehicles",
    response_model=VehicleListResponse,
    status_code=201,
)
async def add_vehicle(
    body: AddVehicleDTO,
    user: User = Depends(require_kyc_verified),
    db: AsyncSession = Depends(get_db),
):
    """POST /customers/me/vehicles — add vehicle with manual entry fallback.

    Bearer (customer, kyc=verified).
    In dev mode, creates the vehicle directly without RC verification.
    In production, this should redirect to POST /kyc/vehicle/verify for RC check.
    BR-VEH-003: registration_number normalised (uppercase, no spaces/hyphens).
    BR-VEH-008: registration_number unique platform-wide.
    """
    import re

    reg = re.sub(r"[\s\-]", "", body.registration_number.strip().upper())

    # Check uniqueness (BR-VEH-008)
    if await vehicle_repo.registration_exists(db, reg):
        raise AppException(409, "CONFLICT", "A vehicle with this registration number already exists")

    vehicle = Vehicle(
        customer_id=user.id,
        registration_number=reg,
        make="Unknown",
        model_name="Unknown",
        year=2024,
        fuel_type="petrol",
        vehicle_type="car",
        rc_owner_name=user.name or "Owner",
        verification_source="manual",
        verification_status="pending",
        status="active",
    )
    db.add(vehicle)
    await db.flush()

    # BR-USAGE-001: persist the minimal driving profile alongside the vehicle
    db.add(
        VehicleUsage(
            vehicle_id=vehicle.id,
            terrain_profile=body.terrain_profile,
            monthly_km_band=body.monthly_km_band,
            profile_source="registration",
        )
    )
    await db.commit()
    await db.refresh(vehicle)

    return VehicleListResponse(
        id=vehicle.id,
        customer_id=vehicle.customer_id,
        registration_number=vehicle.registration_number,
        make=vehicle.make,
        model=vehicle.model_name,
        year=vehicle.year,
        fuel_type=vehicle.fuel_type or "petrol",
        vehicle_type=vehicle.vehicle_type or "car",
        terrain_profile=body.terrain_profile,
        monthly_km_band=body.monthly_km_band,
        verification_source=vehicle.verification_source,
        verification_status=vehicle.verification_status,
        rc_expiry_date=vehicle.rc_expiry_date,
        status=vehicle.status,
        created_at=vehicle.created_at,
    )


@router.get(
    "/customers/me/vehicles",
    response_model=list[VehicleListResponse],
)
async def list_vehicles(
    user: User = Depends(require_kyc_verified),
    db: AsyncSession = Depends(get_db),
):
    """GET /customers/me/vehicles — list customer's active vehicles.

    Bearer (customer, kyc=verified).
    BR-VEH-011: rc_owner_name NEVER returned.
    """
    vehicles = await vehicle_repo.get_customer_vehicles(db, user.id)
    result = []
    for v in vehicles:
        usage = await db.get(VehicleUsage, v.id)
        result.append(
            VehicleListResponse(
                id=v.id,
                customer_id=v.customer_id,
                registration_number=v.registration_number,
                make=v.make,
                model=v.model_name,
                year=v.year,
                fuel_type=v.fuel_type or "petrol",
                vehicle_type=v.vehicle_type or "car",
                terrain_profile=usage.terrain_profile if usage else None,
                monthly_km_band=usage.monthly_km_band if usage else None,
                verification_source=v.verification_source,
                verification_status=v.verification_status,
                rc_expiry_date=v.rc_expiry_date,
                status=v.status,
                created_at=v.created_at,
            )
        )
    return result


@router.get(
    "/customers/me/vehicles/{vehicle_id}",
    response_model=VehicleListResponse,
)
async def get_vehicle(
    vehicle_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """GET /customers/me/vehicles/{id} — get a specific vehicle.

    Bearer (customer).
    BR-VEH-011: rc_owner_name NEVER returned.
    """
    if user.role != "customer":
        raise AppException(403, "FORBIDDEN", "Only customers can access this endpoint")

    vehicle = await vehicle_repo.get_by_id(db, vehicle_id)
    if vehicle is None or vehicle.customer_id != user.id:
        raise AppException(404, "NOT_FOUND", "Vehicle not found")

    usage = await db.get(VehicleUsage, vehicle.id)
    return VehicleListResponse(
        id=vehicle.id,
        customer_id=vehicle.customer_id,
        registration_number=vehicle.registration_number,
        make=vehicle.make,
        model=vehicle.model_name,
        year=vehicle.year,
        fuel_type=vehicle.fuel_type or "petrol",
        vehicle_type=vehicle.vehicle_type or "car",
        terrain_profile=usage.terrain_profile if usage else None,
        monthly_km_band=usage.monthly_km_band if usage else None,
        verification_source=vehicle.verification_source,
        verification_status=vehicle.verification_status,
        rc_expiry_date=vehicle.rc_expiry_date,
        status=vehicle.status,
        created_at=vehicle.created_at,
    )


@router.delete(
    "/customers/me/vehicles/{vehicle_id}",
)
async def delete_vehicle(
    vehicle_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """DELETE /customers/me/vehicles/{id} — soft-delete a vehicle.

    Bearer (customer). No KYC gate — per §4.6.
    BR-VEH-010: Cannot delete a vehicle with an active booking.
    """
    _require_customer(user)

    vehicle = await vehicle_repo.get_by_id(db, vehicle_id)
    if vehicle is None or vehicle.customer_id != user.id:
        raise AppException(404, "NOT_FOUND", "Vehicle not found")

    if vehicle.status == "deleted":
        raise AppException(404, "NOT_FOUND", "Vehicle already deleted")

    # BR-VEH-010: Check for active bookings
    if await vehicle_repo.has_active_bookings(db, vehicle_id):
        raise AppException(
            409, "CONFLICT", "Cannot delete a vehicle with active bookings"
        )

    await vehicle_repo.soft_delete(db, vehicle_id)
    await db.commit()
    return {"success": True}


# ── Vehicle driving profile (MOD-024) ────────────────────────────────


class VehicleUsageDTO(BaseModel):
    """Request for POST /customers/me/vehicles/{id}/usage."""

    terrain_profile: Literal["city", "highway", "mixed", "rough"]
    monthly_km_band: Literal["lt_500", "500_1500", "1500_3000", "gt_3000"]


class VehicleUsageResponse(BaseModel):
    """Driving profile for a vehicle."""

    vehicle_id: int
    terrain_profile: str
    monthly_km_band: str
    profile_source: str
    profile_updated_at: datetime
    calibration_note: str | None = None


async def _owned_vehicle_or_404(
    vehicle_id: int, user: User, db: AsyncSession
) -> Vehicle:
    vehicle = await vehicle_repo.get_by_id(db, vehicle_id)
    if vehicle is None or vehicle.customer_id != user.id:
        raise AppException(404, "NOT_FOUND", "Vehicle not found")
    return vehicle


@router.post(
    "/customers/me/vehicles/{vehicle_id}/usage",
    response_model=VehicleUsageResponse,
)
async def set_vehicle_usage(
    vehicle_id: int,
    body: VehicleUsageDTO,
    user: User = Depends(require_kyc_verified),
    db: AsyncSession = Depends(get_db),
):
    """POST /customers/me/vehicles/{id}/usage — set/update the driving profile.

    BR-USAGE-001. Upserts the vehicle_usage row.
    """
    await _owned_vehicle_or_404(vehicle_id, user, db)

    usage = await db.get(VehicleUsage, vehicle_id)
    if usage is None:
        usage = VehicleUsage(
            vehicle_id=vehicle_id,
            terrain_profile=body.terrain_profile,
            monthly_km_band=body.monthly_km_band,
            profile_source="registration",
        )
        db.add(usage)
    else:
        usage.terrain_profile = body.terrain_profile
        usage.monthly_km_band = body.monthly_km_band
        # the customer re-set their profile by hand — clear any stale
        # calibration note from a prior odometer correction
        usage.calibration_note = None
    await db.commit()
    await db.refresh(usage)

    return VehicleUsageResponse(
        vehicle_id=usage.vehicle_id,
        terrain_profile=usage.terrain_profile,
        monthly_km_band=usage.monthly_km_band,
        profile_source=usage.profile_source,
        profile_updated_at=usage.profile_updated_at,
        calibration_note=usage.calibration_note,
    )


@router.get(
    "/customers/me/vehicles/{vehicle_id}/usage",
    response_model=VehicleUsageResponse,
)
async def get_vehicle_usage(
    vehicle_id: int,
    user: User = Depends(require_kyc_verified),
    db: AsyncSession = Depends(get_db),
):
    """GET /customers/me/vehicles/{id}/usage — read the driving profile."""
    await _owned_vehicle_or_404(vehicle_id, user, db)

    usage = await db.get(VehicleUsage, vehicle_id)
    if usage is None:
        raise AppException(404, "NOT_FOUND", "No driving profile for this vehicle")

    return VehicleUsageResponse(
        vehicle_id=usage.vehicle_id,
        terrain_profile=usage.terrain_profile,
        monthly_km_band=usage.monthly_km_band,
        profile_source=usage.profile_source,
        profile_updated_at=usage.profile_updated_at,
        calibration_note=usage.calibration_note,
    )


# ── Maintenance panel (MOD-026) ──────────────────────────────────────


class MaintenanceInsightItem(BaseModel):
    """One precomputed maintenance insight for a task."""

    task_code: str
    task_label: str
    status: str  # due | due_soon | not_due | not_needed
    recommendation: str
    reason: str
    interval_km: int | None
    interval_months: int | None
    generated_at: datetime


class VehicleMaintenancePanel(BaseModel):
    """A vehicle and its precomputed maintenance insights."""

    vehicle_id: int
    make: str
    model: str
    year: int
    registration_number: str
    insights: list[MaintenanceInsightItem]


@router.get(
    "/customers/me/maintenance",
    response_model=list[VehicleMaintenancePanel],
)
async def get_maintenance_panel(
    user: User = Depends(require_kyc_verified),
    db: AsyncSession = Depends(get_db),
):
    """GET /customers/me/maintenance — every vehicle with its maintenance insights.

    A pure read of precomputed `maintenance_insights` rows (ARCH-021) — fast,
    never a live computation. `not_needed` insights are returned alongside `due`
    ones; the panel renders them with equal prominence.
    """
    vehicles = await vehicle_repo.get_customer_vehicles(db, user.id)
    insights = await insight_repo.list_for_vehicles(db, [v.id for v in vehicles])

    by_vehicle: dict[int, list] = {}
    for ins in insights:
        by_vehicle.setdefault(ins.vehicle_id, []).append(ins)

    return [
        VehicleMaintenancePanel(
            vehicle_id=v.id,
            make=v.make,
            model=v.model_name,
            year=v.year,
            registration_number=v.registration_number,
            insights=[
                MaintenanceInsightItem(
                    task_code=ins.task_code,
                    task_label=ins.task_label,
                    status=ins.status,
                    recommendation=ins.recommendation,
                    reason=ins.reason,
                    interval_km=ins.interval_km,
                    interval_months=ins.interval_months,
                    generated_at=ins.generated_at,
                )
                for ins in by_vehicle.get(v.id, [])
            ],
        )
        for v in vehicles
    ]


# ── WhatsApp channel (MOD-027) ───────────────────────────────────────


class WhatsAppStatusResponse(BaseModel):
    """A customer's WhatsApp channel state."""

    opted_in: bool
    window_open: bool


def _whatsapp_status(conversation) -> WhatsAppStatusResponse:
    from datetime import datetime, timezone

    if conversation is None:
        return WhatsAppStatusResponse(opted_in=False, window_open=False)
    return WhatsAppStatusResponse(
        opted_in=conversation.opted_in,
        window_open=whatsapp_service.is_window_open(
            conversation.window_expires_at, datetime.now(timezone.utc)
        ),
    )


@router.get(
    "/customers/me/whatsapp",
    response_model=WhatsAppStatusResponse,
)
async def get_whatsapp_status(
    user: User = Depends(require_kyc_verified),
    db: AsyncSession = Depends(get_db),
):
    """GET /customers/me/whatsapp — the customer's WhatsApp opt-in state."""
    conversation = await whatsapp_repo.get_by_customer(db, user.id)
    return _whatsapp_status(conversation)


@router.post(
    "/customers/me/whatsapp/opt-in",
    response_model=WhatsAppStatusResponse,
)
async def whatsapp_opt_in(
    user: User = Depends(require_kyc_verified),
    db: AsyncSession = Depends(get_db),
):
    """POST /customers/me/whatsapp/opt-in — opt in to the WhatsApp channel.

    No WhatsApp message is ever sent until the customer opts in here (ARCH-024).
    The customer's account phone number is used as the WhatsApp identity.
    """
    conversation = await whatsapp_service.opt_in(db, user.id, user.phone)
    await db.commit()
    await db.refresh(conversation)
    return _whatsapp_status(conversation)


@router.post(
    "/customers/me/whatsapp/opt-out",
    response_model=WhatsAppStatusResponse,
)
async def whatsapp_opt_out(
    user: User = Depends(require_kyc_verified),
    db: AsyncSession = Depends(get_db),
):
    """POST /customers/me/whatsapp/opt-out — withdraw the WhatsApp opt-in."""
    await whatsapp_service.opt_out(db, user.id)
    await db.commit()
    conversation = await whatsapp_repo.get_by_customer(db, user.id)
    return _whatsapp_status(conversation)


# ── Bookings ─────────────────────────────────────────────────────────


@router.get(
    "/customers/me/bookings",
    response_model=PaginatedResponse,
)
async def list_bookings(
    status: str | None = Query(None, description="Filter by booking status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """GET /customers/me/bookings — list customer bookings.

    Bearer (customer). No KYC gate — per §4.6. Paginated with optional status filter.
    """
    _require_customer(user)

    # ARCH-004: Use repository for all DB queries
    total = await booking_repo.count_customer_bookings(db, user.id, status=status)

    offset = (page - 1) * page_size
    bookings = await booking_repo.get_customer_bookings(
        db, user.id, status=status, limit=page_size, offset=offset
    )

    total_pages = (total + page_size - 1) // page_size if total > 0 else 0

    return PaginatedResponse(
        data=[BookingListItem.model_validate(b).model_dump() for b in bookings],
        meta=PaginationMeta(
            page=page,
            page_size=page_size,
            total=total,
            total_pages=total_pages,
        ),
    )
