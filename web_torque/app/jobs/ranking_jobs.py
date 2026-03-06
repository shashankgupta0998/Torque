"""
Provider ranking background jobs — Celery tasks (MOD-018).

- recalculate_ranking_scores:  Nightly recalculation of base ranking for all active providers (BR-RANK-001)
- reset_cancellation_strikes:  Monthly reset of provider cancellation strike counts

ARCH-015: All Celery tasks must be fully idempotent.
"""

from __future__ import annotations

import logging
from datetime import date

from app.jobs.celery_app import celery_app

logger = logging.getLogger(__name__)


# ── Sync DB session for Celery tasks ──────────────────────────────────


def _get_sync_db():
    """Create a synchronous DB session for Celery tasks.

    Uses a sync engine derived from the async DATABASE_URL.
    """
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from app.config import settings

    sync_url = settings.DATABASE_URL.replace("+asyncpg", "")
    engine = create_engine(sync_url, pool_size=5, max_overflow=2)
    return Session(engine)


# ── recalculate_ranking_scores (BR-RANK-001) ─────────────────────────


@celery_app.task(
    bind=True,
    name="app.jobs.ranking_jobs.recalculate_ranking_scores",
)
def recalculate_ranking_scores(self) -> None:
    """Recalculate base ranking for all active providers.

    BR-RANK-001: Runs at 21:30 UTC daily (= 03:00 IST).
    For each active provider:
      - Get avg rating and review count from published reviews
      - Get platform average rating
      - Compute Bayesian rating
      - Compute acceptance rate: confirmed / (confirmed + cancelled by provider)
      - Compute volume: provider bookings / max provider bookings (normalised)
      - Compute profile completeness
      - Compute base score (60% portion stored on provider)
      - Update provider.ranking_score

    ARCH-015: Idempotent — recalculation always produces the same result
              for the same input data.
    """
    from sqlalchemy import func, select

    from app.models.admin import PlatformConfig
    from app.models.booking import Booking
    from app.models.provider import ServiceProvider
    from app.models.review import Review
    from app.models.service import Service
    from app.services.ranking_service import (
        bayesian_rating,
        compute_base_ranking_score,
        compute_profile_completeness,
    )

    logger.info("recalculate_ranking_scores: starting")

    db = _get_sync_db()
    try:
        # Read bayesian_min_reviews from PlatformConfig (ARCH-009)
        min_reviews_config = db.execute(
            select(PlatformConfig).where(
                PlatformConfig.key == "bayesian_min_reviews"
            )
        ).scalar_one_or_none()
        min_reviews = int(min_reviews_config.value) if min_reviews_config else 10

        # Get all active providers
        providers = (
            db.execute(
                select(ServiceProvider).where(
                    ServiceProvider.status == "active"
                )
            )
            .scalars()
            .all()
        )

        if not providers:
            logger.info("recalculate_ranking_scores: no active providers found")
            return

        # Calculate platform average rating from all published reviews
        platform_avg_result = db.execute(
            select(func.avg(Review.rating)).where(
                Review.status == "published"
            )
        ).scalar_one()
        platform_avg_rating = float(platform_avg_result) if platform_avg_result else 3.0

        # Get max booking count across all providers for volume normalisation
        max_bookings_result = db.execute(
            select(func.count(Booking.id))
            .where(Booking.status == "completed")
            .group_by(Booking.provider_id)
            .order_by(func.count(Booking.id).desc())
            .limit(1)
        ).scalar_one_or_none()
        max_bookings = max_bookings_result if max_bookings_result else 1

        updated_count = 0
        for provider in providers:
            # ── Average rating and review count from published reviews ────
            review_stats = db.execute(
                select(
                    func.avg(Review.rating),
                    func.count(Review.id),
                ).where(
                    Review.reviewee_type == "provider",
                    Review.reviewee_id == provider.id,
                    Review.status == "published",
                )
            ).one()
            avg_rating = float(review_stats[0]) if review_stats[0] else 0.0
            review_count = review_stats[1] or 0

            # ── Bayesian rating ──────────────────────────────────────────
            bayesian = bayesian_rating(
                provider_rating=avg_rating,
                provider_review_count=review_count,
                platform_avg_rating=platform_avg_rating,
                min_reviews=min_reviews,
            )
            # Normalise to 0-1 range (rating is 0-5)
            bayesian_normalised = bayesian / 5.0

            # ── Acceptance rate ──────────────────────────────────────────
            confirmed_count = db.execute(
                select(func.count(Booking.id)).where(
                    Booking.provider_id == provider.id,
                    Booking.status.in_(
                        ["confirmed", "in_progress", "awaiting_approval",
                         "ready", "completed"]
                    ),
                )
            ).scalar_one()

            # Cancelled by provider: bookings that went from pending to cancelled
            # by provider action (not customer or system)
            cancelled_by_provider = db.execute(
                select(func.count(Booking.id)).where(
                    Booking.provider_id == provider.id,
                    Booking.status == "cancelled",
                    Booking.cancellation_reason.isnot(None),
                )
            ).scalar_one()

            total_decisions = confirmed_count + cancelled_by_provider
            acceptance_rate = (
                confirmed_count / total_decisions if total_decisions > 0 else 1.0
            )

            # ── Booking volume (normalised) ──────────────────────────────
            provider_bookings = db.execute(
                select(func.count(Booking.id)).where(
                    Booking.provider_id == provider.id,
                    Booking.status == "completed",
                )
            ).scalar_one()
            volume_normalised = (
                provider_bookings / max_bookings if max_bookings > 0 else 0.0
            )

            # ── Profile completeness ─────────────────────────────────────
            service_count = db.execute(
                select(func.count(Service.id)).where(
                    Service.provider_id == provider.id,
                    Service.status == "active",
                )
            ).scalar_one()

            completeness = compute_profile_completeness(
                has_description=bool(provider.description),
                has_photos=bool(provider.photos and len(provider.photos) >= 2),
                has_working_hours=bool(provider.working_hours),
                has_gst=bool(provider.gst_number),
                service_count=service_count,
            )

            # ── Base ranking score (60% portion) ─────────────────────────
            base_score = compute_base_ranking_score(
                bayesian_rating_score=bayesian_normalised,
                acceptance_rate=acceptance_rate,
                booking_volume_normalised=volume_normalised,
                profile_completeness=completeness,
            )

            # Update provider
            provider.ranking_score = round(base_score, 6)
            provider.rating_score = round(avg_rating, 2)
            provider.review_count = review_count
            updated_count += 1

        db.commit()
        logger.info(
            "recalculate_ranking_scores: updated %d providers", updated_count
        )
    except Exception:
        db.rollback()
        logger.exception("recalculate_ranking_scores: failed")
        raise
    finally:
        db.close()


# ── reset_cancellation_strikes ───────────────────────────────────────


@celery_app.task(
    bind=True,
    name="app.jobs.ranking_jobs.reset_cancellation_strikes",
)
def reset_cancellation_strikes(self) -> None:
    """Reset provider cancellation_strikes_30d monthly.

    Runs at 18:31 UTC daily (= 00:01 IST). Only performs the reset
    on the 1st of the month.

    ARCH-015: Idempotent — setting strike count to 0 when it is
              already 0 is a no-op.
    """
    from sqlalchemy import select, update

    from app.models.provider import ServiceProvider

    today = date.today()

    # Only run on the 1st of the month
    if today.day != 1:
        logger.info(
            "reset_cancellation_strikes: not the 1st (day=%d) — skipping",
            today.day,
        )
        return

    logger.info("reset_cancellation_strikes: starting monthly reset")

    db = _get_sync_db()
    try:
        result = db.execute(
            update(ServiceProvider)
            .where(ServiceProvider.cancellation_strikes_30d > 0)
            .values(cancellation_strikes_30d=0)
        )
        reset_count = result.rowcount

        db.commit()
        logger.info(
            "reset_cancellation_strikes: reset %d providers", reset_count
        )
    except Exception:
        db.rollback()
        logger.exception("reset_cancellation_strikes: failed")
        raise
    finally:
        db.close()
