"""
Quote request repository — DB operations for QuoteRequest.

ARCH-004: All DB queries go through the repository layer.
BR-CREQ-001: Vehicle lock check via has_active_for_vehicle().
"""

from __future__ import annotations

from typing import Sequence

from sqlalchemy import and_, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppException
from app.models.quote import QuoteRequest


async def get_by_id(
    db: AsyncSession, quote_id: int
) -> QuoteRequest | None:
    """Fetch a quote request by ID."""
    return await db.get(QuoteRequest, quote_id)


async def get_or_404(
    db: AsyncSession, quote_id: int
) -> QuoteRequest:
    """Fetch a quote request by ID or raise 404."""
    quote = await db.get(QuoteRequest, quote_id)
    if quote is None:
        raise AppException(404, "NOT_FOUND", "Quote request not found")
    return quote


async def has_active_for_vehicle(
    db: AsyncSession, vehicle_id: int
) -> bool:
    """Check if a vehicle has an active quote request.

    BR-CREQ-001: One active quote request per vehicle at a time.
    Active = status IN ('pending', 'quote_sent').
    """
    result = await db.execute(
        select(func.count(QuoteRequest.id)).where(
            and_(
                QuoteRequest.vehicle_id == vehicle_id,
                QuoteRequest.status.in_(["pending", "quote_sent"]),
            )
        )
    )
    return (result.scalar() or 0) > 0


async def get_customer_quotes(
    db: AsyncSession,
    customer_id: int,
    *,
    status: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> Sequence[QuoteRequest]:
    """Fetch quote requests for a customer."""
    query = select(QuoteRequest).where(
        QuoteRequest.customer_id == customer_id
    )
    if status:
        query = query.where(QuoteRequest.status == status)
    query = query.order_by(QuoteRequest.created_at.desc()).limit(limit).offset(offset)
    result = await db.execute(query)
    return result.scalars().all()


async def count_customer_quotes(
    db: AsyncSession,
    customer_id: int,
    *,
    status: str | None = None,
) -> int:
    """Count quote requests for a customer."""
    query = select(func.count(QuoteRequest.id)).where(
        QuoteRequest.customer_id == customer_id
    )
    if status:
        query = query.where(QuoteRequest.status == status)
    result = await db.execute(query)
    return result.scalar() or 0


async def get_provider_quotes(
    db: AsyncSession,
    provider_id: int,
    *,
    status: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> Sequence[QuoteRequest]:
    """Fetch quote requests for a provider."""
    query = select(QuoteRequest).where(
        QuoteRequest.provider_id == provider_id
    )
    if status:
        query = query.where(QuoteRequest.status == status)
    query = query.order_by(QuoteRequest.created_at.desc()).limit(limit).offset(offset)
    result = await db.execute(query)
    return result.scalars().all()


async def count_provider_quotes(
    db: AsyncSession,
    provider_id: int,
    *,
    status: str | None = None,
) -> int:
    """Count quote requests for a provider."""
    query = select(func.count(QuoteRequest.id)).where(
        QuoteRequest.provider_id == provider_id
    )
    if status:
        query = query.where(QuoteRequest.status == status)
    result = await db.execute(query)
    return result.scalar() or 0


async def create(db: AsyncSession, **kwargs) -> QuoteRequest:
    """Create a new quote request."""
    quote = QuoteRequest(**kwargs)
    db.add(quote)
    await db.flush()
    return quote
