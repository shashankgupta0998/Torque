"""Updated-quote flow tests — issue #4 (SPECS §10.5, BR-UPDQ-*)."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest_asyncio
from sqlalchemy import select

from app.dependencies.auth import get_current_user
from app.main import app
from app.models.quote import UpdatedQuote


@pytest_asyncio.fixture
async def auth_client(client):
    """`auth_client(user)` returns the test client acting as `user`."""

    def _as(user):
        app.dependency_overrides[get_current_user] = lambda: user
        return client

    yield _as
    app.dependency_overrides.pop(get_current_user, None)


# ── create ───────────────────────────────────────────────────────────


async def test_ops_manager_creates_updated_quote_locks_booking(
    auth_client, cancellation_graph, db
):
    booking = await cancellation_graph.make_booking(status="in_progress")

    resp = await auth_client(cancellation_graph.owner).post(
        f"/api/v1/bookings/{booking.id}/updated-quote",
        json={"issue_description": "Brake pads also worn", "extra_cost": "750.00"},
    )

    assert resp.status_code == 201
    await db.refresh(booking)
    assert booking.status == "awaiting_approval"  # BR-UPDQ-001


async def test_only_one_pending_updated_quote_per_booking(
    auth_client, cancellation_graph
):
    booking = await cancellation_graph.make_booking(status="in_progress")
    first = await auth_client(cancellation_graph.owner).post(
        f"/api/v1/bookings/{booking.id}/updated-quote",
        json={"issue_description": "First", "extra_cost": "100.00"},
    )
    assert first.status_code == 201

    second = await auth_client(cancellation_graph.owner).post(
        f"/api/v1/bookings/{booking.id}/updated-quote",
        json={"issue_description": "Second", "extra_cost": "200.00"},
    )
    assert second.status_code == 409  # BR-UPDQ-002


# ── approve / reject ─────────────────────────────────────────────────


async def test_customer_approves_updated_quote_adds_extra_cost(
    auth_client, cancellation_graph, db
):
    booking = await cancellation_graph.make_booking(status="in_progress")
    await auth_client(cancellation_graph.owner).post(
        f"/api/v1/bookings/{booking.id}/updated-quote",
        json={"issue_description": "Brake pads worn", "extra_cost": "750.00"},
    )

    resp = await auth_client(cancellation_graph.customer).post(
        f"/api/v1/bookings/{booking.id}/updated-quote/respond",
        json={"action": "approve"},
    )

    assert resp.status_code == 200
    await db.refresh(booking)
    assert booking.status == "in_progress"
    assert booking.repair_cost == Decimal("1750.00")  # 1000 + 750, BR-UPDQ-004
    quote = (await db.execute(select(UpdatedQuote))).scalars().one()
    assert quote.status == "approved"
    assert quote.responded_at is not None


async def test_customer_rejects_updated_quote_leaves_cost_unchanged(
    auth_client, cancellation_graph, db
):
    booking = await cancellation_graph.make_booking(status="in_progress")
    await auth_client(cancellation_graph.owner).post(
        f"/api/v1/bookings/{booking.id}/updated-quote",
        json={"issue_description": "Optional detailing", "extra_cost": "500.00"},
    )

    resp = await auth_client(cancellation_graph.customer).post(
        f"/api/v1/bookings/{booking.id}/updated-quote/respond",
        json={"action": "reject"},
    )

    assert resp.status_code == 200
    await db.refresh(booking)
    assert booking.status == "in_progress"
    assert booking.repair_cost == Decimal("1000.00")  # unchanged, BR-UPDQ-005
    quote = (await db.execute(select(UpdatedQuote))).scalars().one()
    assert quote.status == "rejected"


# ── expiry ───────────────────────────────────────────────────────────


async def test_responding_to_an_expired_quote_is_gone(
    auth_client, cancellation_graph, db
):
    """A quote past its 24h window cannot be acted on — BR-UPDQ-007."""
    booking = await cancellation_graph.make_booking(status="awaiting_approval")
    past = datetime.now(timezone.utc) - timedelta(hours=1)
    db.add(
        UpdatedQuote(
            booking_id=booking.id,
            provider_id=cancellation_graph.provider.id,
            issue_description="Sent a day ago",
            extra_cost=Decimal("300.00"),
            status="pending",
            sent_at=past - timedelta(hours=24),
            expires_at=past,
        )
    )
    await db.flush()

    resp = await auth_client(cancellation_graph.customer).post(
        f"/api/v1/bookings/{booking.id}/updated-quote/respond",
        json={"action": "approve"},
    )

    assert resp.status_code == 410
