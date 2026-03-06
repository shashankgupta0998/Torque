"""
Vehicle repository — DB operations for Vehicle model.

ARCH-004: All DB queries go through the repository layer.
BR-VEH-008: registration_number unique platform-wide.
BR-VEH-009: Max vehicles per account enforced via count check.
BR-VEH-010: Cannot soft-delete a vehicle with an active booking.
"""

from __future__ import annotations

from typing import Sequence

from sqlalchemy import func, select, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.booking import Booking
from app.models.vehicle import Vehicle


async def get_by_id(db: AsyncSession, vehicle_id: int) -> Vehicle | None:
    """Fetch a vehicle by its primary key."""
    return await db.get(Vehicle, vehicle_id)


async def get_customer_vehicles(
    db: AsyncSession,
    customer_id: int,
    status: str = "active",
) -> Sequence[Vehicle]:
    """Fetch all vehicles for a customer, optionally filtered by status."""
    result = await db.execute(
        select(Vehicle)
        .where(
            and_(
                Vehicle.customer_id == customer_id,
                Vehicle.status == status,
            )
        )
        .order_by(Vehicle.created_at.desc())
    )
    return result.scalars().all()


async def registration_exists(
    db: AsyncSession, registration_number: str
) -> bool:
    """Check if a registration number already exists platform-wide.

    BR-VEH-008: Same vehicle cannot appear on two accounts.
    """
    result = await db.execute(
        select(Vehicle.id).where(
            Vehicle.registration_number == registration_number
        )
    )
    return result.scalar_one_or_none() is not None


async def count_active_for_customer(
    db: AsyncSession, customer_id: int
) -> int:
    """Count active vehicles for a customer.

    BR-VEH-009: Max vehicles per account check.
    """
    result = await db.execute(
        select(func.count(Vehicle.id)).where(
            and_(
                Vehicle.customer_id == customer_id,
                Vehicle.status == "active",
            )
        )
    )
    return result.scalar() or 0


async def has_active_bookings(
    db: AsyncSession, vehicle_id: int
) -> bool:
    """Check if a vehicle has any non-terminal bookings.

    BR-VEH-010: Cannot soft-delete a vehicle with an active booking.
    """
    result = await db.execute(
        select(Booking.id).where(
            and_(
                Booking.vehicle_id == vehicle_id,
                Booking.status.notin_(["cancelled", "completed"]),
            )
        )
    )
    return result.scalar_one_or_none() is not None


async def create_vehicle(
    db: AsyncSession,
    *,
    customer_id: int,
    registration_number: str,
    make: str,
    model_name: str,
    year: int,
    fuel_type: str | None,
    vehicle_type: str | None,
    rc_owner_name: str,
    rc_expiry_date: str | None = None,
) -> Vehicle:
    """Create a new Vehicle record.

    BR-VEH-002: All fields from DigiLocker RC response.
    BR-VEH-011: rc_owner_name encrypted via EncryptedString.
    """
    from datetime import date as date_type

    expiry = None
    if rc_expiry_date:
        try:
            expiry = date_type.fromisoformat(rc_expiry_date)
        except ValueError:
            expiry = None

    vehicle = Vehicle(
        customer_id=customer_id,
        registration_number=registration_number,
        make=make,
        model_name=model_name,
        year=year,
        fuel_type=fuel_type,
        vehicle_type=vehicle_type,
        rc_owner_name=rc_owner_name,
        rc_expiry_date=expiry,
        verification_source="digilocker",
        verification_status="verified",
        status="active",
    )
    db.add(vehicle)
    await db.flush()
    return vehicle


async def soft_delete(db: AsyncSession, vehicle_id: int) -> Vehicle | None:
    """Soft-delete a vehicle by setting status = 'deleted'.

    BR-VEH-010: Must check has_active_bookings first.
    """
    vehicle = await db.get(Vehicle, vehicle_id)
    if vehicle is not None:
        vehicle.status = "deleted"
        await db.flush()
    return vehicle
