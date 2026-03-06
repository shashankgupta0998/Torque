"""
Invoice repository — DB operations for Invoice.

ARCH-004: All DB queries go through the repository layer.
BR-PAY-006: Invoice generated when booking transitions to 'ready'.
HDQ-016: invoice_number for GST compliance.
"""

from __future__ import annotations

from typing import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppException
from app.models.invoice import Invoice


async def get_by_id(
    db: AsyncSession, invoice_id: int
) -> Invoice | None:
    """Fetch an invoice by ID."""
    return await db.get(Invoice, invoice_id)


async def get_or_404(
    db: AsyncSession, invoice_id: int
) -> Invoice:
    """Fetch an invoice by ID or raise 404."""
    invoice = await db.get(Invoice, invoice_id)
    if invoice is None:
        raise AppException(404, "NOT_FOUND", "Invoice not found")
    return invoice


async def get_by_booking_id(
    db: AsyncSession, booking_id: int
) -> Invoice | None:
    """Fetch the invoice for a booking (UNIQUE constraint: max 1 per booking)."""
    result = await db.execute(
        select(Invoice).where(Invoice.booking_id == booking_id)
    )
    return result.scalar_one_or_none()


async def create(
    db: AsyncSession,
    **kwargs,
) -> Invoice:
    """Create a new invoice."""
    invoice = Invoice(**kwargs)
    db.add(invoice)
    await db.flush()
    return invoice


async def get_provider_invoices(
    db: AsyncSession,
    provider_id: int,
    *,
    limit: int = 50,
    offset: int = 0,
) -> Sequence[Invoice]:
    """Fetch invoices for a provider (via booking JOIN).

    Used in provider portal and monthly invoice generation.
    """
    from app.models.booking import Booking

    result = await db.execute(
        select(Invoice)
        .join(Booking, Invoice.booking_id == Booking.id)
        .where(Booking.provider_id == provider_id)
        .order_by(Invoice.issued_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return result.scalars().all()
