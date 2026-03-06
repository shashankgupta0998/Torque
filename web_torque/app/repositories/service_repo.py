"""
Service repository — DB operations for Service and ServiceCategory.

ARCH-004: All DB queries go through the repository layer.
HDQ-014: UNIQUE(provider_id, name) on services prevents duplicates.
"""

from __future__ import annotations

from typing import Sequence

from sqlalchemy import select, func, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppException
from app.models.service import Service, ServiceCategory


# ── ServiceCategory ──────────────────────────────────────────────────


async def get_categories(
    db: AsyncSession,
    status: str = "active",
) -> Sequence[ServiceCategory]:
    """Fetch all service categories, optionally filtered by status."""
    result = await db.execute(
        select(ServiceCategory)
        .where(ServiceCategory.status == status)
        .order_by(ServiceCategory.name)
    )
    return result.scalars().all()


async def get_category_by_id(
    db: AsyncSession, category_id: int
) -> ServiceCategory | None:
    """Fetch a category by primary key."""
    return await db.get(ServiceCategory, category_id)


# ── Service ──────────────────────────────────────────────────────────


async def get_by_id(db: AsyncSession, service_id: int) -> Service | None:
    """Fetch a service by primary key."""
    return await db.get(Service, service_id)


async def get_or_404(db: AsyncSession, service_id: int) -> Service:
    """Fetch a service or raise 404."""
    service = await db.get(Service, service_id)
    if service is None:
        raise AppException(404, "NOT_FOUND", "Service not found")
    return service


async def get_provider_services(
    db: AsyncSession,
    provider_id: int,
    *,
    status: str | None = None,
    vehicle_type: str | None = None,
) -> Sequence[Service]:
    """Fetch all services for a provider with optional filters."""
    query = select(Service).where(Service.provider_id == provider_id)

    if status:
        query = query.where(Service.status == status)

    if vehicle_type:
        # Match services that support this vehicle type or "both"
        query = query.where(
            Service.vehicle_types.in_([vehicle_type, "both", None])
        )

    query = query.order_by(Service.name)
    result = await db.execute(query)
    return result.scalars().all()


async def name_exists_for_provider(
    db: AsyncSession, provider_id: int, name: str, *, exclude_id: int | None = None
) -> bool:
    """Check if a service name already exists for this provider.

    HDQ-014: UNIQUE(provider_id, name) prevents duplicates.
    """
    query = select(Service.id).where(
        and_(
            Service.provider_id == provider_id,
            func.lower(Service.name) == name.lower(),
        )
    )
    if exclude_id:
        query = query.where(Service.id != exclude_id)

    result = await db.execute(query)
    return result.scalar_one_or_none() is not None


async def create_service(
    db: AsyncSession,
    *,
    provider_id: int,
    category_id: int,
    name: str,
    description: str | None = None,
    price: float,
    estimated_duration_mins: int,
    vehicle_types: str | None = "both",
) -> Service:
    """Create a new service for a provider."""
    service = Service(
        provider_id=provider_id,
        category_id=category_id,
        name=name,
        description=description,
        price=price,
        estimated_duration_mins=estimated_duration_mins,
        vehicle_types=vehicle_types,
        status="active",
    )
    db.add(service)
    await db.flush()
    return service


async def update_service(
    db: AsyncSession,
    service: Service,
    **kwargs: object,
) -> Service:
    """Update service fields."""
    for key, value in kwargs.items():
        if value is not None and hasattr(service, key):
            setattr(service, key, value)
    await db.flush()
    return service


async def count_provider_services(
    db: AsyncSession, provider_id: int
) -> int:
    """Count active services for a provider."""
    result = await db.execute(
        select(func.count(Service.id)).where(
            and_(
                Service.provider_id == provider_id,
                Service.status == "active",
            )
        )
    )
    return result.scalar() or 0
