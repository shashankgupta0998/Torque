"""
Review model — SPECS §7.1
BR-REV-001: Only after booking.status = completed.
BR-REV-002: One review per booking per reviewee_type (UNIQUE constraint).
BR-REV-003: Reviews cannot be edited after submission.
BR-REV-004: Rating 1-5 (required), comment max 500 chars.
BR-REV-005: Spam detection via completed_at timing (HDQ-008).
BR-REV-007: Only 'published' reviews count toward rating_score.
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Review(Base):
    __tablename__ = "reviews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    booking_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("bookings.id"),
        nullable=False,
    )
    customer_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id"),
        nullable=False,
    )
    reviewee_type: Mapped[str] = mapped_column(
        String(20), nullable=False
    )  # 'provider' | 'driver'
    reviewee_id: Mapped[int] = mapped_column(
        Integer, nullable=False
    )  # ServiceProvider.id or driver User.id
    rating: Mapped[int] = mapped_column(
        Integer, nullable=False
    )  # 1-5 (BR-REV-004)
    comment: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True
    )  # max 500 chars — enforced at API level
    status: Mapped[str] = mapped_column(
        String(20), default="published"
    )  # BR-REV-007
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "reviewee_type IN ('provider','driver')",
            name="ck_reviews_reviewee_type",
        ),
        CheckConstraint(
            "rating >= 1 AND rating <= 5",
            name="ck_reviews_rating",
        ),
        CheckConstraint(
            "status IN ('published','flagged','removed')",
            name="ck_reviews_status",
        ),
        # PRD §25.1 — one review per booking per reviewee
        UniqueConstraint(
            "booking_id", "reviewee_type", "reviewee_id",
            name="uq_reviews_booking_reviewee",
        ),
        Index("idx_reviews_reviewee", "reviewee_type", "reviewee_id", "status"),
    )
