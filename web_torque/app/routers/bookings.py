"""
Booking router — MOD-011, SPECS §4.8.

15 endpoints covering the full booking lifecycle:
  POST /bookings                          → Customer creates booking (kyc=verified)
  GET  /customers/me/bookings/{id}        → Customer views booking detail
  POST /bookings/{id}/cancel              → Customer/admin cancels
  POST /bookings/{id}/accept              → Ops manager accepts pending
  POST /bookings/{id}/reject              → Ops manager rejects pending
  PUT  /bookings/{id}/status              → Ops manager status update
  POST /bookings/{id}/updated-quote       → Ops manager sends updated quote
  POST /bookings/{id}/updated-quote/respond → Customer approve/reject quote
  GET  /bookings/{id}/updated-quote/active  → View active updated quote
  POST /bookings/{id}/payment             → Customer pays repair cost
  POST /bookings/{id}/mark-paid-at-garage → Ops manager marks at-garage paid
  POST /bookings/{id}/invoice             → Owner generates invoice
  POST /provider/bookings/{id}/cancellation-request → Ops manager requests cancel
  GET  /admin/bookings/{id}/cancellation-request    → Admin views cancel request
  PUT  /admin/bookings/{id}/cancellation-request    → Admin approves/rejects

Pattern 3: All state transitions via booking_state_machine.transition().
ARCH-004: All DB queries through repositories.
ARCH-014: Optimistic locking via version column.
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.database import get_db
from app.core.errors import AppException
from app.core.redis import get_redis, redis_client
from app.dependencies.auth import get_current_user, require_kyc_verified, require_role
from app.dependencies.rate_limit import rate_limit_user
from app.models.booking import Booking, CancellationRequest
from app.models.invoice import Invoice
from app.models.provider import ServiceProvider
from app.models.quote import UpdatedQuote
from app.models.service import Service
from app.models.user import User
from app.models.vehicle import Vehicle
from app.repositories import (
    booking_repo,
    config_repo,
    invoice_repo,
    provider_repo,
    updated_quote_repo,
)
from app.schemas.booking import (
    AdminCancellationActionDTO,
    BookingDetail,
    BookingSummary,
    CancelBookingDTO,
    CancellationRequestDTO,
    CancellationRequestResponse,
    CreateBookingDTO,
    CreateBookingResponse,
    InvoiceResponse,
    RejectBookingDTO,
    RepairPaymentResponse,
    UpdateBookingStatusDTO,
    UpdatedQuoteDTO,
    UpdatedQuoteRespondDTO,
    UpdatedQuoteResponse,
)
from app.services import booking_state_machine, payment_service, slot_service

logger = logging.getLogger(__name__)

IST = ZoneInfo("Asia/Kolkata")

router = APIRouter(tags=["Booking"])


# ── Helpers ──────────────────────────────────────────────────────────


def _generate_invoice_number() -> str:
    """Generate a unique invoice number for GST compliance (HDQ-016)."""
    ts = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    short_uuid = uuid.uuid4().hex[:6].upper()
    return f"INV-{ts}-{short_uuid}"


async def _verify_booking_owner(booking: Booking, user: User) -> None:
    """Verify that the booking belongs to the customer."""
    if booking.customer_id != user.id:
        raise AppException(404, "NOT_FOUND", "Booking not found")


async def _get_provider_for_ops_user(
    user: User, db: AsyncSession
) -> ServiceProvider:
    """Get provider for an ops_manager / owner user."""
    if user.provider_id is None:
        raise AppException(403, "FORBIDDEN", "User not associated with a provider")
    provider = await provider_repo.get_by_id(db, user.provider_id)
    if provider is None:
        raise AppException(404, "NOT_FOUND", "Provider not found")
    return provider


async def _verify_booking_provider(
    booking: Booking, user: User, db: AsyncSession
) -> None:
    """Verify the booking belongs to the user's provider."""
    if user.provider_id is None or booking.provider_id != user.provider_id:
        raise AppException(404, "NOT_FOUND", "Booking not found")


# ── POST /bookings ──────────────────────────────────────────────────


@router.post(
    "/bookings",
    response_model=CreateBookingResponse,
    status_code=200,
    dependencies=[Depends(rate_limit_user("bookings_create", 10, 60))],
)
async def create_booking(
    body: CreateBookingDTO,
    user: User = Depends(require_kyc_verified),
    db: AsyncSession = Depends(get_db),
):
    """POST /bookings — initiate a booking (creates Razorpay order).

    Bearer (customer, kyc=verified). Rate limited: 10/user/min (§6.13).

    BR-BOOK-001: Booking record created only after payment.captured webhook.
    BR-BOOK-002: Minimum advance 2 hours from now IST, rounded to full hour.
    BR-BOOK-003: Slot soft-lock (Redis, TTL 300s).
    BR-BOOK-004: Slot hard-lock (PG advisory lock).
    BR-BOOK-008: repair_cost = service.price.
    BR-BOOK-009: booking_fee snapshotted from PlatformConfig.
    BR-GST-003: booking_fee_gst_amount snapshotted at creation.
    """
    r = redis_client

    # ── Validate delivery_mode pickup requirements ─────────────────
    if body.delivery_mode == "pickup":
        # Check feature flag
        ff_pickup = await config_repo.get_value_or_default(
            db, "ff_pickup_enabled", "true"
        )
        if ff_pickup.lower() != "true":
            raise AppException(
                422, "UNPROCESSABLE", "Pickup service is currently disabled"
            )
        if not body.pickup_address:
            raise AppException(
                400, "VALIDATION_ERROR", "pickup_address is required for pickup mode"
            )
        if not body.pickup_time:
            raise AppException(
                400, "VALIDATION_ERROR", "pickup_time is required for pickup mode"
            )

    # ── Check online payment feature flag ──────────────────────────
    if body.repair_payment_mode == "online":
        ff_online = await config_repo.get_value_or_default(
            db, "ff_online_payment_enabled", "true"
        )
        if ff_online.lower() != "true":
            raise AppException(
                422, "UNPROCESSABLE", "Online payment is currently disabled"
            )

    # ── Validate scheduled_at (BR-BOOK-002) ────────────────────────
    slot_service.validate_scheduled_at(body.scheduled_at)

    # ── Verify provider is active ──────────────────────────────────
    provider = await provider_repo.get_by_id(db, body.provider_id)
    if provider is None or provider.status != "active":
        raise AppException(404, "NOT_FOUND", "Provider not found or inactive")
    if provider.invoice_status == "suspended":
        raise AppException(
            422, "UNPROCESSABLE", "Provider is currently suspended"
        )

    # ── Verify service belongs to provider and is active ───────────
    service = await db.get(Service, body.service_id)
    if service is None or service.provider_id != body.provider_id:
        raise AppException(404, "NOT_FOUND", "Service not found for this provider")
    if service.status != "active":
        raise AppException(
            422, "UNPROCESSABLE", "Service is not currently available"
        )

    # ── Verify vehicle belongs to customer and is active ───────────
    vehicle = await db.get(Vehicle, body.vehicle_id)
    if vehicle is None or vehicle.customer_id != user.id:
        raise AppException(404, "NOT_FOUND", "Vehicle not found")
    if vehicle.status != "active":
        raise AppException(422, "UNPROCESSABLE", "Vehicle is not active")

    # ── Idempotency check — return existing order if duplicate ─────
    existing_draft = await r.get(f"booking_draft:{body.idempotency_key}")
    if existing_draft:
        draft_data = json.loads(existing_draft)
        return CreateBookingResponse(
            razorpay_order_id=draft_data["razorpay_order_id"],
            booking_draft_id=body.idempotency_key,
            amount=Decimal(draft_data["amount"]),
            currency="INR",
        )

    # Also check if a booking with this key already exists in DB
    existing_booking = await booking_repo.get_by_idempotency_key(
        db, body.idempotency_key
    )
    if existing_booking is not None:
        raise AppException(
            409, "CONFLICT", "Booking already exists for this idempotency key"
        )

    # ── Snapshot booking fee + GST (BR-BOOK-009, BR-GST-003) ───────
    booking_fee, gst_amount = await payment_service.snapshot_booking_fee_with_gst(db)

    # ── repair_cost = service.price (BR-BOOK-008) ──────────────────
    repair_cost = service.price

    # ── Slot availability check ────────────────────────────────────
    scheduled_ist = body.scheduled_at.astimezone(IST)
    date_str = scheduled_ist.strftime("%Y-%m-%d")
    hour = scheduled_ist.hour

    # ── Acquire soft lock (BR-BOOK-003) ────────────────────────────
    await slot_service.acquire_soft_lock(body.provider_id, date_str, hour, r)

    # ── Acquire hard lock (BR-BOOK-004) ────────────────────────────
    await slot_service.acquire_hard_lock(body.provider_id, body.scheduled_at, db)

    # ── Create Razorpay order for booking fee ──────────────────────
    total_amount = booking_fee + gst_amount
    order = await payment_service.create_booking_fee_order(
        booking_fee=booking_fee,
        gst_amount=gst_amount,
        receipt=body.idempotency_key,
        booking_notes={
            "customer_id": str(user.id),
            "provider_id": str(body.provider_id),
            "service_id": str(body.service_id),
        },
    )

    # ── Store draft in Redis (booking created after payment.captured) ─
    draft = {
        "customer_id": user.id,
        "provider_id": body.provider_id,
        "service_id": body.service_id,
        "vehicle_id": body.vehicle_id,
        "scheduled_at": body.scheduled_at.isoformat(),
        "delivery_mode": body.delivery_mode,
        "pickup_address": body.pickup_address,
        "pickup_time": body.pickup_time.isoformat() if body.pickup_time else None,
        "repair_payment_mode": body.repair_payment_mode,
        "booking_fee": str(booking_fee),
        "booking_fee_gst_amount": str(gst_amount),
        "repair_cost": str(repair_cost),
        "razorpay_order_id": order["id"],
        "amount": str(total_amount),
        "booking_type": "standard",
    }
    await r.setex(
        f"booking_draft:{body.idempotency_key}",
        600,  # TTL 10 min
        json.dumps(draft),
    )

    return CreateBookingResponse(
        razorpay_order_id=order["id"],
        booking_draft_id=body.idempotency_key,
        amount=total_amount,
        currency="INR",
    )


# ── GET /customers/me/bookings/{id} ────────────────────────────────


@router.get(
    "/customers/me/bookings/{booking_id}",
    response_model=BookingDetail,
)
async def get_customer_booking(
    booking_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """GET /customers/me/bookings/{id} — customer views booking detail.

    Bearer (customer).
    """
    if user.role != "customer":
        raise AppException(403, "FORBIDDEN", "Only customers can access this endpoint")

    booking = await booking_repo.get_or_404(db, booking_id)
    await _verify_booking_owner(booking, user)

    return BookingDetail.model_validate(booking)


# ── POST /bookings/{id}/cancel ──────────────────────────────────────


@router.post(
    "/bookings/{booking_id}/cancel",
    response_model=BookingSummary,
)
async def cancel_booking(
    booking_id: int,
    body: CancelBookingDTO,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """POST /bookings/{id}/cancel — customer or admin cancels a booking.

    BR-CANCEL-001: > 2h before → full refund.
    BR-CANCEL-002: ≤ 2h before → forfeited.
    BR-CANCEL-007: Cannot cancel in_progress, awaiting_approval, ready, completed.
    BR-CANCEL-009: Admin override → always full refund, note mandatory.
    """
    booking = await booking_repo.get_or_404(db, booking_id)

    if user.role == "admin":
        # Admin override — note mandatory (handled by state machine)
        if not body.reason:
            raise AppException(
                400,
                "VALIDATION_ERROR",
                "Admin override cancellation requires a reason",
            )
        updated = await booking_state_machine.transition(
            booking, "cancelled", "admin", user.id, db, note=body.reason
        )
        # BR-CANCEL-009: Admin always gets full refund
        updated.booking_fee_refunded = True
        await db.flush()

        # BR-CANCEL-008: Dispatch async refund via Celery
        from app.jobs.payment_jobs import refund_booking_fee

        refund_booking_fee.delay(booking_id)

    elif user.role == "customer":
        await _verify_booking_owner(booking, user)

        # BR-CANCEL-007: Cannot cancel certain statuses
        non_cancellable = {"in_progress", "awaiting_approval", "ready", "completed"}
        if booking.status in non_cancellable:
            raise AppException(
                409,
                "CANCELLATION_NOT_ALLOWED",
                f"Cannot cancel booking in {booking.status} status",
            )

        updated = await booking_state_machine.transition(
            booking, "cancelled", "customer", user.id, db, note=body.reason
        )

        # BR-CANCEL-001/002: Refund based on 2-hour threshold
        now_ist = datetime.now(IST)
        scheduled_ist = booking.scheduled_at.astimezone(IST)
        if (scheduled_ist - now_ist).total_seconds() > 7200:  # > 2 hours
            updated.booking_fee_refunded = True
            # BR-CANCEL-008: Dispatch async refund via Celery
            from app.jobs.payment_jobs import refund_booking_fee

            refund_booking_fee.delay(booking_id)
        # else: ≤ 2 hours, booking fee forfeited (BR-CANCEL-002)
        await db.flush()
    else:
        raise AppException(403, "FORBIDDEN", "Only customers or admins can cancel")

    updated.cancellation_reason = body.reason
    await db.commit()
    return BookingSummary.model_validate(updated)


# ── POST /bookings/{id}/accept ──────────────────────────────────────


@router.post(
    "/bookings/{booking_id}/accept",
    response_model=BookingSummary,
)
async def accept_booking(
    booking_id: int,
    user: User = Depends(require_role("provider_operations_manager", "provider_owner")),
    db: AsyncSession = Depends(get_db),
):
    """POST /bookings/{id}/accept — ops_manager accepts pending booking.

    pending → confirmed (§5.1).
    """
    booking = await booking_repo.get_or_404(db, booking_id)
    await _verify_booking_provider(booking, user, db)

    updated = await booking_state_machine.transition(
        booking, "confirmed", user.role, user.id, db
    )
    await db.commit()
    return BookingSummary.model_validate(updated)


# ── POST /bookings/{id}/reject ──────────────────────────────────────


@router.post(
    "/bookings/{booking_id}/reject",
    response_model=BookingSummary,
)
async def reject_booking(
    booking_id: int,
    body: RejectBookingDTO,
    user: User = Depends(require_role("provider_operations_manager", "provider_owner")),
    db: AsyncSession = Depends(get_db),
):
    """POST /bookings/{id}/reject — ops_manager rejects pending booking.

    pending → cancelled. BR-CANCEL-004: full Booking Fee refund.
    """
    booking = await booking_repo.get_or_404(db, booking_id)
    await _verify_booking_provider(booking, user, db)

    updated = await booking_state_machine.transition(
        booking, "cancelled", user.role, user.id, db, note=body.reason
    )
    # BR-CANCEL-004: Provider rejects → full refund
    updated.booking_fee_refunded = True
    updated.cancellation_reason = body.reason
    await db.flush()

    # BR-CANCEL-008: Dispatch async refund via Celery
    from app.jobs.payment_jobs import refund_booking_fee

    refund_booking_fee.delay(booking_id)

    await db.commit()
    return BookingSummary.model_validate(updated)


# ── PUT /bookings/{id}/status ───────────────────────────────────────


@router.put(
    "/bookings/{booking_id}/status",
    response_model=BookingSummary,
)
async def update_booking_status(
    booking_id: int,
    body: UpdateBookingStatusDTO,
    user: User = Depends(require_role("provider_operations_manager", "provider_owner")),
    db: AsyncSession = Depends(get_db),
):
    """PUT /bookings/{id}/status — ops_manager general status update.

    BR-BOOK-010: Cannot change while awaiting_approval (handled by state machine).
    BR-PAY-006: in_progress → ready triggers invoice generation.
    """
    booking = await booking_repo.get_or_404(db, booking_id)
    await _verify_booking_provider(booking, user, db)

    updated = await booking_state_machine.transition(
        booking, body.status, user.role, user.id, db
    )

    # BR-PAY-006: Generate invoice when transitioning to 'ready'
    if body.status == "ready":
        existing_invoice = await invoice_repo.get_by_booking_id(db, booking_id)
        if existing_invoice is None:
            await invoice_repo.create(
                db,
                booking_id=booking_id,
                invoice_number=_generate_invoice_number(),
                repair_cost=booking.repair_cost,
                booking_fee=booking.booking_fee,
                booking_fee_gst_amount=booking.booking_fee_gst_amount,
                total_amount=(
                    booking.repair_cost
                    + booking.booking_fee
                    + booking.booking_fee_gst_amount
                ),
                payment_mode=booking.repair_payment_mode,
            )

    await db.commit()
    return BookingSummary.model_validate(updated)


# ── POST /bookings/{id}/updated-quote ───────────────────────────────


@router.post(
    "/bookings/{booking_id}/updated-quote",
    response_model=UpdatedQuoteResponse,
    status_code=201,
)
async def create_updated_quote(
    booking_id: int,
    body: UpdatedQuoteDTO,
    user: User = Depends(require_role("provider_operations_manager", "provider_owner")),
    db: AsyncSession = Depends(get_db),
):
    """POST /bookings/{id}/updated-quote — ops_manager sends mid-repair quote.

    BR-UPDQ-001: Only while booking.status = in_progress.
    BR-UPDQ-002: Only one pending per booking → 409 if exists.
    BR-UPDQ-003: expires_at = now + 24h.
    """
    # Check feature flag
    ff_updated = await config_repo.get_value_or_default(
        db, "ff_updated_quotes_enabled", "true"
    )
    if ff_updated.lower() != "true":
        raise AppException(
            422, "UNPROCESSABLE", "Updated quotes are currently disabled"
        )

    booking = await booking_repo.get_or_404(db, booking_id)
    await _verify_booking_provider(booking, user, db)

    # BR-UPDQ-001: Only in_progress
    if booking.status != "in_progress":
        raise AppException(
            409,
            "CONFLICT",
            "Updated quotes can only be sent while booking is in progress",
        )

    # BR-UPDQ-002: Only one pending per booking
    existing = await updated_quote_repo.get_pending_by_booking_id(db, booking_id)
    if existing is not None:
        raise AppException(
            409,
            "AWAITING_APPROVAL_LOCK",
            "An updated quote is already pending for this booking",
        )

    now = datetime.now(timezone.utc)
    quote = await updated_quote_repo.create(
        db,
        booking_id=booking_id,
        provider_id=booking.provider_id,
        issue_description=body.issue_description,
        extra_cost=body.extra_cost,
        status="pending",
        sent_at=now,
        expires_at=now + timedelta(hours=24),
    )

    # Transition booking to awaiting_approval
    await booking_state_machine.transition(
        booking, "awaiting_approval", user.role, user.id, db
    )
    await db.commit()

    return UpdatedQuoteResponse.model_validate(quote)


# ── POST /bookings/{id}/updated-quote/respond ──────────────────────


@router.post(
    "/bookings/{booking_id}/updated-quote/respond",
    response_model=BookingSummary,
)
async def respond_updated_quote(
    booking_id: int,
    body: UpdatedQuoteRespondDTO,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """POST /bookings/{id}/updated-quote/respond — customer approve/reject.

    BR-UPDQ-004: approve → repair_cost += extra_cost, booking → in_progress.
    BR-UPDQ-005: reject → in_progress, note to invoice.
    """
    if user.role != "customer":
        raise AppException(403, "FORBIDDEN", "Only customers can respond to quotes")

    booking = await booking_repo.get_or_404(db, booking_id)
    await _verify_booking_owner(booking, user)

    if booking.status != "awaiting_approval":
        raise AppException(
            409, "CONFLICT", "No pending updated quote to respond to"
        )

    # Find the pending quote
    quote = await updated_quote_repo.get_pending_by_booking_id(db, booking_id)
    if quote is None:
        raise AppException(409, "CONFLICT", "No pending updated quote found")

    # Check expiry
    if datetime.now(timezone.utc) > quote.expires_at:
        raise AppException(410, "GONE", "Updated quote has expired")

    now = datetime.now(timezone.utc)

    if body.action == "approve":
        # BR-UPDQ-004: approve — atomic repair_cost update
        quote.status = "approved"
        quote.responded_at = now
        booking.repair_cost = booking.repair_cost + quote.extra_cost
        await db.flush()
    else:
        # BR-UPDQ-005: reject — note for invoice
        quote.status = "rejected"
        quote.responded_at = now
        await db.flush()

    # Transition back to in_progress
    updated = await booking_state_machine.transition(
        booking, "in_progress", "customer", user.id, db
    )
    await db.commit()
    return BookingSummary.model_validate(updated)


# ── GET /bookings/{id}/updated-quote/active ────────────────────────


@router.get(
    "/bookings/{booking_id}/updated-quote/active",
    response_model=UpdatedQuoteResponse,
)
async def get_active_updated_quote(
    booking_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """GET /bookings/{id}/updated-quote/active — view active updated quote.

    Bearer (customer / ops_manager).
    """
    booking = await booking_repo.get_or_404(db, booking_id)

    # Verify access — customer or provider staff
    if user.role == "customer":
        await _verify_booking_owner(booking, user)
    elif user.role in ("provider_operations_manager", "provider_owner"):
        await _verify_booking_provider(booking, user, db)
    else:
        raise AppException(403, "FORBIDDEN", "Insufficient permissions")

    quote = await updated_quote_repo.get_pending_by_booking_id(db, booking_id)
    if quote is None:
        raise AppException(404, "NOT_FOUND", "No active updated quote")

    return UpdatedQuoteResponse.model_validate(quote)


# ── POST /bookings/{id}/payment ─────────────────────────────────────


@router.post(
    "/bookings/{booking_id}/payment",
    response_model=RepairPaymentResponse,
)
async def create_repair_payment(
    booking_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """POST /bookings/{id}/payment — customer pays repair cost online.

    BR-PAY-005: repair_payment_mode = 'online' triggers Razorpay order.
    Only available when booking.status = 'ready'.
    """
    if user.role != "customer":
        raise AppException(403, "FORBIDDEN", "Only customers can make payments")

    booking = await booking_repo.get_or_404(db, booking_id)
    await _verify_booking_owner(booking, user)

    if booking.status != "ready":
        raise AppException(
            409, "CONFLICT", "Payment only available when booking is ready"
        )
    if booking.repair_payment_mode != "online":
        raise AppException(
            422, "UNPROCESSABLE", "This booking uses at-garage payment mode"
        )
    if booking.repair_payment_status == "paid":
        raise AppException(409, "CONFLICT", "Repair cost already paid")

    order = await payment_service.create_repair_payment_order(
        repair_cost=booking.repair_cost,
        receipt=f"repair_{booking.idempotency_key}",
        booking_notes={"booking_id": str(booking_id)},
    )

    booking.repair_cost_razorpay_order_id = order["id"]
    await db.flush()
    await db.commit()

    return RepairPaymentResponse(
        razorpay_order_id=order["id"],
        amount=booking.repair_cost,
    )


# ── POST /bookings/{id}/mark-paid-at-garage ─────────────────────────


@router.post(
    "/bookings/{booking_id}/mark-paid-at-garage",
    response_model=BookingSummary,
)
async def mark_paid_at_garage(
    booking_id: int,
    user: User = Depends(require_role("provider_operations_manager", "provider_owner")),
    db: AsyncSession = Depends(get_db),
):
    """POST /bookings/{id}/mark-paid-at-garage — atomically mark paid + complete.

    §4.8: repair_payment_mode = at_garage → ready → completed atomically.
    Sets repair_payment_status = 'paid' and transitions to completed.
    """
    booking = await booking_repo.get_or_404(db, booking_id)
    await _verify_booking_provider(booking, user, db)

    if booking.status != "ready":
        raise AppException(
            409, "CONFLICT", "Booking must be in ready status"
        )
    if booking.repair_payment_mode != "at_garage":
        raise AppException(
            422,
            "UNPROCESSABLE",
            "This booking does not use at-garage payment mode",
        )

    # Atomically: set paid + transition to completed
    booking.repair_payment_status = "paid"
    await db.flush()

    updated = await booking_state_machine.transition(
        booking, "completed", user.role, user.id, db
    )
    await db.commit()
    return BookingSummary.model_validate(updated)


# ── POST /bookings/{id}/invoice ─────────────────────────────────────


@router.post(
    "/bookings/{booking_id}/invoice",
    response_model=InvoiceResponse,
    status_code=201,
)
async def generate_invoice(
    booking_id: int,
    user: User = Depends(require_role("provider_owner")),
    db: AsyncSession = Depends(get_db),
):
    """POST /bookings/{id}/invoice — owner generates per-booking invoice.

    BR-PAY-006: Invoice generated when booking transitions to ready.
    This endpoint also allows manual generation by the owner.
    """
    booking = await booking_repo.get_or_404(db, booking_id)
    await _verify_booking_provider(booking, user, db)

    # Check if invoice already exists
    existing = await invoice_repo.get_by_booking_id(db, booking_id)
    if existing is not None:
        return InvoiceResponse.model_validate(existing)

    if booking.status not in ("ready", "completed"):
        raise AppException(
            422,
            "UNPROCESSABLE",
            "Invoice can only be generated for ready or completed bookings",
        )

    invoice = await invoice_repo.create(
        db,
        booking_id=booking_id,
        invoice_number=_generate_invoice_number(),
        repair_cost=booking.repair_cost,
        booking_fee=booking.booking_fee,
        booking_fee_gst_amount=booking.booking_fee_gst_amount,
        total_amount=(
            booking.repair_cost
            + booking.booking_fee
            + booking.booking_fee_gst_amount
        ),
        payment_mode=booking.repair_payment_mode,
    )
    await db.commit()

    return InvoiceResponse.model_validate(invoice)


# ── POST /provider/bookings/{id}/cancellation-request ───────────────


@router.post(
    "/provider/bookings/{booking_id}/cancellation-request",
    response_model=CancellationRequestResponse,
    status_code=201,
)
async def create_cancellation_request(
    booking_id: int,
    body: CancellationRequestDTO,
    user: User = Depends(require_role("provider_operations_manager", "provider_owner")),
    db: AsyncSession = Depends(get_db),
):
    """POST /provider/bookings/{id}/cancellation-request — request cancellation.

    BR-BOOK-005: Post-confirmation cancellation requires CancellationRequest + admin approval.
    Booking stays confirmed throughout. No status change.
    """
    booking = await booking_repo.get_or_404(db, booking_id)
    await _verify_booking_provider(booking, user, db)

    if booking.status != "confirmed":
        raise AppException(
            409,
            "CONFLICT",
            "Cancellation request can only be submitted for confirmed bookings",
        )

    # Check if one already exists
    existing = await booking_repo.get_cancellation_request(db, booking_id)
    if existing is not None:
        raise AppException(
            409, "CONFLICT", "A cancellation request already exists for this booking"
        )

    cr = await booking_repo.create_cancellation_request(
        db,
        booking_id=booking_id,
        provider_id=booking.provider_id,
        reason=body.reason,
    )
    await db.commit()
    return CancellationRequestResponse.model_validate(cr)


# ── GET /admin/bookings/{id}/cancellation-request ──────────────────


@router.get(
    "/admin/bookings/{booking_id}/cancellation-request",
    response_model=CancellationRequestResponse,
)
async def admin_get_cancellation_request(
    booking_id: int,
    user: User = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
):
    """GET /admin/bookings/{id}/cancellation-request — admin views request."""
    cr = await booking_repo.get_cancellation_request(db, booking_id)
    if cr is None:
        raise AppException(
            404, "NOT_FOUND", "No cancellation request found for this booking"
        )
    return CancellationRequestResponse.model_validate(cr)


# ── PUT /admin/bookings/{id}/cancellation-request ──────────────────


@router.put(
    "/admin/bookings/{booking_id}/cancellation-request",
    response_model=CancellationRequestResponse,
)
async def admin_act_cancellation_request(
    booking_id: int,
    body: AdminCancellationActionDTO,
    user: User = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
):
    """PUT /admin/bookings/{id}/cancellation-request — admin approves/rejects.

    Approve: cancel booking, full refund, strike logged (BR-BOOK-006).
    Reject: CancellationRequest rejected, booking continues.
    BR-SEC-005: AdminLog written (log-before-act).
    """
    cr = await booking_repo.get_cancellation_request(db, booking_id)
    if cr is None:
        raise AppException(
            404, "NOT_FOUND", "No cancellation request found for this booking"
        )
    if cr.status != "pending":
        raise AppException(
            409, "CONFLICT", f"Cancellation request already {cr.status}"
        )

    # BR-SEC-005: Log admin action before executing
    from app.models.admin import AdminLog

    log = AdminLog(
        admin_id=user.id,
        action=f"cancellation_request_{body.action}",
        entity_type="cancellation_request",
        entity_id=cr.id,
        note=body.note,
        result="pending",
    )
    db.add(log)
    await db.flush()

    now = datetime.now(timezone.utc)

    try:
        if body.action == "approve":
            cr.status = "approved"
            cr.admin_note = body.note
            cr.reviewed_by = user.id
            cr.reviewed_at = now
            await db.flush()

            # Cancel the booking — full refund (BR-CANCEL-006)
            booking = await booking_repo.get_or_404(db, booking_id)
            await booking_state_machine.transition(
                booking,
                "cancelled",
                "admin",
                user.id,
                db,
                note=f"Provider cancellation approved: {body.note}",
            )
            booking.booking_fee_refunded = True
            await db.flush()

            # BR-CANCEL-008: Dispatch async refund via Celery
            from app.jobs.payment_jobs import refund_booking_fee

            refund_booking_fee.delay(booking_id)

            # BR-BOOK-006: Strike counted (handled by nightly Celery job)
            log.result = "success"

        else:  # reject
            cr.status = "rejected"
            cr.admin_note = body.note
            cr.reviewed_by = user.id
            cr.reviewed_at = now
            log.result = "success"

    except Exception:
        log.result = "failed"
        await db.commit()
        raise

    await db.commit()
    return CancellationRequestResponse.model_validate(cr)
