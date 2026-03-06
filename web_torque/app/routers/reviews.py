"""
Reviews router — MOD-015, SPECS §4.12.

5 endpoints:
  POST /reviews               — customer submits review (kyc=verified)
  GET  /reviews               — public reviews for a reviewee (no auth)
  POST /reviews/{id}/report   — provider/driver reports review
  GET  /admin/reviews         — admin lists reviews for moderation
  PUT  /admin/reviews/{id}    — admin publishes or removes review

BR-REV-001: Only completed bookings.
BR-REV-002: One review per booking+reviewee (409 on duplicate).
BR-REV-005: Spam detection — review within 30 s of completed_at → auto-flag.
BR-REV-006: Review bombing — > 5 reviews in 24 h → auto-flag.
ARCH-004: All DB queries through review_repo / booking_repo.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.errors import AppException
from app.dependencies.auth import get_current_user, require_kyc_verified, require_role
from app.models.user import User
from app.repositories import booking_repo, review_repo
from app.schemas.common import PaginatedResponse, PaginationMeta
from app.schemas.review import (
    AdminReviewActionDTO,
    CreateReviewDTO,
    ReportReviewDTO,
    ReviewResponse,
)

router = APIRouter(tags=["Reviews"])


# ── POST /reviews ─────────────────────────────────────────────────────


@router.post(
    "/reviews",
    response_model=ReviewResponse,
    status_code=201,
)
async def create_review(
    body: CreateReviewDTO,
    user: User = Depends(require_kyc_verified),
    db: AsyncSession = Depends(get_db),
):
    """POST /reviews — customer submits a review.

    Bearer (customer, kyc=verified via require_kyc_verified).

    Validates:
      BR-REV-001: Booking exists, completed, owned by customer.
      BR-REV-002: No duplicate review for same booking+reviewee (409).
      BR-REV-005: Spam — review within 30 s of booking.completed_at → auto-flag.
      BR-REV-006: Review bombing — > 5 reviews in 24 h → auto-flag.
    """
    # ── BR-REV-001: Booking must exist, be completed, and belong to user ─
    booking = await booking_repo.get_by_id(db, body.booking_id)
    if booking is None:
        raise AppException(404, "NOT_FOUND", "Booking not found")
    if booking.status != "completed":
        raise AppException(
            422,
            "UNPROCESSABLE",
            "Reviews can only be submitted for completed bookings",
        )
    if booking.customer_id != user.id:
        raise AppException(403, "FORBIDDEN", "You can only review your own bookings")

    # ── BR-REV-002: No duplicate review for same booking+reviewee ────
    existing = await review_repo.get_by_booking_and_reviewee(
        db, body.booking_id, body.reviewee_type, body.reviewee_id
    )
    if existing is not None:
        raise AppException(
            409,
            "CONFLICT",
            "You have already submitted a review for this booking and reviewee",
        )

    # ── Determine initial status ─────────────────────────────────────
    status = "published"

    # BR-REV-005: Spam detection — review created within 30 s of completed_at
    now = datetime.now(timezone.utc)
    if booking.completed_at is not None:
        completed_at_utc = booking.completed_at
        # Ensure timezone-aware comparison
        if completed_at_utc.tzinfo is None:
            completed_at_utc = completed_at_utc.replace(tzinfo=timezone.utc)
        if (now - completed_at_utc).total_seconds() <= 30:
            status = "flagged"

    # BR-REV-006: Review bombing — > 5 reviews in last 24 h
    if status == "published":
        since_24h = now - timedelta(hours=24)
        recent_count = await review_repo.count_customer_reviews_since(
            db, user.id, since_24h
        )
        if recent_count > 5:
            status = "flagged"

    # ── Create the review ────────────────────────────────────────────
    review = await review_repo.create(
        db,
        booking_id=body.booking_id,
        customer_id=user.id,
        reviewee_type=body.reviewee_type,
        reviewee_id=body.reviewee_id,
        rating=body.rating,
        comment=body.comment,
        status=status,
    )
    await db.commit()

    return ReviewResponse.model_validate(review)


# ── GET /reviews ──────────────────────────────────────────────────────


@router.get(
    "/reviews",
    response_model=PaginatedResponse,
)
async def list_reviews(
    reviewee_type: str = Query(..., description="'provider' or 'driver'"),
    reviewee_id: int = Query(..., description="Provider or driver user ID"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    """GET /reviews — public reviews for a reviewee. No auth required.

    Query params: reviewee_type (required), reviewee_id (required), page, page_size.
    Returns PaginatedResponse with published reviews only.
    """
    if reviewee_type not in ("provider", "driver"):
        raise AppException(
            400,
            "VALIDATION_ERROR",
            "reviewee_type must be 'provider' or 'driver'",
        )

    offset = (page - 1) * page_size

    reviews = await review_repo.get_reviews_for_reviewee(
        db,
        reviewee_type,
        reviewee_id,
        status="published",
        limit=page_size,
        offset=offset,
    )
    total = await review_repo.count_reviews_for_reviewee(
        db,
        reviewee_type,
        reviewee_id,
        status="published",
    )
    total_pages = (total + page_size - 1) // page_size if total > 0 else 0

    return PaginatedResponse(
        data=[ReviewResponse.model_validate(r) for r in reviews],
        meta=PaginationMeta(
            page=page,
            page_size=page_size,
            total=total,
            total_pages=total_pages,
        ),
    )


# ── POST /reviews/{id}/report ────────────────────────────────────────


@router.post(
    "/reviews/{review_id}/report",
    response_model=ReviewResponse,
)
async def report_review(
    review_id: int,
    body: ReportReviewDTO,
    user: User = Depends(
        require_role(
            "provider_operations_manager",
            "provider_owner",
            "driver",
        )
    ),
    db: AsyncSession = Depends(get_db),
):
    """POST /reviews/{id}/report — provider/driver reports a review.

    Bearer (provider_operations_manager, provider_owner, or driver).
    Sets status='flagged' if currently 'published'.
    """
    review = await review_repo.get_or_404(db, review_id)

    if review.status != "published":
        raise AppException(
            409,
            "CONFLICT",
            f"Review is already in '{review.status}' status and cannot be reported",
        )

    updated = await review_repo.update_status(db, review, "flagged")
    await db.commit()

    return ReviewResponse.model_validate(updated)


# ── GET /admin/reviews ────────────────────────────────────────────────


@router.get(
    "/admin/reviews",
    response_model=PaginatedResponse,
)
async def admin_list_reviews(
    status: str | None = Query(None, description="Filter by status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    user: User = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
):
    """GET /admin/reviews — admin lists reviews for moderation.

    Bearer (admin). Optional status filter. Returns PaginatedResponse.
    """
    offset = (page - 1) * page_size

    reviews = await review_repo.get_admin_reviews(
        db,
        status=status,
        limit=page_size,
        offset=offset,
    )
    total = await review_repo.count_admin_reviews(db, status=status)
    total_pages = (total + page_size - 1) // page_size if total > 0 else 0

    return PaginatedResponse(
        data=[ReviewResponse.model_validate(r) for r in reviews],
        meta=PaginationMeta(
            page=page,
            page_size=page_size,
            total=total,
            total_pages=total_pages,
        ),
    )


# ── PUT /admin/reviews/{id} ──────────────────────────────────────────


@router.put(
    "/admin/reviews/{review_id}",
    response_model=ReviewResponse,
)
async def admin_review_action(
    review_id: int,
    body: AdminReviewActionDTO,
    user: User = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
):
    """PUT /admin/reviews/{id} — admin publishes or removes a review.

    Bearer (admin). Body: AdminReviewActionDTO with action 'publish' or 'remove'.
    BR-SEC-005: AdminLog written BEFORE action.
    Sets status to 'published' or 'removed'.
    """
    from app.models.admin import AdminLog

    review = await review_repo.get_or_404(db, review_id)

    # Map action to status
    status_map = {"publish": "published", "remove": "removed"}
    new_status = status_map[body.action]

    # BR-SEC-005: Log-before-act
    log = AdminLog(
        admin_id=user.id,
        action=f"review_{body.action}",
        entity_type="review",
        entity_id=review_id,
        note=f"Review status changed to {new_status}",
        result="pending",
    )
    db.add(log)
    await db.flush()

    try:
        updated = await review_repo.update_status(db, review, new_status)
        log.result = "success"
        await db.commit()
    except Exception:
        log.result = "failed"
        await db.commit()
        raise

    return ReviewResponse.model_validate(updated)
