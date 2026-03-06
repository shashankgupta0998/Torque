"""
Payment service — Razorpay payment operations and webhook dispatch.

CLAUDE.md Pattern 4: HMAC verify → idempotency check → write.
CLAUDE.md Pattern 6: GST snapshotting at booking creation.

BR-PAY-001 through BR-PAY-011 implemented here.
BR-GST-001 through BR-GST-005 for tax computation.
"""

from __future__ import annotations

import logging
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations import razorpay_client
from app.repositories import config_repo

logger = logging.getLogger(__name__)


# ── GST snapshotting (Pattern 6, BR-GST-001 through BR-GST-005) ──────


async def snapshot_booking_fee_with_gst(
    db: AsyncSession,
) -> tuple[Decimal, Decimal]:
    """Read booking_fee and gst_rate from PlatformConfig at booking creation time.

    Returns (base_fee, gst_amount).
    Both values are snapshotted onto the Booking row at creation time.
    NEVER recomputed post-creation (ARCH-018, BR-GST-003).

    BR-GST-002: Total charged = base_fee + gst_amount.
    BR-GST-005: Config keys: booking_fee, booking_fee_gst_rate.
    """
    base_fee = Decimal(await config_repo.get_value(db, "booking_fee"))
    gst_rate = Decimal(await config_repo.get_value(db, "booking_fee_gst_rate"))
    gst_amount = (base_fee * gst_rate / 100).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    return base_fee, gst_amount


# ── Razorpay order creation ──────────────────────────────────────────


async def create_booking_fee_order(
    booking_fee: Decimal,
    gst_amount: Decimal,
    receipt: str,
    booking_notes: dict | None = None,
) -> dict:
    """Create a Razorpay order for the booking fee + GST.

    BR-GST-002: Total = base + GST.
    BR-PAY-001: Amount locked from PlatformConfig at creation.

    Args:
        booking_fee: Base booking fee (Decimal).
        gst_amount:  GST on the booking fee (Decimal).
        receipt:     Idempotency key / receipt string.
        booking_notes: Optional metadata for Razorpay.

    Returns:
        Razorpay order dict (includes 'id' as the razorpay_order_id).
    """
    total = booking_fee + gst_amount
    return razorpay_client.create_order(total, receipt, booking_notes)


async def create_repair_payment_order(
    repair_cost: Decimal,
    receipt: str,
    booking_notes: dict | None = None,
) -> dict:
    """Create a Razorpay order for the repair cost payment.

    BR-PAY-005: repair_payment_mode = 'online' triggers this.
    BR-PAY-010: Provider receives 100% of repair cost directly.

    Returns:
        Razorpay order dict.
    """
    return razorpay_client.create_order(repair_cost, receipt, booking_notes)


# ── Webhook event handlers ───────────────────────────────────────────


async def handle_captured(payload: dict, db: AsyncSession) -> None:
    """Process payment.captured event.

    BR-BOOK-001: Booking record created only after payment.captured is received.
    Full booking creation logic is implemented in MOD-005 (Booking State Machine).
    This handler is called from the webhook router after idempotency check.

    TODO (MOD-005): Create Booking, hard-lock slot, write BookingStatusHistory,
    send notifications to customer + provider.
    """
    payment_entity = payload.get("payload", {}).get("payment", {}).get("entity", {})
    order_id = payment_entity.get("order_id")
    payment_id = payment_entity.get("id")
    amount_paise = payment_entity.get("amount", 0)

    logger.info(
        "payment.captured: payment_id=%s order_id=%s amount=%d paise",
        payment_id,
        order_id,
        amount_paise,
    )
    # Booking creation deferred to MOD-005


async def handle_failed(payload: dict, db: AsyncSession) -> None:
    """Process payment.failed event.

    BR-BOOK-001: Payment failure → no booking created, no charge retained.
    BR-BOOK-002 / AC-BOOK-002: No Booking row on failure.
    """
    payment_entity = payload.get("payload", {}).get("payment", {}).get("entity", {})
    payment_id = payment_entity.get("id")
    error_code = payment_entity.get("error_code")
    error_description = payment_entity.get("error_description")

    logger.warning(
        "payment.failed: payment_id=%s error=%s desc=%s",
        payment_id,
        error_code,
        error_description,
    )
    # No booking to create — event already logged by webhook handler


async def handle_refund(payload: dict, db: AsyncSession) -> None:
    """Process refund.processed event.

    Updates booking_fee_refunded on the associated Booking.
    Full implementation deferred to MOD-005 where Booking model
    interactions are fully wired.
    """
    refund_entity = payload.get("payload", {}).get("refund", {}).get("entity", {})
    payment_id = refund_entity.get("payment_id")
    refund_amount = refund_entity.get("amount", 0)

    logger.info(
        "refund.processed: payment_id=%s amount=%d paise",
        payment_id,
        refund_amount,
    )
    # Booking update deferred to MOD-005
