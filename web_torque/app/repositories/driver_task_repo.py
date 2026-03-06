"""
Driver task repository — DB operations for DriverTask.

ARCH-004: All DB queries go through the repository layer.
§5.2: Driver Task State Machine transitions.
"""

from __future__ import annotations

from datetime import datetime
from typing import Sequence

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppException
from app.models.driver import DriverTask


async def get_by_id(
    db: AsyncSession, task_id: int
) -> DriverTask | None:
    """Fetch a driver task by ID."""
    return await db.get(DriverTask, task_id)


async def get_or_404(
    db: AsyncSession, task_id: int
) -> DriverTask:
    """Fetch a driver task by ID or raise 404."""
    task = await db.get(DriverTask, task_id)
    if task is None:
        raise AppException(404, "NOT_FOUND", "Driver task not found")
    return task


async def get_by_booking_id(
    db: AsyncSession, booking_id: int
) -> DriverTask | None:
    """Fetch the driver task for a booking (UNIQUE constraint: max 1)."""
    result = await db.execute(
        select(DriverTask).where(DriverTask.booking_id == booking_id)
    )
    return result.scalar_one_or_none()


async def get_driver_tasks(
    db: AsyncSession,
    driver_id: int,
    *,
    date_str: str | None = None,
) -> Sequence[DriverTask]:
    """Fetch tasks for a driver, optionally filtered by assigned_at date.

    Args:
        driver_id: The driver's user ID.
        date_str:  Optional date filter in YYYY-MM-DD format.
    """
    query = select(DriverTask).where(DriverTask.driver_id == driver_id)

    if date_str:
        # Filter by date portion of assigned_at (cast to date)
        from sqlalchemy import cast, Date

        query = query.where(
            cast(DriverTask.assigned_at, Date) == date_str
        )

    query = query.order_by(DriverTask.assigned_at.desc())
    result = await db.execute(query)
    return result.scalars().all()


async def create(
    db: AsyncSession,
    *,
    booking_id: int,
    driver_id: int,
) -> DriverTask:
    """Create a new driver task.

    One DriverTask per booking (UNIQUE constraint on booking_id).
    """
    task = DriverTask(
        booking_id=booking_id,
        driver_id=driver_id,
        status="assigned",
    )
    db.add(task)
    await db.flush()
    return task


async def update_status(
    db: AsyncSession,
    task: DriverTask,
    new_status: str,
    *,
    completed_at: datetime | None = None,
) -> DriverTask:
    """Update driver task status."""
    task.status = new_status
    if completed_at is not None:
        task.completed_at = completed_at
    await db.flush()
    return task


async def reassign_driver(
    db: AsyncSession,
    task: DriverTask,
    new_driver_id: int,
) -> DriverTask:
    """Reassign a driver task to a different driver.

    Only allowed when task.status = 'assigned'.
    """
    task.driver_id = new_driver_id
    await db.flush()
    return task
