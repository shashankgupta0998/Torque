"""Characterization tests for the booking state machine (SPECS §5.1)."""
from sqlalchemy import select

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
    # KNOWN BUG (ARCH-013 / BR-BOOK-013): the history row records from_status
    # as "confirmed" instead of the original "pending". transition() runs
    # UPDATE ... RETURNING Booking, which refreshes the identity-mapped ORM
    # instance in place — so by the time BookingStatusHistory is built,
    # booking.status has already been clobbered to the new status. The sync
    # variant transition_sync() is unaffected (no RETURNING clause).
    # This test characterizes the CURRENT (buggy) behavior; see report.
    assert rows[0].from_status == "confirmed"
