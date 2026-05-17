"""Characterization + module tests for cancellation policy (audit candidate #2).

These tests pin the current behaviour of the three cancellation paths
(POST /bookings/{id}/cancel, POST /bookings/{id}/reject, and the admin
cancellation-request approve/reject) BEFORE the refactor, then continue to
guard it afterwards. A failure means a real behaviour change — investigate.
"""
from datetime import datetime, timedelta, timezone

import pytest_asyncio

from app.dependencies.auth import get_current_user
from app.main import app

_CANCEL = "/api/v1/bookings/{id}/cancel"
_REJECT = "/api/v1/bookings/{id}/reject"
_CREATE_CR = "/api/v1/provider/bookings/{id}/cancellation-request"
_ACT_CR = "/api/v1/admin/bookings/{id}/cancellation-request"


@pytest_asyncio.fixture
async def auth_client(client):
    """The test client with an `as_user(user)` helper that overrides
    get_current_user, so a request can act as any role."""

    def as_user(user):
        app.dependency_overrides[get_current_user] = lambda: user
        return client

    yield as_user
    app.dependency_overrides.pop(get_current_user, None)


async def test_customer_cancel_beyond_2h_refunds(
    auth_client, cancellation_graph, mock_refund, db
):
    booking = await cancellation_graph.make_booking(status="confirmed")
    resp = await auth_client(cancellation_graph.customer).post(
        _CANCEL.format(id=booking.id), json={"reason": "Changed my mind"}
    )
    assert resp.status_code == 200
    await db.refresh(booking)
    assert booking.status == "cancelled"
    assert booking.booking_fee_refunded is True
    mock_refund.delay.assert_called_once_with(booking.id)


async def test_customer_cancel_within_2h_forfeits(
    auth_client, cancellation_graph, mock_refund, db
):
    soon = datetime.now(timezone.utc) + timedelta(hours=1)
    booking = await cancellation_graph.make_booking(
        status="confirmed", scheduled_at=soon
    )
    resp = await auth_client(cancellation_graph.customer).post(
        _CANCEL.format(id=booking.id), json={"reason": "Too late"}
    )
    assert resp.status_code == 200
    await db.refresh(booking)
    assert booking.status == "cancelled"
    assert booking.booking_fee_refunded is False
    mock_refund.delay.assert_not_called()


async def test_customer_cannot_cancel_in_progress_booking(
    auth_client, cancellation_graph, mock_refund, db
):
    booking = await cancellation_graph.make_booking(status="in_progress")
    resp = await auth_client(cancellation_graph.customer).post(
        _CANCEL.format(id=booking.id), json={"reason": "Nope"}
    )
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "CANCELLATION_NOT_ALLOWED"
    await db.refresh(booking)
    assert booking.status == "in_progress"


async def test_admin_cancel_without_reason_is_rejected(
    auth_client, cancellation_graph, mock_refund, db
):
    booking = await cancellation_graph.make_booking(status="confirmed")
    resp = await auth_client(cancellation_graph.admin).post(
        _CANCEL.format(id=booking.id), json={}
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"


async def test_admin_cancel_with_reason_refunds(
    auth_client, cancellation_graph, mock_refund, db
):
    booking = await cancellation_graph.make_booking(status="confirmed")
    resp = await auth_client(cancellation_graph.admin).post(
        _CANCEL.format(id=booking.id), json={"reason": "Admin override"}
    )
    assert resp.status_code == 200
    await db.refresh(booking)
    assert booking.status == "cancelled"
    assert booking.booking_fee_refunded is True
    mock_refund.delay.assert_called_once_with(booking.id)


async def test_provider_reject_pending_booking_refunds(
    auth_client, cancellation_graph, mock_refund, db
):
    booking = await cancellation_graph.make_booking(status="pending")
    resp = await auth_client(cancellation_graph.owner).post(
        _REJECT.format(id=booking.id), json={"reason": "Workshop closed"}
    )
    assert resp.status_code == 200
    await db.refresh(booking)
    assert booking.status == "cancelled"
    assert booking.booking_fee_refunded is True
    mock_refund.delay.assert_called_once_with(booking.id)


async def test_admin_approve_cancellation_request_cancels_and_refunds(
    auth_client, cancellation_graph, mock_refund, db
):
    booking = await cancellation_graph.make_booking(status="confirmed")

    create = await auth_client(cancellation_graph.owner).post(
        _CREATE_CR.format(id=booking.id), json={"reason": "Power outage"}
    )
    assert create.status_code == 201

    act = await auth_client(cancellation_graph.admin).put(
        _ACT_CR.format(id=booking.id),
        json={"action": "approve", "note": "Approved"},
    )
    assert act.status_code == 200
    assert act.json()["status"] == "approved"
    await db.refresh(booking)
    assert booking.status == "cancelled"
    assert booking.booking_fee_refunded is True
    mock_refund.delay.assert_called_once_with(booking.id)


async def test_admin_reject_cancellation_request_keeps_booking_confirmed(
    auth_client, cancellation_graph, mock_refund, db
):
    booking = await cancellation_graph.make_booking(status="confirmed")

    create = await auth_client(cancellation_graph.owner).post(
        _CREATE_CR.format(id=booking.id), json={"reason": "Maybe cancel"}
    )
    assert create.status_code == 201

    act = await auth_client(cancellation_graph.admin).put(
        _ACT_CR.format(id=booking.id),
        json={"action": "reject", "note": "Denied"},
    )
    assert act.status_code == 200
    assert act.json()["status"] == "rejected"
    await db.refresh(booking)
    assert booking.status == "confirmed"
    assert booking.booking_fee_refunded is False
    mock_refund.delay.assert_not_called()


# ─── Direct module-level tests ─────────────────────────────────────────────

from app.services import cancellation_service


def test_customer_refund_due_true_beyond_2h():
    far = datetime.now(timezone.utc) + timedelta(hours=5)
    assert cancellation_service.customer_refund_due(far) is True


def test_customer_refund_due_false_within_2h():
    soon = datetime.now(timezone.utc) + timedelta(minutes=30)
    assert cancellation_service.customer_refund_due(soon) is False


async def test_cancel_with_refund_dispatches_refund_when_true(
    cancellation_graph, mock_refund, db
):
    booking = await cancellation_graph.make_booking(status="confirmed")
    updated = await cancellation_service.cancel_with_refund(
        booking,
        actor_role="admin",
        actor_id=cancellation_graph.admin.id,
        note="Admin override",
        refund=True,
        db=db,
    )
    assert updated.status == "cancelled"
    assert updated.booking_fee_refunded is True
    mock_refund.delay.assert_called_once_with(booking.id)


async def test_cancel_with_refund_skips_refund_when_false(
    cancellation_graph, mock_refund, db
):
    booking = await cancellation_graph.make_booking(status="confirmed")
    updated = await cancellation_service.cancel_with_refund(
        booking,
        actor_role="customer",
        actor_id=cancellation_graph.customer.id,
        note="Within 2h",
        refund=False,
        db=db,
    )
    assert updated.status == "cancelled"
    assert updated.booking_fee_refunded is False
    mock_refund.delay.assert_not_called()
