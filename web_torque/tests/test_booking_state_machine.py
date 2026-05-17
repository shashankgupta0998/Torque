"""Characterization tests for the booking state machine (SPECS §5.1)."""
import pytest
from sqlalchemy import select

from app.core.errors import AppException
from app.models.booking import BookingStatusHistory
from app.services import booking_state_machine


async def test_legal_transition_updates_status_and_bumps_version(db, booking_factory):
    booking = await booking_factory(status="pending", version=1)

    # actor_id is a nullable FK to users.id (ON DELETE SET NULL); a literal id
    # would not correspond to any persisted user, so use None (valid actor).
    updated = await booking_state_machine.transition(
        booking, "confirmed", "provider_owner", actor_id=None, db=db
    )

    assert updated.status == "confirmed"
    assert updated.version == 2


async def test_transition_writes_a_history_row(db, booking_factory):
    booking = await booking_factory(status="pending", version=1)

    await booking_state_machine.transition(
        booking, "confirmed", "provider_owner", actor_id=None, db=db
    )

    rows = (
        await db.execute(
            select(BookingStatusHistory).where(
                BookingStatusHistory.booking_id == booking.id
            )
        )
    ).scalars().all()
    assert len(rows) == 1
    assert rows[0].to_status == "confirmed"
    assert rows[0].actor_role == "provider_owner"
    assert rows[0].from_status == "pending"


async def test_undefined_transition_is_rejected(db, booking_factory):
    booking = await booking_factory(status="pending", version=1)
    with pytest.raises(AppException) as exc:
        await booking_state_machine.transition(
            booking, "ready", "provider_owner", actor_id=None, db=db
        )
    assert exc.value.status_code == 409


async def test_transition_by_disallowed_role_is_forbidden(db, booking_factory):
    booking = await booking_factory(status="pending", version=1)
    # 'customer' may not confirm a booking — only provider roles can
    with pytest.raises(AppException) as exc:
        await booking_state_machine.transition(
            booking, "confirmed", "customer", actor_id=None, db=db
        )
    assert exc.value.status_code == 403


async def test_transition_from_terminal_status_is_rejected(db, booking_factory):
    booking = await booking_factory(status="completed", version=1)
    with pytest.raises(AppException) as exc:
        await booking_state_machine.transition(
            booking, "in_progress", "provider_owner", actor_id=None, db=db
        )
    assert exc.value.status_code == 409


async def test_stale_version_raises_booking_modified(db, booking_factory):
    # The in-memory instance still claims version 1, but another request has
    # already advanced the DB row to version 2. The optimistic-locked
    # UPDATE ... WHERE version = 1 matches zero rows -> BOOKING_MODIFIED.
    from sqlalchemy import text as _sa_text

    booking = await booking_factory(status="pending", version=1)
    booking_id = booking.id

    # Detach the instance so its attributes are never autoflushed back over the
    # row, then simulate a concurrent request advancing the row to version 2.
    db.expunge(booking)
    await db.execute(
        _sa_text("UPDATE bookings SET version = 2 WHERE id = :id"),
        {"id": booking_id},
    )

    assert booking.version == 1  # in-memory instance is stale

    with pytest.raises(AppException) as exc:
        await booking_state_machine.transition(
            booking, "confirmed", "provider_owner", actor_id=None, db=db
        )
    assert exc.value.status_code == 409
    assert exc.value.code == "BOOKING_MODIFIED"
