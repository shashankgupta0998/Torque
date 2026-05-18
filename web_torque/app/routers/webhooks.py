"""
Webhook router — Razorpay + Surepass callbacks.

CLAUDE.md Pattern 4:  Razorpay — HMAC verify first → idempotency check second → write third.
CLAUDE.md Pattern 13: Surepass — same HMAC + idempotency pattern.

BR-PAY-002: Verify HMAC-SHA256 BEFORE any processing.
BR-PAY-003: Check PaymentEvents.gateway_event_id before processing (ARCH-016).
BR-PAY-004: Processing error → 500 so Razorpay retries (idempotency prevents double).
AC-SEC-005: Invalid X-Razorpay-Signature → 400, no processing.
AC-SEC-006: Invalid X-Surepass-Signature → 400, no processing.
"""

from __future__ import annotations

import hashlib
import hmac as hmac_mod
from decimal import Decimal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.database import get_db
from app.core.errors import AppException
from app.integrations import razorpay_client, whatsapp
from app.repositories import payment_repo, whatsapp_repo
from app.services import (
    buddy_service,
    kyc_service,
    payment_service,
    whatsapp_service,
)

router = APIRouter(prefix="/webhooks", tags=["Webhooks"])


# ── Razorpay webhook ─────────────────────────────────────────────────


@router.post("/razorpay")
async def razorpay_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Razorpay webhook handler.

    Processing order (Pattern 4):
      1. HMAC-SHA256 signature verification (BR-PAY-002)
      2. Idempotency check via gateway_event_id (BR-PAY-003, ARCH-016)
      3. Persist PaymentEvent + dispatch to handler
      4. Commit transaction

    On processing error: exception propagates as 500 so Razorpay retries (BR-PAY-004).
    Idempotency check prevents double-processing on retry.
    """
    raw_body = await request.body()

    # ── Step 1: HMAC verification (BR-PAY-002, AC-SEC-005) ────────────
    signature = request.headers.get("X-Razorpay-Signature", "")
    if not razorpay_client.verify_webhook_signature(
        raw_body, signature, settings.RAZORPAY_WEBHOOK_SECRET
    ):
        raise AppException(400, "VALIDATION_ERROR", "Invalid webhook signature")

    payload = await request.json()
    event_type = payload.get("event", "")

    # Extract payment entity from Razorpay's nested payload structure
    payment_entity = (
        payload.get("payload", {}).get("payment", {}).get("entity", {})
    )
    gateway_event_id = payment_entity.get("id", "")

    if not gateway_event_id:
        raise AppException(400, "VALIDATION_ERROR", "Missing payment ID in payload")

    # ── Step 2: Idempotency check (BR-PAY-003, ARCH-016) ─────────────
    if await payment_repo.gateway_event_exists(db, gateway_event_id):
        return {"success": True}  # Already processed — 200 OK, no duplicate

    # ── Step 3: Persist event + dispatch ──────────────────────────────

    # Extract booking_id from Razorpay notes (set during order creation)
    notes = payment_entity.get("notes", {})
    booking_id_str = notes.get("booking_id")
    booking_id = int(booking_id_str) if booking_id_str else None

    # Amount: Razorpay sends in paise → convert to INR (ARCH-005)
    amount = Decimal(str(payment_entity.get("amount", 0))) / 100

    await payment_repo.create_payment_event(
        db,
        gateway_event_id=gateway_event_id,
        event_type=event_type,
        booking_id=booking_id,
        amount=amount,
        status="processed",
        raw_payload=payload,
    )

    # Dispatch to appropriate handler
    if event_type == "payment.captured":
        await payment_service.handle_captured(payload, db)
    elif event_type == "payment.failed":
        await payment_service.handle_failed(payload, db)
    elif event_type == "refund.processed":
        await payment_service.handle_refund(payload, db)

    # ── Step 4: Commit ────────────────────────────────────────────────
    await db.commit()

    return {"success": True}


# ── Surepass Aadhaar webhook (customer) — Pattern 13 ─────────────────


@router.post("/surepass/aadhaar")
async def surepass_aadhaar_callback(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Surepass Aadhaar callback for customer KYC.

    Pattern 13: HMAC verify → idempotency → write.
    AC-SEC-006: Reject unverified callbacks.
    BR-KYC-011: Idempotent — skip if already verified.
    BR-KYC-003: Full Aadhaar NEVER stored (masked only).
    """
    raw_body = await request.body()

    # ── HMAC verification (AC-SEC-006) ────────────────────────────────
    signature = request.headers.get("X-Surepass-Signature", "")
    expected = hmac_mod.new(
        settings.SUREPASS_WEBHOOK_SECRET.encode(),
        raw_body,
        hashlib.sha256,
    ).hexdigest()

    if not hmac_mod.compare_digest(expected, signature):
        raise AppException(400, "VALIDATION_ERROR", "Invalid webhook signature")

    payload = await request.json()
    customer_id = int(payload.get("customer_id", 0))

    if not customer_id:
        raise AppException(400, "VALIDATION_ERROR", "Missing customer_id in payload")

    aadhaar_data = payload.get("data", {})
    request_id = payload.get("request_id")

    # Process via service (handles idempotency + duplicate checks)
    await kyc_service.process_aadhaar_callback(
        customer_id=customer_id,
        aadhaar_data=aadhaar_data,
        request_id=request_id,
        db=db,
    )

    await db.commit()
    return {"success": True}


# ── Surepass Aadhaar webhook (driver) — Pattern 13 ───────────────────


@router.post("/surepass/driver-aadhaar")
async def surepass_driver_aadhaar_callback(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Surepass Aadhaar callback for driver KYC.

    Same HMAC + idempotency pattern as customer Aadhaar callback.
    Writes to driver_kyc table. Sets overall_status = 'aadhaar_verified'.
    Does NOT set overall_status = 'cleared' — requires all 3 steps (BR-DKYC-013).
    """
    raw_body = await request.body()

    # ── HMAC verification ─────────────────────────────────────────────
    signature = request.headers.get("X-Surepass-Signature", "")
    expected = hmac_mod.new(
        settings.SUREPASS_WEBHOOK_SECRET.encode(),
        raw_body,
        hashlib.sha256,
    ).hexdigest()

    if not hmac_mod.compare_digest(expected, signature):
        raise AppException(400, "VALIDATION_ERROR", "Invalid webhook signature")

    payload = await request.json()
    driver_id = int(payload.get("driver_id", 0))

    if not driver_id:
        raise AppException(400, "VALIDATION_ERROR", "Missing driver_id in payload")

    aadhaar_data = payload.get("data", {})
    request_id = payload.get("request_id")

    # Process via service
    await kyc_service.process_driver_aadhaar_callback(
        driver_id=driver_id,
        aadhaar_data=aadhaar_data,
        request_id=request_id,
        db=db,
    )

    await db.commit()
    return {"success": True}


# ── WhatsApp Cloud API webhook (MOD-027, ARCH-024) ───────────────────


@router.get("/whatsapp")
async def whatsapp_verify(request: Request) -> PlainTextResponse:
    """GET /webhooks/whatsapp — Meta's webhook verification handshake.

    Meta calls this once at subscription time with hub.mode/verify_token/
    challenge; we echo the challenge back only when the token matches.
    """
    params = request.query_params
    if (
        params.get("hub.mode") == "subscribe"
        and params.get("hub.verify_token") == settings.WHATSAPP_VERIFY_TOKEN
    ):
        return PlainTextResponse(content=params.get("hub.challenge", ""))
    raise AppException(403, "FORBIDDEN", "WhatsApp webhook verification failed")


@router.post("/whatsapp")
async def whatsapp_inbound(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """POST /webhooks/whatsapp — inbound WhatsApp messages.

    ARCH-024: the Meta X-Hub-Signature-256 HMAC is verified BEFORE any
    processing. Each inbound customer message refreshes that conversation's
    24-hour customer-service window.
    """
    raw_body = await request.body()
    signature = request.headers.get("X-Hub-Signature-256", "")
    if not whatsapp.verify_signature(
        raw_body, signature, settings.WHATSAPP_APP_SECRET
    ):
        raise AppException(400, "VALIDATION_ERROR", "Invalid webhook signature")

    payload = await request.json()
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            for message in change.get("value", {}).get("messages", []):
                wa_phone = message.get("from")
                if not wa_phone:
                    continue
                # Refresh the 24-hour window, then drive any open buddy
                # conversation free-form inside that now-open window.
                await whatsapp_service.record_inbound(db, wa_phone)
                conversation = await whatsapp_repo.get_by_wa_phone(db, wa_phone)
                if conversation is not None:
                    text = message.get("text", {}).get("body", "")
                    await buddy_service.advance(
                        db, conversation.customer_id, text
                    )

    await db.commit()
    return {"success": True}
