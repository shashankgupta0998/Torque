"""
Review repository — MOD-015, SPECS §4.12.

ARCH-004: All DB queries go through the repository layer.
BR-REV-002: Uniqueness check via get_by_booking_and_reviewee.
BR-REV-006: Spam detection via count_customer_reviews_since.
BR-REV-007: Only 'published' reviews count toward rating_score.
"""

from __future__ import annotations

from datetime import datetime
from typing import Sequence

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppException
from app.models.review import Review


# ── Single fetch ──────────────────────────────────────────────────────


async def get_by_id(db: AsyncSession, review_id: int) -> Review | None:
    """Fetch a review by ID."""
    return await db.get(Review, review_id)


async def get_or_404(db: AsyncSession, review_id: int) -> Review:
    """Fetch a review by ID or raise 404."""
    review = await db.get(Review, review_id)
    if review is None:
        raise AppException(404, "NOT_FOUND", f"Review {review_id} not found")
    return review


# ── Uniqueness check (BR-REV-002) ────────────────────────────────────


async def get_by_booking_and_reviewee(
    db: AsyncSession,
    booking_id: int,
    reviewee_type: str,
    reviewee_id: int,
) -> Review | None:
    """Check for existing review for same booking + reviewee_type + reviewee_id.

    BR-REV-002: One review per booking per reviewee — returns existing or None.
    """
    result = await db.execute(
        select(Review).where(
            and_(
                Review.booking_id == booking_id,
                Review.reviewee_type == reviewee_type,
                Review.reviewee_id == reviewee_id,
            )
        )
    )
    return result.scalar_one_or_none()


# ── Public reviews for a reviewee ─────────────────────────────────────


async def get_reviews_for_reviewee(
    db: AsyncSession,
    reviewee_type: str,
    reviewee_id: int,
    *,
    status: str = "published",
    limit: int = 20,
    offset: int = 0,
) -> Sequence[Review]:
    """Fetch published reviews for a specific reviewee (provider or driver).

    BR-REV-007: Only 'published' reviews shown publicly by default.
    """
    query = (
        select(Review)
        .where(
            and_(
                Review.reviewee_type == reviewee_type,
                Review.reviewee_id == reviewee_id,
                Review.status == status,
            )
        )
        .order_by(Review.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    result = await db.execute(query)
    return result.scalars().all()


async def count_reviews_for_reviewee(
    db: AsyncSession,
    reviewee_type: str,
    reviewee_id: int,
    *,
    status: str = "published",
) -> int:
    """Count published reviews for a reviewee."""
    result = await db.execute(
        select(func.count(Review.id)).where(
            and_(
                Review.reviewee_type == reviewee_type,
                Review.reviewee_id == reviewee_id,
                Review.status == status,
            )
        )
    )
    return result.scalar() or 0


# ── Admin reviews ─────────────────────────────────────────────────────


async def get_admin_reviews(
    db: AsyncSession,
    *,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> Sequence[Review]:
    """Fetch all reviews for admin moderation. Optionally filter by status."""
    query = select(Review)
    if status is not None:
        query = query.where(Review.status == status)
    query = query.order_by(Review.created_at.desc()).limit(limit).offset(offset)
    result = await db.execute(query)
    return result.scalars().all()


async def count_admin_reviews(
    db: AsyncSession,
    *,
    status: str | None = None,
) -> int:
    """Count all reviews for admin, optionally filtered by status."""
    query = select(func.count(Review.id))
    if status is not None:
        query = query.where(Review.status == status)
    result = await db.execute(query)
    return result.scalar() or 0


# ── Spam detection (BR-REV-006) ───────────────────────────────────────


async def count_customer_reviews_since(
    db: AsyncSession,
    customer_id: int,
    since_dt: datetime,
) -> int:
    """Count reviews submitted by a customer since a given datetime.

    BR-REV-006: > 5 reviews in 24 h → auto-flag as 'flagged'.
    """
    result = await db.execute(
        select(func.count(Review.id)).where(
            and_(
                Review.customer_id == customer_id,
                Review.created_at >= since_dt,
            )
        )
    )
    return result.scalar() or 0


# ── Create ────────────────────────────────────────────────────────────


async def create(db: AsyncSession, **kwargs) -> Review:
    """Create a new review and return it."""
    review = Review(**kwargs)
    db.add(review)
    await db.flush()
    return review


# ── Status update ─────────────────────────────────────────────────────


async def update_status(
    db: AsyncSession,
    review: Review,
    new_status: str,
) -> Review:
    """Update the status of a review (e.g. flagged, published, removed)."""
    review.status = new_status
    await db.flush()
    return review
