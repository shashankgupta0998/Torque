"""
Driver task router — MOD-013, SPECS §4.10, §5.2.

5 endpoints for driver pickup/drop-off workflow:
  GET  /driver/tasks                             → Driver lists tasks
  GET  /driver/tasks/{id}                        → Driver views task detail
  PUT  /driver/tasks/{id}/status                 → Driver updates task status
  POST /provider/bookings/{id}/assign-driver     → Ops manager assigns driver
  PUT  /provider/bookings/{id}/reassign-driver   → Ops manager reassigns driver

Driver Task State Machine (§5.2):
  assigned → en_route_to_customer → vehicle_picked_up → delivered_to_garage
  → en_route_return (requires booking.status = ready) → returned_to_customer

BR-DKYC-014: Driver must have overall_status = 'cleared' before assignment.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.errors import AppException
from app.dependencies.auth import (
    get_current_user,
    require_driver_kyc_cleared,
    require_role,
)
from app.models.user import User
from app.repositories import booking_repo, driver_task_repo, kyc_repo, provider_repo
from app.schemas.driver import (
    AssignDriverDTO,
    DriverTaskResponse,
    ReassignDriverDTO,
    UpdateDriverTaskStatusDTO,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Driver"])


# ── State machine transitions (§5.2) ────────────────────────────────

DRIVER_TRANSITIONS: dict[str, list[str]] = {
    "assigned": ["en_route_to_customer"],
    "en_route_to_customer": ["vehicle_picked_up"],
    "vehicle_picked_up": ["delivered_to_garage"],
    "delivered_to_garage": ["en_route_return"],
    "en_route_return": ["returned_to_customer"],
}


# ── Helpers ──────────────────────────────────────────────────────────


async def _verify_driver_kyc_cleared(
    db: AsyncSession, driver_id: int
) -> None:
    """Verify driver KYC is cleared.

    BR-DKYC-014: Driver must have overall_status = 'cleared' for assignment.
    ARCH-004: Uses kyc_repo instead of inline query.
    """
    kyc = await kyc_repo.get_driver_kyc(db, driver_id)
    if kyc is None or kyc.overall_status != "cleared":
        raise AppException(
            403,
            "DRIVER_KYC_UNCLEARED",
            "Driver KYC must be cleared before task assignment",
        )


async def _validate_driver_for_provider(
    db: AsyncSession,
    driver_id: int,
    provider_id: int,
) -> User:
    """Validate that a driver exists, has correct role, and belongs to provider."""
    driver_user = await db.get(User, driver_id)
    if driver_user is None:
        raise AppException(404, "NOT_FOUND", "Driver not found")
    if driver_user.role != "driver":
        raise AppException(
            422, "UNPROCESSABLE", "User is not a driver"
        )
    if driver_user.provider_id != provider_id:
        raise AppException(
            422,
            "UNPROCESSABLE",
            "Driver does not belong to this provider",
        )
    if driver_user.status != "active":
        raise AppException(
            422, "UNPROCESSABLE", "Driver account is not active"
        )
    return driver_user


# ── GET /driver/tasks ───────────────────────────────────────────────


@router.get(
    "/driver/tasks",
    response_model=list[DriverTaskResponse],
)
async def list_driver_tasks(
    date: str | None = Query(None, description="Filter by date (YYYY-MM-DD)"),
    user: User = Depends(require_driver_kyc_cleared),
    db: AsyncSession = Depends(get_db),
):
    """GET /driver/tasks — list tasks for the authenticated driver.

    Bearer (driver, kyc=cleared). Optional date filter.
    """
    tasks = await driver_task_repo.get_driver_tasks(
        db, user.id, date_str=date
    )
    return [DriverTaskResponse.model_validate(t) for t in tasks]


# ── GET /driver/tasks/{id} ──────────────────────────────────────────


@router.get(
    "/driver/tasks/{task_id}",
    response_model=DriverTaskResponse,
)
async def get_driver_task(
    task_id: int,
    user: User = Depends(require_driver_kyc_cleared),
    db: AsyncSession = Depends(get_db),
):
    """GET /driver/tasks/{id} — view task detail.

    Bearer (driver, kyc=cleared).
    """
    task = await driver_task_repo.get_or_404(db, task_id)

    if task.driver_id != user.id:
        raise AppException(404, "NOT_FOUND", "Driver task not found")

    return DriverTaskResponse.model_validate(task)


# ── PUT /driver/tasks/{id}/status ───────────────────────────────────


@router.put(
    "/driver/tasks/{task_id}/status",
    response_model=DriverTaskResponse,
)
async def update_driver_task_status(
    task_id: int,
    body: UpdateDriverTaskStatusDTO,
    user: User = Depends(require_driver_kyc_cleared),
    db: AsyncSession = Depends(get_db),
):
    """PUT /driver/tasks/{id}/status — driver updates task status.

    Validates state machine transitions per §5.2.
    delivered_to_garage → en_route_return requires booking.status = 'ready'.
    returned_to_customer sets completed_at.
    """
    task = await driver_task_repo.get_or_404(db, task_id)

    if task.driver_id != user.id:
        raise AppException(404, "NOT_FOUND", "Driver task not found")

    # Validate transition
    allowed_next = DRIVER_TRANSITIONS.get(task.status, [])
    if body.status not in allowed_next:
        raise AppException(
            409,
            "CONFLICT",
            f"Cannot transition from {task.status} to {body.status}",
        )

    # Special check: delivered_to_garage → en_route_return requires booking.status = ready
    if task.status == "delivered_to_garage" and body.status == "en_route_return":
        booking = await booking_repo.get_or_404(db, task.booking_id)
        if booking.status != "ready":
            raise AppException(
                409,
                "CONFLICT",
                "Cannot start return trip until booking status is 'ready'",
            )

    # Set completed_at when task is fully done
    completed_at = None
    if body.status == "returned_to_customer":
        completed_at = datetime.now(timezone.utc)

    updated = await driver_task_repo.update_status(
        db, task, body.status, completed_at=completed_at
    )

    # TODO (MOD-014): Trigger customer in-app notification for status update
    logger.info(
        "Driver task %d status updated: %s → %s (booking %d)",
        task_id,
        task.status,
        body.status,
        task.booking_id,
    )

    await db.commit()
    return DriverTaskResponse.model_validate(updated)


# ── POST /provider/bookings/{id}/assign-driver ──────────────────────


@router.post(
    "/provider/bookings/{booking_id}/assign-driver",
    response_model=DriverTaskResponse,
    status_code=201,
)
async def assign_driver(
    booking_id: int,
    body: AssignDriverDTO,
    user: User = Depends(require_role("provider_operations_manager", "provider_owner")),
    db: AsyncSession = Depends(get_db),
):
    """POST /provider/bookings/{id}/assign-driver — assign a driver to booking.

    Only for pickup bookings (delivery_mode = 'pickup').
    BR-DKYC-014: Driver must have overall_status = 'cleared'.
    """
    booking = await booking_repo.get_or_404(db, booking_id)

    # Verify booking belongs to user's provider
    if user.provider_id is None or booking.provider_id != user.provider_id:
        raise AppException(404, "NOT_FOUND", "Booking not found")

    # Check delivery mode
    if booking.delivery_mode != "pickup":
        raise AppException(
            422,
            "UNPROCESSABLE",
            "Driver can only be assigned to pickup bookings",
        )

    # Check no existing task
    existing = await driver_task_repo.get_by_booking_id(db, booking_id)
    if existing is not None:
        raise AppException(
            409, "CONFLICT", "A driver is already assigned to this booking"
        )

    # Validate driver: exists, is a driver, belongs to same provider
    driver_user = await _validate_driver_for_provider(
        db, body.driver_id, user.provider_id
    )

    # BR-DKYC-014: Check driver KYC
    await _verify_driver_kyc_cleared(db, body.driver_id)

    # Create task
    task = await driver_task_repo.create(
        db, booking_id=booking_id, driver_id=body.driver_id
    )
    await db.commit()

    return DriverTaskResponse.model_validate(task)


# ── PUT /provider/bookings/{id}/reassign-driver ─────────────────────


@router.put(
    "/provider/bookings/{booking_id}/reassign-driver",
    response_model=DriverTaskResponse,
)
async def reassign_driver(
    booking_id: int,
    body: ReassignDriverDTO,
    user: User = Depends(require_role("provider_operations_manager", "provider_owner")),
    db: AsyncSession = Depends(get_db),
):
    """PUT /provider/bookings/{id}/reassign-driver — reassign to different driver.

    Only allowed when task.status = 'assigned' (before pickup starts).
    """
    booking = await booking_repo.get_or_404(db, booking_id)

    # Verify booking belongs to user's provider
    if user.provider_id is None or booking.provider_id != user.provider_id:
        raise AppException(404, "NOT_FOUND", "Booking not found")

    # Find existing task
    task = await driver_task_repo.get_by_booking_id(db, booking_id)
    if task is None:
        raise AppException(
            404, "NOT_FOUND", "No driver task found for this booking"
        )

    # Can only reassign before pickup starts
    if task.status != "assigned":
        raise AppException(
            409,
            "CONFLICT",
            "Driver can only be reassigned while task status is 'assigned'",
        )

    # Validate new driver
    driver_user = await _validate_driver_for_provider(
        db, body.driver_id, user.provider_id
    )

    # Check new driver KYC
    await _verify_driver_kyc_cleared(db, body.driver_id)

    # Reassign
    updated = await driver_task_repo.reassign_driver(db, task, body.driver_id)
    await db.commit()

    return DriverTaskResponse.model_validate(updated)
