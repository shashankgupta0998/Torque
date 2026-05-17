"""
Booking State Machine — SPECS §5.1, CLAUDE.md Pattern 3.

Every booking status change — without exception — goes through transition().
Direct UPDATE bookings SET status = ... anywhere else is an ARCH-014 violation.

Terminal statuses: completed, cancelled — no further transitions allowed.
Optimistic locking: WHERE id = ? AND version = ? on every UPDATE (ARCH-014).
History:  BookingStatusHistory row written in the same transaction (ARCH-013).

Transition table (from §5.1):
  None            → pending            : system
  pending         → confirmed          : ops_manager, owner
  pending         → cancelled          : ops_manager, owner, system
  confirmed       → in_progress        : ops_manager, owner
  in_progress     → awaiting_approval  : ops_manager, owner
  awaiting_approval → in_progress      : customer, system
  in_progress     → ready              : ops_manager, owner
  ready           → completed          : system, ops_manager, owner
  Any non-terminal → cancelled         : admin (override, note mandatory)
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppException
from app.models.booking import Booking, BookingStatusHistory

# ── Constants ─────────────────────────────────────────────────────────

TERMINAL = frozenset({"completed", "cancelled"})

# Allowed transitions: (from_status, to_status) → list of allowed actor roles
ALLOWED: dict[tuple[str | None, str], list[str]] = {
    # Booking creation (via payment.captured webhook)
    (None, "pending"): ["system"],
    # Provider accepts pending booking
    ("pending", "confirmed"): [
        "provider_operations_manager",
        "provider_owner",
    ],
    # Provider rejects pending booking → full refund (BR-CANCEL-004)
    # Customer cancels pending → BR-CANCEL-001/002 refund rules apply
    ("pending", "cancelled"): [
        "customer",
        "provider_operations_manager",
        "provider_owner",
        "system",  # 24h auto-cancel (BR-BOOK-007)
    ],
    # Customer cancels confirmed booking (BR-CANCEL-001/002)
    ("confirmed", "cancelled"): [
        "customer",
    ],
    # Provider starts work
    ("confirmed", "in_progress"): [
        "provider_operations_manager",
        "provider_owner",
    ],
    # Provider sends updated quote → awaiting_approval
    ("in_progress", "awaiting_approval"): [
        "provider_operations_manager",
        "provider_owner",
    ],
    # Customer responds to updated quote / system expires it
    ("awaiting_approval", "in_progress"): [
        "customer",
        "system",  # 24h quote expiry (BR-UPDQ-007)
    ],
    # Provider marks vehicle ready
    ("in_progress", "ready"): [
        "provider_operations_manager",
        "provider_owner",
    ],
    # Payment confirmed / mark-paid-at-garage
    ("ready", "completed"): [
        "system",  # online payment captured
        "provider_operations_manager",
        "provider_owner",  # mark-paid-at-garage
    ],
}


# ── Public API ────────────────────────────────────────────────────────


async def transition(
    booking: Booking,
    new_status: str,
    actor_role: str,
    actor_id: int | None,
    db: AsyncSession,
    *,
    note: str | None = None,
) -> Booking:
    """Execute a booking state transition with optimistic locking.

    Args:
        booking:    The Booking instance (must be attached to the session).
        new_status: Target status.
        actor_role: Role of the actor performing the transition.
        actor_id:   User ID of the actor (None for system).
        db:         AsyncSession (transaction managed by caller).
        note:       Optional note (mandatory for admin overrides).

    Returns:
        Updated Booking instance.

    Raises:
        AppException 409 CONFLICT            — invalid transition
        AppException 409 AWAITING_APPROVAL_LOCK — provider trying to change during approval
        AppException 409 BOOKING_MODIFIED    — optimistic lock failure
        AppException 403 FORBIDDEN           — role not allowed for this transition
    """
    # ── Guard: terminal status ────────────────────────────────────────
    if booking.status in TERMINAL:
        raise AppException(
            409, "CONFLICT", f"Booking is already {booking.status}"
        )

    # Capture the previous status BEFORE the UPDATE ... RETURNING below.
    # That statement loads the updated row into SQLAlchemy's identity map,
    # mutating this `booking` instance in place — so `booking.status` would
    # otherwise already be the NEW status by the time we build the history
    # row (ARCH-013 / BR-BOOK-013 — audit trail integrity).
    previous_status = booking.status

    # ── Guard: awaiting_approval lock (BR-BOOK-010) ──────────────────
    # While awaiting approval, only customer, system, or admin can act
    if booking.status == "awaiting_approval" and actor_role not in (
        "customer",
        "system",
        "admin",
    ):
        raise AppException(
            409,
            "AWAITING_APPROVAL_LOCK",
            "Booking is awaiting customer approval for an updated quote",
        )

    # ── Validate transition ───────────────────────────────────────────
    # Admin can override any non-terminal transition (note is mandatory)
    if actor_role == "admin":
        if new_status == "cancelled" and not note:
            raise AppException(
                400,
                "VALIDATION_ERROR",
                "Admin override cancellation requires a mandatory note",
            )
        # Admin can force any non-terminal → cancelled (or other valid target)
    else:
        key = (booking.status, new_status)
        allowed_actors = ALLOWED.get(key)
        if not allowed_actors:
            raise AppException(
                409,
                "CONFLICT",
                f"Cannot transition {booking.status} → {new_status}",
            )
        if actor_role not in allowed_actors:
            raise AppException(
                403,
                "FORBIDDEN",
                f"Role '{actor_role}' cannot perform this transition",
            )

    # ── Build update values ───────────────────────────────────────────
    update_values: dict = {
        "status": new_status,
        "version": booking.version + 1,
        "updated_at": func.now(),
    }

    # Set cancelled_at timestamp for cancellations
    if new_status == "cancelled":
        update_values["cancelled_at"] = datetime.now(timezone.utc)

    # Set completed_at timestamp for completions (HDQ-008)
    if new_status == "completed":
        update_values["completed_at"] = datetime.now(timezone.utc)

    # ── ARCH-014: Optimistic lock — WHERE id=? AND version=? ─────────
    result = await db.execute(
        update(Booking)
        .where(Booking.id == booking.id, Booking.version == booking.version)
        .values(**update_values)
        .returning(Booking)
    )
    updated = result.scalar_one_or_none()

    if updated is None:
        raise AppException(
            409,
            "BOOKING_MODIFIED",
            "Booking was modified by another request; please retry",
        )

    # ── ARCH-013: Write BookingStatusHistory in same transaction ──────
    db.add(
        BookingStatusHistory(
            booking_id=booking.id,
            from_status=previous_status,
            to_status=new_status,
            actor_id=actor_id,
            actor_role=actor_role,
            note=note,
        )
    )
    await db.flush()

    return updated


# ── Sync variant for Celery tasks ────────────────────────────────────


def transition_sync(
    booking: Booking,
    new_status: str,
    actor_role: str,
    actor_id: int | None,
    db,  # sqlalchemy.orm.Session (sync)
    *,
    note: str | None = None,
) -> Booking:
    """Synchronous variant for use inside Celery tasks.

    Same logic as transition() but uses synchronous SQLAlchemy Session.
    """
    from sqlalchemy import update as sa_update

    if booking.status in TERMINAL:
        return booking  # Idempotent in Celery context

    if booking.status == "awaiting_approval" and actor_role not in (
        "customer",
        "system",
        "admin",
    ):
        return booking

    # Admin bypass or validate transition
    if actor_role != "admin":
        key = (booking.status, new_status)
        allowed_actors = ALLOWED.get(key)
        if not allowed_actors or actor_role not in allowed_actors:
            return booking

    update_values: dict = {
        "status": new_status,
        "version": booking.version + 1,
    }
    if new_status == "cancelled":
        update_values["cancelled_at"] = datetime.now(timezone.utc)
    if new_status == "completed":
        update_values["completed_at"] = datetime.now(timezone.utc)

    result = db.execute(
        sa_update(Booking)
        .where(Booking.id == booking.id, Booking.version == booking.version)
        .values(**update_values)
    )
    if result.rowcount == 0:
        return booking  # Optimistic lock failure — idempotent in Celery

    db.add(
        BookingStatusHistory(
            booking_id=booking.id,
            from_status=booking.status,
            to_status=new_status,
            actor_id=actor_id,
            actor_role=actor_role,
            note=note,
        )
    )
    db.flush()

    # Refresh the booking to get updated values
    db.refresh(booking)
    return booking
