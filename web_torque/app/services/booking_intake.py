"""Booking intake — validates a booking request and creates the Razorpay
order + Redis draft. Extracted from the create_booking handler (audit #1).

The Booking row itself is created later by the payment.captured webhook.
"""
from __future__ import annotations

import json
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppException
from app.models.service import Service
from app.models.user import User
from app.models.vehicle import Vehicle
from app.repositories import booking_repo, config_repo, provider_repo
from app.schemas.booking import CreateBookingDTO, CreateBookingResponse
from app.services import payment_service, slot_service

IST = ZoneInfo("Asia/Kolkata")


async def create_booking_draft(
    dto: CreateBookingDTO,
    user: User,
    db: AsyncSession,
    redis,
) -> CreateBookingResponse:
    """Validate a booking request, create the Razorpay order, store the Redis draft.

    Behaviour is identical to the original create_booking handler body.
    """
    r = redis

    # ── Validate delivery_mode pickup requirements ─────────────────
    if dto.delivery_mode == "pickup":
        # Check feature flag
        ff_pickup = await config_repo.get_value_or_default(
            db, "ff_pickup_enabled", "true"
        )
        if ff_pickup.lower() != "true":
            raise AppException(
                422, "UNPROCESSABLE", "Pickup service is currently disabled"
            )
        if not dto.pickup_address:
            raise AppException(
                400, "VALIDATION_ERROR", "pickup_address is required for pickup mode"
            )
        if not dto.pickup_time:
            raise AppException(
                400, "VALIDATION_ERROR", "pickup_time is required for pickup mode"
            )

    # ── Check online payment feature flag ──────────────────────────
    if dto.repair_payment_mode == "online":
        ff_online = await config_repo.get_value_or_default(
            db, "ff_online_payment_enabled", "true"
        )
        if ff_online.lower() != "true":
            raise AppException(
                422, "UNPROCESSABLE", "Online payment is currently disabled"
            )

    # ── Validate scheduled_at (BR-BOOK-002) ────────────────────────
    slot_service.validate_scheduled_at(dto.scheduled_at)

    # ── Verify provider is active ──────────────────────────────────
    provider = await provider_repo.get_by_id(db, dto.provider_id)
    if provider is None or provider.status != "active":
        raise AppException(404, "NOT_FOUND", "Provider not found or inactive")
    if provider.invoice_status == "suspended":
        raise AppException(
            422, "UNPROCESSABLE", "Provider is currently suspended"
        )

    # ── Verify service belongs to provider and is active ───────────
    service = await db.get(Service, dto.service_id)
    if service is None or service.provider_id != dto.provider_id:
        raise AppException(404, "NOT_FOUND", "Service not found for this provider")
    if service.status != "active":
        raise AppException(
            422, "UNPROCESSABLE", "Service is not currently available"
        )

    # ── Verify vehicle belongs to customer and is active ───────────
    vehicle = await db.get(Vehicle, dto.vehicle_id)
    if vehicle is None or vehicle.customer_id != user.id:
        raise AppException(404, "NOT_FOUND", "Vehicle not found")
    if vehicle.status != "active":
        raise AppException(422, "UNPROCESSABLE", "Vehicle is not active")

    # ── Idempotency check — return existing order if duplicate ─────
    existing_draft = await r.get(f"booking_draft:{dto.idempotency_key}")
    if existing_draft:
        draft_data = json.loads(existing_draft)
        return CreateBookingResponse(
            razorpay_order_id=draft_data["razorpay_order_id"],
            booking_draft_id=dto.idempotency_key,
            amount=Decimal(draft_data["amount"]),
            currency="INR",
        )

    # Also check if a booking with this key already exists in DB
    existing_booking = await booking_repo.get_by_idempotency_key(
        db, dto.idempotency_key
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
    scheduled_ist = dto.scheduled_at.astimezone(IST)
    date_str = scheduled_ist.strftime("%Y-%m-%d")
    hour = scheduled_ist.hour

    # ── Acquire soft lock (BR-BOOK-003) ────────────────────────────
    await slot_service.acquire_soft_lock(dto.provider_id, date_str, hour, r)

    # ── Acquire hard lock (BR-BOOK-004) ────────────────────────────
    await slot_service.acquire_hard_lock(dto.provider_id, dto.scheduled_at, db)

    # ── Create Razorpay order for booking fee ──────────────────────
    total_amount = booking_fee + gst_amount
    order = await payment_service.create_booking_fee_order(
        booking_fee=booking_fee,
        gst_amount=gst_amount,
        receipt=dto.idempotency_key,
        booking_notes={
            "customer_id": str(user.id),
            "provider_id": str(dto.provider_id),
            "service_id": str(dto.service_id),
        },
    )

    # ── Store draft in Redis (booking created after payment.captured) ─
    draft = {
        "customer_id": user.id,
        "provider_id": dto.provider_id,
        "service_id": dto.service_id,
        "vehicle_id": dto.vehicle_id,
        "scheduled_at": dto.scheduled_at.isoformat(),
        "delivery_mode": dto.delivery_mode,
        "pickup_address": dto.pickup_address,
        "pickup_time": dto.pickup_time.isoformat() if dto.pickup_time else None,
        "repair_payment_mode": dto.repair_payment_mode,
        "booking_fee": str(booking_fee),
        "booking_fee_gst_amount": str(gst_amount),
        "repair_cost": str(repair_cost),
        "razorpay_order_id": order["id"],
        "amount": str(total_amount),
        "booking_type": "standard",
    }
    await r.setex(
        f"booking_draft:{dto.idempotency_key}",
        600,  # TTL 10 min
        json.dumps(draft),
    )

    return CreateBookingResponse(
        razorpay_order_id=order["id"],
        booking_draft_id=dto.idempotency_key,
        amount=total_amount,
        currency="INR",
    )
