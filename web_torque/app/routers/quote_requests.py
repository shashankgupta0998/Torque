"""
Quote request router — MOD-012, SPECS §4.9.

8 endpoints for the custom quote request flow:
  POST   /quote-requests                    → Customer creates quote request
  GET    /quote-requests                    → List quote requests (customer/provider)
  GET    /quote-requests/{id}               → View quote request detail
  POST   /quote-requests/{id}/respond       → Provider responds with price
  POST   /quote-requests/{id}/approve       → Customer approves quote
  POST   /quote-requests/{id}/decline       → Customer declines quote
  DELETE /quote-requests/{id}               → Customer deletes quote request
  POST   /quote-requests/{id}/s3-upload-url → Customer gets S3 upload URL

Business rules: BR-CREQ-001 through BR-CREQ-007.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.errors import AppException
from app.dependencies.auth import get_current_user, require_kyc_verified, require_role
from app.models.provider import ServiceProvider
from app.models.user import User
from app.models.vehicle import Vehicle
from app.repositories import config_repo, provider_repo, quote_repo
from app.schemas.common import PaginatedResponse, PaginationMeta
from app.schemas.quote import (
    CreateQuoteRequestDTO,
    QuoteApproveResponse,
    QuoteRequestResponse,
    QuoteRespondDTO,
    S3UploadRequestDTO,
)
from app.services import payment_service

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Quote Requests"])


# ── Helpers ──────────────────────────────────────────────────────────


async def _get_provider_for_user(
    user: User, db: AsyncSession
) -> ServiceProvider:
    """Get the provider associated with a user."""
    if user.provider_id is None:
        raise AppException(403, "FORBIDDEN", "User not associated with a provider")
    provider = await provider_repo.get_by_id(db, user.provider_id)
    if provider is None:
        raise AppException(404, "NOT_FOUND", "Provider not found")
    return provider


# ── POST /quote-requests ────────────────────────────────────────────


@router.post(
    "/quote-requests",
    response_model=QuoteRequestResponse,
    status_code=201,
)
async def create_quote_request(
    body: CreateQuoteRequestDTO,
    user: User = Depends(require_kyc_verified),
    db: AsyncSession = Depends(get_db),
):
    """POST /quote-requests — customer creates a custom quote request.

    Bearer (customer, kyc=verified).
    BR-CREQ-001: One active quote request per vehicle at a time.
    BR-CREQ-002: problem_description max 1000 chars.
    BR-CREQ-003: Expires 48h after creation.
    """
    # Check feature flag
    ff_enabled = await config_repo.get_value_or_default(
        db, "ff_custom_quotes_enabled", "true"
    )
    if ff_enabled.lower() != "true":
        raise AppException(
            422, "UNPROCESSABLE", "Custom quote requests are currently disabled"
        )

    # Check pickup feature flag if delivery_mode = pickup
    if body.delivery_mode == "pickup":
        ff_pickup = await config_repo.get_value_or_default(
            db, "ff_pickup_enabled", "true"
        )
        if ff_pickup.lower() != "true":
            raise AppException(
                422, "UNPROCESSABLE", "Pickup service is currently disabled"
            )

    # Verify vehicle belongs to customer and is active
    vehicle = await db.get(Vehicle, body.vehicle_id)
    if vehicle is None or vehicle.customer_id != user.id:
        raise AppException(404, "NOT_FOUND", "Vehicle not found")
    if vehicle.status != "active":
        raise AppException(422, "UNPROCESSABLE", "Vehicle is not active")

    # Verify provider exists and is active
    provider = await provider_repo.get_by_id(db, body.provider_id)
    if provider is None or provider.status != "active":
        raise AppException(404, "NOT_FOUND", "Provider not found or inactive")

    # BR-CREQ-001: One active quote per vehicle
    if await quote_repo.has_active_for_vehicle(db, body.vehicle_id):
        raise AppException(
            409,
            "CONFLICT",
            "An active quote request already exists for this vehicle",
        )

    now = datetime.now(timezone.utc)
    quote = await quote_repo.create(
        db,
        customer_id=user.id,
        provider_id=body.provider_id,
        vehicle_id=body.vehicle_id,
        problem_description=body.problem_description,
        preferred_date=body.preferred_date,
        preferred_time=body.preferred_time,
        delivery_mode=body.delivery_mode,
        status="pending",
        expires_at=now + timedelta(hours=48),  # BR-CREQ-003
    )
    await db.commit()

    return QuoteRequestResponse.model_validate(quote)


# ── GET /quote-requests ─────────────────────────────────────────────


@router.get(
    "/quote-requests",
    response_model=PaginatedResponse,
)
async def list_quote_requests(
    status: str | None = Query(None, description="Filter by status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """GET /quote-requests — list quote requests.

    Bearer (customer / provider).
    Customers see their own quotes; provider staff see quotes for their provider.
    """
    offset = (page - 1) * page_size

    if user.role == "customer":
        total = await quote_repo.count_customer_quotes(
            db, user.id, status=status
        )
        quotes = await quote_repo.get_customer_quotes(
            db, user.id, status=status, limit=page_size, offset=offset
        )
    elif user.role in (
        "provider_operations_manager",
        "provider_owner",
        "provider_pricing_manager",
    ):
        provider = await _get_provider_for_user(user, db)
        total = await quote_repo.count_provider_quotes(
            db, provider.id, status=status
        )
        quotes = await quote_repo.get_provider_quotes(
            db, provider.id, status=status, limit=page_size, offset=offset
        )
    else:
        raise AppException(
            403, "FORBIDDEN", "Only customers or provider staff can list quotes"
        )

    total_pages = (total + page_size - 1) // page_size if total > 0 else 0

    return PaginatedResponse(
        data=[
            QuoteRequestResponse.model_validate(q).model_dump() for q in quotes
        ],
        meta=PaginationMeta(
            page=page,
            page_size=page_size,
            total=total,
            total_pages=total_pages,
        ),
    )


# ── GET /quote-requests/{id} ───────────────────────────────────────


@router.get(
    "/quote-requests/{quote_id}",
    response_model=QuoteRequestResponse,
)
async def get_quote_request(
    quote_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """GET /quote-requests/{id} — view quote request detail.

    Bearer (customer / ops_manager).
    """
    quote = await quote_repo.get_or_404(db, quote_id)

    # Verify access
    if user.role == "customer":
        if quote.customer_id != user.id:
            raise AppException(404, "NOT_FOUND", "Quote request not found")
    elif user.role in ("provider_operations_manager", "provider_owner"):
        if user.provider_id is None or quote.provider_id != user.provider_id:
            raise AppException(404, "NOT_FOUND", "Quote request not found")
    else:
        raise AppException(403, "FORBIDDEN", "Insufficient permissions")

    return QuoteRequestResponse.model_validate(quote)


# ── POST /quote-requests/{id}/respond ──────────────────────────────


@router.post(
    "/quote-requests/{quote_id}/respond",
    response_model=QuoteRequestResponse,
)
async def respond_to_quote(
    quote_id: int,
    body: QuoteRespondDTO,
    user: User = Depends(require_role("provider_operations_manager", "provider_owner")),
    db: AsyncSession = Depends(get_db),
):
    """POST /quote-requests/{id}/respond — provider responds with price.

    BR-CREQ-004: Once responded, price cannot be revised.
    BR-CREQ-007: Responding after 48h expiry → 410 GONE.
    """
    quote = await quote_repo.get_or_404(db, quote_id)

    # Verify belongs to user's provider
    if user.provider_id is None or quote.provider_id != user.provider_id:
        raise AppException(404, "NOT_FOUND", "Quote request not found")

    # BR-CREQ-007: Check if expired
    if datetime.now(timezone.utc) > quote.expires_at:
        raise AppException(410, "GONE", "Quote request has expired")

    # BR-CREQ-004: Can only respond once (status must be 'pending')
    if quote.status != "pending":
        raise AppException(
            409, "CONFLICT", "Quote request has already been responded to"
        )

    now = datetime.now(timezone.utc)
    quote.quoted_price = body.quoted_price
    quote.quoted_duration_mins = body.quoted_duration_mins
    quote.status = "quote_sent"
    quote.quote_sent_at = now
    quote.responded_at = now
    await db.flush()
    await db.commit()

    return QuoteRequestResponse.model_validate(quote)


# ── POST /quote-requests/{id}/approve ──────────────────────────────


@router.post(
    "/quote-requests/{quote_id}/approve",
    response_model=QuoteApproveResponse,
)
async def approve_quote(
    quote_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """POST /quote-requests/{id}/approve — customer approves quote.

    BR-CREQ-005: Triggers Razorpay Booking Fee order (same flow as standard).
    BR-CREQ-006: Payment failure → status stays quote_sent, customer may retry.
    """
    if user.role != "customer":
        raise AppException(403, "FORBIDDEN", "Only customers can approve quotes")

    quote = await quote_repo.get_or_404(db, quote_id)
    if quote.customer_id != user.id:
        raise AppException(404, "NOT_FOUND", "Quote request not found")

    if quote.status != "quote_sent":
        raise AppException(
            409, "CONFLICT", "Quote can only be approved when status is quote_sent"
        )

    # Check expiry
    if datetime.now(timezone.utc) > quote.expires_at:
        raise AppException(410, "GONE", "Quote request has expired")

    # Snapshot booking fee + GST and create Razorpay order
    booking_fee, gst_amount = await payment_service.snapshot_booking_fee_with_gst(db)
    total_amount = booking_fee + gst_amount

    order = await payment_service.create_booking_fee_order(
        booking_fee=booking_fee,
        gst_amount=gst_amount,
        receipt=f"quote_{quote_id}_{user.id}",
        booking_notes={
            "quote_request_id": str(quote_id),
            "customer_id": str(user.id),
            "provider_id": str(quote.provider_id),
        },
    )

    # BR-CREQ-006: Do NOT set status to 'approved' yet — that happens
    # only after payment.captured webhook confirms payment.
    # Status stays 'quote_sent' so customer can retry if payment fails.
    await db.flush()
    await db.commit()

    return QuoteApproveResponse(
        razorpay_order_id=order["id"],
        amount=total_amount,
    )


# ── POST /quote-requests/{id}/decline ──────────────────────────────


@router.post(
    "/quote-requests/{quote_id}/decline",
    response_model=QuoteRequestResponse,
)
async def decline_quote(
    quote_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """POST /quote-requests/{id}/decline — customer declines the quote."""
    if user.role != "customer":
        raise AppException(403, "FORBIDDEN", "Only customers can decline quotes")

    quote = await quote_repo.get_or_404(db, quote_id)
    if quote.customer_id != user.id:
        raise AppException(404, "NOT_FOUND", "Quote request not found")

    if quote.status != "quote_sent":
        raise AppException(
            409,
            "CONFLICT",
            "Quote can only be declined when status is quote_sent",
        )

    quote.status = "declined"
    await db.flush()
    await db.commit()

    return QuoteRequestResponse.model_validate(quote)


# ── DELETE /quote-requests/{id} ─────────────────────────────────────


@router.delete(
    "/quote-requests/{quote_id}",
)
async def delete_quote_request(
    quote_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """DELETE /quote-requests/{id} — customer deletes a quote request.

    Only deletable if status IN ('pending', 'declined', 'expired').
    """
    if user.role != "customer":
        raise AppException(403, "FORBIDDEN", "Only customers can delete quotes")

    quote = await quote_repo.get_or_404(db, quote_id)
    if quote.customer_id != user.id:
        raise AppException(404, "NOT_FOUND", "Quote request not found")

    deletable_statuses = {"pending", "declined", "expired"}
    if quote.status not in deletable_statuses:
        raise AppException(
            409,
            "CONFLICT",
            f"Cannot delete quote request in {quote.status} status",
        )

    await db.delete(quote)
    await db.commit()

    return {"success": True}


# ── POST /quote-requests/{id}/s3-upload-url ─────────────────────────


@router.post(
    "/quote-requests/{quote_id}/s3-upload-url",
)
async def get_s3_upload_url(
    quote_id: int,
    body: S3UploadRequestDTO,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """POST /quote-requests/{id}/s3-upload-url — get pre-signed S3 upload URL.

    BR-CREQ-002: Up to 5 photo attachments.
    """
    if user.role != "customer":
        raise AppException(403, "FORBIDDEN", "Only customers can upload attachments")

    quote = await quote_repo.get_or_404(db, quote_id)
    if quote.customer_id != user.id:
        raise AppException(404, "NOT_FOUND", "Quote request not found")

    if quote.status != "pending":
        raise AppException(
            409, "CONFLICT", "Attachments can only be added to pending quotes"
        )

    # BR-CREQ-002: Max 5 attachments
    current_urls = quote.attachment_urls or []
    if len(current_urls) >= 5:
        raise AppException(
            422, "UNPROCESSABLE", "Maximum of 5 attachments allowed"
        )

    # Generate S3 key and pre-signed URL
    # NOTE: S3 integration (app/integrations/s3.py) will be created in a later module.
    # For now, generate the key and return a placeholder URL structure.
    file_ext = body.filename.rsplit(".", 1)[-1] if "." in body.filename else "jpg"
    s3_key = (
        f"quote-attachments/{quote_id}/"
        f"{uuid.uuid4().hex}.{file_ext}"
    )

    # TODO (MOD-018): Replace with actual S3 pre-signed URL generation
    # presigned_url = await s3_client.generate_presigned_upload(s3_key, body.content_type)
    presigned_url = f"https://s3.amazonaws.com/torqe-uploads/{s3_key}?upload=presigned"

    # Append the s3_key to attachment_urls
    current_urls.append(s3_key)
    quote.attachment_urls = current_urls
    await db.flush()
    await db.commit()

    return {
        "presigned_url": presigned_url,
        "s3_key": s3_key,
    }
