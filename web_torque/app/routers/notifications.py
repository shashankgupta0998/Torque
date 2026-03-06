"""
Notifications router — MOD-014, SPECS §4.11.

4 endpoints:
  GET  /notifications              — paginated list (optional is_read filter)
  GET  /notifications/unread-count — unread count (polling target, 30 s)
  PUT  /notifications/mark-all-read — bulk mark all as read
  PUT  /notifications/{id}/read    — mark single notification as read

Bearer (any authenticated user) via get_current_user.
ARCH-004: All DB queries through notification_repo.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.errors import AppException
from app.dependencies.auth import get_current_user
from app.models.user import User
from app.repositories import notification_repo
from app.schemas.common import PaginatedResponse, PaginationMeta
from app.schemas.notification import NotificationResponse, UnreadCountResponse

router = APIRouter(tags=["Notifications"])


# ── GET /notifications ────────────────────────────────────────────────


@router.get(
    "/notifications",
    response_model=PaginatedResponse,
)
async def list_notifications(
    is_read: bool | None = Query(None, description="Filter by read status"),
    page: int = Query(1, ge=1, description="Page number (1-indexed)"),
    page_size: int = Query(20, ge=1, le=100, description="Items per page"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """GET /notifications — paginated notification list.

    Bearer (any authenticated user). Optional is_read filter.
    Returns PaginatedResponse with NotificationResponse items.
    """
    offset = (page - 1) * page_size

    notifications = await notification_repo.get_user_notifications(
        db,
        user.id,
        is_read=is_read,
        limit=page_size,
        offset=offset,
    )
    total = await notification_repo.count_user_notifications(
        db,
        user.id,
        is_read=is_read,
    )
    total_pages = (total + page_size - 1) // page_size if total > 0 else 0

    return PaginatedResponse(
        data=[NotificationResponse.model_validate(n) for n in notifications],
        meta=PaginationMeta(
            page=page,
            page_size=page_size,
            total=total,
            total_pages=total_pages,
        ),
    )


# ── GET /notifications/unread-count ──────────────────────────────────


@router.get(
    "/notifications/unread-count",
    response_model=UnreadCountResponse,
)
async def unread_count(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """GET /notifications/unread-count — returns unread notification count.

    Bearer (any authenticated user). Polled every 30 s by frontend.
    """
    count = await notification_repo.count_unread(db, user.id)
    return UnreadCountResponse(count=count)


# ── PUT /notifications/mark-all-read ─────────────────────────────────


@router.put("/notifications/mark-all-read")
async def mark_all_read(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """PUT /notifications/mark-all-read — bulk mark all unread as read.

    Bearer (any authenticated user).
    Returns {"success": True, "count": N} where N is rows updated.
    """
    count = await notification_repo.mark_all_read(db, user.id)
    await db.commit()
    return {"success": True, "count": count}


# ── PUT /notifications/{id}/read ─────────────────────────────────────


@router.put(
    "/notifications/{notification_id}/read",
    response_model=NotificationResponse,
)
async def mark_read(
    notification_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """PUT /notifications/{id}/read — mark a single notification as read.

    Bearer (any authenticated user). Returns 404 if not found or not owned.
    """
    notification = await notification_repo.mark_read(db, notification_id, user.id)
    if notification is None:
        raise AppException(404, "NOT_FOUND", "Notification not found")
    await db.commit()
    return NotificationResponse.model_validate(notification)
