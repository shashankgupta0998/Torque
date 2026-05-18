"""Per-booking invoicing tests — issue #4 (SPECS §10, BR-PAY-006, BR-GST-*)."""
from decimal import Decimal

import pytest_asyncio
from sqlalchemy import func, select

from app.dependencies.auth import get_current_user
from app.main import app
from app.models.invoice import Invoice


@pytest_asyncio.fixture
async def auth_client(client):
    def _as(user):
        app.dependency_overrides[get_current_user] = lambda: user
        return client

    yield _as
    app.dependency_overrides.pop(get_current_user, None)


async def _invoice_for(db, booking_id):
    return (
        await db.execute(select(Invoice).where(Invoice.booking_id == booking_id))
    ).scalars().one_or_none()


# ── invoice generated on the ready transition (BR-PAY-006) ───────────


async def test_invoice_created_when_booking_turns_ready(
    auth_client, cancellation_graph, db
):
    booking = await cancellation_graph.make_booking(status="in_progress")

    resp = await auth_client(cancellation_graph.owner).put(
        f"/api/v1/bookings/{booking.id}/status",
        json={"status": "ready"},
    )

    assert resp.status_code == 200, resp.json()
    invoice = await _invoice_for(db, booking.id)
    assert invoice is not None
    # repair_cost 1000 + booking_fee 50 + GST 9 (BR-GST — snapshotted amounts)
    assert invoice.total_amount == Decimal("1059.00")


async def test_invoice_carries_the_snapshotted_gst_amount(
    auth_client, cancellation_graph, db
):
    booking = await cancellation_graph.make_booking(status="in_progress")
    await auth_client(cancellation_graph.owner).put(
        f"/api/v1/bookings/{booking.id}/status", json={"status": "ready"}
    )

    invoice = await _invoice_for(db, booking.id)
    # ARCH-018: GST is the amount snapshotted on the booking, not recomputed.
    assert invoice.booking_fee_gst_amount == Decimal("9.00")
    assert invoice.booking_fee == Decimal("50.00")


# ── manual generation endpoint ───────────────────────────────────────


async def test_owner_can_manually_generate_invoice(
    auth_client, cancellation_graph, db
):
    booking = await cancellation_graph.make_booking(status="ready")

    resp = await auth_client(cancellation_graph.owner).post(
        f"/api/v1/bookings/{booking.id}/invoice"
    )

    assert resp.status_code == 201
    assert await _invoice_for(db, booking.id) is not None


async def test_invoice_generation_is_idempotent(
    auth_client, cancellation_graph, db
):
    booking = await cancellation_graph.make_booking(status="ready")

    first = await auth_client(cancellation_graph.owner).post(
        f"/api/v1/bookings/{booking.id}/invoice"
    )
    second = await auth_client(cancellation_graph.owner).post(
        f"/api/v1/bookings/{booking.id}/invoice"
    )

    assert first.json()["invoice_number"] == second.json()["invoice_number"]
    count = await db.scalar(
        select(func.count()).select_from(Invoice).where(
            Invoice.booking_id == booking.id
        )
    )
    assert count == 1  # no duplicate row


async def test_invoice_rejected_for_non_ready_booking(
    auth_client, cancellation_graph
):
    booking = await cancellation_graph.make_booking(status="confirmed")

    resp = await auth_client(cancellation_graph.owner).post(
        f"/api/v1/bookings/{booking.id}/invoice"
    )

    assert resp.status_code == 422
