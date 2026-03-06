"""
Provider repository — DB operations for ServiceProvider and ProviderSlab.

ARCH-004: All DB queries go through the repository layer.
"""

from __future__ import annotations

from typing import Sequence

from sqlalchemy import select, func, and_, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.provider import ServiceProvider, ProviderSlab
from app.models.user import User


# ── ServiceProvider ──────────────────────────────────────────────────


async def get_by_id(
    db: AsyncSession, provider_id: int
) -> ServiceProvider | None:
    """Fetch a provider by primary key."""
    return await db.get(ServiceProvider, provider_id)


async def get_or_404(
    db: AsyncSession, provider_id: int
) -> ServiceProvider:
    """Fetch a provider or raise 404."""
    provider = await db.get(ServiceProvider, provider_id)
    if provider is None:
        from app.core.errors import AppException

        raise AppException(404, "NOT_FOUND", "Provider not found")
    return provider


async def get_by_user_id(
    db: AsyncSession, user_id: int
) -> ServiceProvider | None:
    """Fetch a provider by its owner's user_id."""
    result = await db.execute(
        select(ServiceProvider).where(ServiceProvider.user_id == user_id)
    )
    return result.scalar_one_or_none()


async def get_provider_for_user(
    db: AsyncSession, user: User
) -> ServiceProvider | None:
    """Fetch a provider associated with a user (via user.provider_id)."""
    if user.provider_id is None:
        return None
    return await db.get(ServiceProvider, user.provider_id)


async def update_profile(
    db: AsyncSession,
    provider: ServiceProvider,
    **kwargs: object,
) -> ServiceProvider:
    """Update provider profile fields.

    Only updates fields that are provided (non-None).
    """
    for key, value in kwargs.items():
        if value is not None and hasattr(provider, key):
            setattr(provider, key, value)
    await db.flush()
    return provider


async def update_working_hours(
    db: AsyncSession,
    provider_id: int,
    working_hours: dict,
) -> ServiceProvider:
    """Update provider working hours (JSONB)."""
    provider = await get_or_404(db, provider_id)
    provider.working_hours = working_hours
    await db.flush()
    return provider


async def update_blocked_dates(
    db: AsyncSession,
    provider_id: int,
    blocked_dates: list[str],
) -> ServiceProvider:
    """Update provider blocked dates (JSONB array)."""
    provider = await get_or_404(db, provider_id)
    provider.blocked_dates = blocked_dates
    await db.flush()
    return provider


async def update_bay_count(
    db: AsyncSession,
    provider_id: int,
    bay_count: int,
) -> ServiceProvider:
    """Update provider bay count.

    BR-SLOT-004: bay_count set by Provider Owner only.
    """
    provider = await get_or_404(db, provider_id)
    provider.bay_count = bay_count
    await db.flush()
    return provider


async def reinstate_invoice_status(
    db: AsyncSession, provider_id: int
) -> None:
    """Reinstate provider invoice_status to 'good' after settlement.

    BR-PAY-009: Admin marking invoice settled reinstates provider immediately.
    """
    await db.execute(
        update(ServiceProvider)
        .where(ServiceProvider.id == provider_id)
        .values(invoice_status="good")
    )
    await db.flush()


async def get_staff_members(
    db: AsyncSession, provider_id: int
) -> Sequence[User]:
    """Fetch all staff members (non-admin) for a provider."""
    result = await db.execute(
        select(User)
        .where(
            and_(
                User.provider_id == provider_id,
                User.status == "active",
            )
        )
        .order_by(User.created_at)
    )
    return result.scalars().all()


# ── ProviderSlab ─────────────────────────────────────────────────────


async def get_slabs(
    db: AsyncSession, provider_id: int
) -> Sequence[ProviderSlab]:
    """Fetch all slabs for a provider ordered by bookings_from."""
    result = await db.execute(
        select(ProviderSlab)
        .where(ProviderSlab.provider_id == provider_id)
        .order_by(ProviderSlab.bookings_from)
    )
    return result.scalars().all()


async def replace_slabs(
    db: AsyncSession,
    provider_id: int,
    slabs: list[dict],
) -> Sequence[ProviderSlab]:
    """Full replace of slab structure.

    SPECS §4.14: POST /admin/providers/{id}/slabs — full replace, not append.
    Deletes all existing slabs and inserts new ones.
    """
    # Delete existing slabs
    existing = await get_slabs(db, provider_id)
    for slab in existing:
        await db.delete(slab)
    await db.flush()

    # Insert new slabs
    new_slabs = []
    for slab_data in slabs:
        slab = ProviderSlab(
            provider_id=provider_id,
            bookings_from=slab_data["bookings_from"],
            bookings_to=slab_data.get("bookings_to"),
            fee_amount=slab_data["fee_amount"],
        )
        db.add(slab)
        new_slabs.append(slab)

    await db.flush()
    return new_slabs


# ── Admin provider management ───────────────────────────────────────


async def get_all(
    db: AsyncSession,
    *,
    city: str | None = None,
    status: str | None = None,
    invoice_status: str | None = None,
    verification_status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> Sequence[ServiceProvider]:
    """Fetch providers with optional filters for admin list view."""
    query = select(ServiceProvider)
    if city:
        query = query.where(ServiceProvider.city == city)
    if status:
        query = query.where(ServiceProvider.status == status)
    if invoice_status:
        query = query.where(ServiceProvider.invoice_status == invoice_status)
    if verification_status:
        query = query.where(ServiceProvider.verification_status == verification_status)
    query = query.order_by(ServiceProvider.created_at.desc()).limit(limit).offset(offset)
    result = await db.execute(query)
    return result.scalars().all()


async def count_all(
    db: AsyncSession,
    *,
    city: str | None = None,
    status: str | None = None,
    invoice_status: str | None = None,
    verification_status: str | None = None,
) -> int:
    """Count providers with optional filters."""
    query = select(func.count(ServiceProvider.id))
    if city:
        query = query.where(ServiceProvider.city == city)
    if status:
        query = query.where(ServiceProvider.status == status)
    if invoice_status:
        query = query.where(ServiceProvider.invoice_status == invoice_status)
    if verification_status:
        query = query.where(ServiceProvider.verification_status == verification_status)
    result = await db.execute(query)
    return result.scalar() or 0


async def create(
    db: AsyncSession,
    *,
    user_id: int,
    business_name: str,
    address: str,
    city: str,
) -> ServiceProvider:
    """Create a new service provider (admin action)."""
    provider = ServiceProvider(
        user_id=user_id,
        business_name=business_name,
        address=address,
        city=city,
        status="active",
        verification_status="pending",
    )
    db.add(provider)
    await db.flush()
    return provider
