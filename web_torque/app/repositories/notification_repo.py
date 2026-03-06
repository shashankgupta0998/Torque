"""
Notification repository — MOD-014, SPECS §4.11.

ARCH-004: All DB queries go through the repository layer.
HDQ-021: Dedup check for booking-scoped notification events.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Sequence

from sqlalchemy import and_, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.notification import Notification


# ── Paginated list ────────────────────────────────────────────────────


async def get_user_notifications(
    db: AsyncSession,
    user_id: int,
    *,
    is_read: bool | None = None,
    limit: int = 20,
    offset: int = 0,
) -> Sequence[Notification]:
    """Fetch notifications for a user, ordered by created_at DESC.

    Optionally filter by read/unread status.
    """
    query = select(Notification).where(Notification.user_id == user_id)
    if is_read is not None:
        query = query.where(Notification.is_read == is_read)
    query = query.order_by(Notification.created_at.desc()).limit(limit).offset(offset)
    result = await db.execute(query)
    return result.scalars().all()


async def count_user_notifications(
    db: AsyncSession,
    user_id: int,
    *,
    is_read: bool | None = None,
) -> int:
    """Count notifications for a user, optionally filtered by read status."""
    query = select(func.count(Notification.id)).where(
        Notification.user_id == user_id
    )
    if is_read is not None:
        query = query.where(Notification.is_read == is_read)
    result = await db.execute(query)
    return result.scalar() or 0


# ── Unread count ──────────────────────────────────────────────────────


async def count_unread(db: AsyncSession, user_id: int) -> int:
    """Count unread notifications for a user (WHERE is_read = FALSE)."""
    result = await db.execute(
        select(func.count(Notification.id)).where(
            and_(
                Notification.user_id == user_id,
                Notification.is_read == False,  # noqa: E712
            )
        )
    )
    return result.scalar() or 0


# ── Mark single read ─────────────────────────────────────────────────


async def mark_read(
    db: AsyncSession,
    notification_id: int,
    user_id: int,
) -> Notification | None:
    """Mark a single notification as read. Set is_read=True and read_at=now.

    Returns the updated Notification, or None if not found / not owned.
    """
    result = await db.execute(
        update(Notification)
        .where(
            and_(
                Notification.id == notification_id,
                Notification.user_id == user_id,
            )
        )
        .values(is_read=True, read_at=datetime.now(timezone.utc))
        .returning(Notification)
    )
    notification = result.scalar_one_or_none()
    if notification is not None:
        await db.flush()
    return notification


# ── Mark all read ─────────────────────────────────────────────────────


async def mark_all_read(db: AsyncSession, user_id: int) -> int:
    """Bulk-mark all unread notifications as read for a user.

    Returns the number of rows updated.
    """
    now = datetime.now(timezone.utc)
    result = await db.execute(
        update(Notification)
        .where(
            and_(
                Notification.user_id == user_id,
                Notification.is_read == False,  # noqa: E712
            )
        )
        .values(is_read=True, read_at=now)
    )
    await db.flush()
    return result.rowcount  # type: ignore[return-value]


# ── Create ────────────────────────────────────────────────────────────


async def create(
    db: AsyncSession,
    *,
    user_id: int,
    event_type: str,
    title: str,
    body: str,
    booking_id: int | None = None,
) -> Notification:
    """Create a new in-app notification and return it."""
    notification = Notification(
        user_id=user_id,
        event_type=event_type,
        title=title,
        body=body,
        booking_id=booking_id,
    )
    db.add(notification)
    await db.flush()
    return notification


# ── Dedup check (HDQ-021) ────────────────────────────────────────────


async def get_by_user_event_booking(
    db: AsyncSession,
    user_id: int,
    event_type: str,
    booking_id: int,
) -> Notification | None:
    """Fetch existing notification for dedup return path (HDQ-021)."""
    result = await db.execute(
        select(Notification).where(
            and_(
                Notification.user_id == user_id,
                Notification.event_type == event_type,
                Notification.booking_id == booking_id,
            )
        )
    )
    return result.scalar_one_or_none()


async def exists_for_booking_event(
    db: AsyncSession,
    user_id: int,
    event_type: str,
    booking_id: int,
) -> bool:
    """Check if a notification already exists for this user + event_type + booking_id.

    HDQ-021: Prevents duplicate notifications on Celery retry for booking-scoped events.
    Non-booking notifications are deduped at the application level.
    """
    result = await db.execute(
        select(Notification.id).where(
            and_(
                Notification.user_id == user_id,
                Notification.event_type == event_type,
                Notification.booking_id == booking_id,
            )
        )
    )
    return result.scalar_one_or_none() is not None
