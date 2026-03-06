"""
MonthlyInvoice repository — MOD-017, SPECS SS4.14.

ARCH-004: All DB queries go through the repository layer.
BR-PAY-007: get_by_provider_period for Celery job idempotency.
"""

from __future__ import annotations

from datetime import date
from typing import Optional, Sequence

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppException
from app.models.invoice import MonthlyInvoice


async def get_by_id(
    db: AsyncSession, invoice_id: int
) -> MonthlyInvoice | None:
    """Fetch a monthly invoice by primary key."""
    return await db.get(MonthlyInvoice, invoice_id)


async def get_or_404(
    db: AsyncSession, invoice_id: int
) -> MonthlyInvoice:
    """Fetch a monthly invoice by ID or raise 404."""
    invoice = await db.get(MonthlyInvoice, invoice_id)
    if invoice is None:
        raise AppException(404, "NOT_FOUND", "Monthly invoice not found")
    return invoice


async def get_all(
    db: AsyncSession,
    *,
    status: Optional[str] = None,
    provider_id: Optional[int] = None,
    limit: int = 50,
    offset: int = 0,
) -> Sequence[MonthlyInvoice]:
    """Filtered list of monthly invoices, ordered by created_at desc."""
    stmt = select(MonthlyInvoice)

    if status is not None:
        stmt = stmt.where(MonthlyInvoice.status == status)
    if provider_id is not None:
        stmt = stmt.where(MonthlyInvoice.provider_id == provider_id)

    stmt = stmt.order_by(MonthlyInvoice.created_at.desc()).limit(limit).offset(offset)
    result = await db.execute(stmt)
    return result.scalars().all()


async def count_all(
    db: AsyncSession,
    *,
    status: Optional[str] = None,
    provider_id: Optional[int] = None,
) -> int:
    """Filtered count of monthly invoices."""
    stmt = select(func.count(MonthlyInvoice.id))

    if status is not None:
        stmt = stmt.where(MonthlyInvoice.status == status)
    if provider_id is not None:
        stmt = stmt.where(MonthlyInvoice.provider_id == provider_id)

    result = await db.execute(stmt)
    return result.scalar_one()


async def get_by_provider_period(
    db: AsyncSession,
    provider_id: int,
    month: int,
    year: int,
) -> MonthlyInvoice | None:
    """Fetch invoice for a specific provider+month+year.

    BR-PAY-007: Used for idempotency in monthly invoice generation.
    UNIQUE(provider_id, month, year) enforced at DB level.
    """
    result = await db.execute(
        select(MonthlyInvoice).where(
            MonthlyInvoice.provider_id == provider_id,
            MonthlyInvoice.month == month,
            MonthlyInvoice.year == year,
        )
    )
    return result.scalar_one_or_none()


async def create(
    db: AsyncSession,
    **kwargs: object,
) -> MonthlyInvoice:
    """Create a new monthly invoice."""
    invoice = MonthlyInvoice(**kwargs)
    db.add(invoice)
    await db.flush()
    return invoice


async def settle(
    db: AsyncSession,
    invoice: MonthlyInvoice,
    admin_id: int,
) -> MonthlyInvoice:
    """Mark a monthly invoice as settled.

    Sets status='settled' and settled_at=now.
    Provider reinstatement (BR-PAY-009) is handled at the router level.
    """
    invoice.status = "settled"
    invoice.settled_at = func.now()
    await db.flush()
    return invoice


async def extend_grace(
    db: AsyncSession,
    invoice: MonthlyInvoice,
    new_due_date: date,
) -> MonthlyInvoice:
    """Extend the grace period for a monthly invoice."""
    invoice.grace_extended_until = new_due_date
    await db.flush()
    return invoice
