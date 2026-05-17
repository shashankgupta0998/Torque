"""Characterization + module tests for booking intake (audit candidate #1).

These tests pin the current behaviour of POST /api/v1/bookings so that
after refactoring (Task 2), we can verify nothing changed.  They are the
refactor's safety net.
"""

from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio

from app.dependencies.auth import get_current_user, require_kyc_verified
from app.main import app


def _future_scheduled_at() -> datetime:
    """A valid scheduled_at: well beyond now + 2h, rounded to a full hour."""
    dt = datetime.now(timezone.utc) + timedelta(days=2)
    return dt.replace(minute=0, second=0, microsecond=0)


@pytest_asyncio.fixture
async def customer_client(client, prebooking_graph):
    """The test client, with auth dependencies overridden to the fixture customer.

    Overrides both require_kyc_verified (handler param) and get_current_user
    (used by the rate_limit_user dependency on the route) so the request
    bypasses authentication entirely.
    """
    app.dependency_overrides[require_kyc_verified] = lambda: prebooking_graph.customer
    app.dependency_overrides[get_current_user] = lambda: prebooking_graph.customer
    yield client
    app.dependency_overrides.pop(require_kyc_verified, None)
    app.dependency_overrides.pop(get_current_user, None)


def _booking_payload(graph, idempotency_key="intake-key-1"):
    return {
        "provider_id": graph.provider.id,
        "service_id": graph.service.id,
        "vehicle_id": graph.vehicle.id,
        "scheduled_at": _future_scheduled_at().isoformat(),
        "delivery_mode": "self_dropoff",
        "repair_payment_mode": "online",
        "idempotency_key": idempotency_key,
    }


@pytest.mark.asyncio
async def test_create_booking_returns_razorpay_order(
    customer_client, prebooking_graph, mock_razorpay
):
    resp = await customer_client.post(
        "/api/v1/bookings", json=_booking_payload(prebooking_graph)
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["razorpay_order_id"]
    assert body["currency"] == "INR"
    assert body["booking_draft_id"] == "intake-key-1"


@pytest.mark.asyncio
async def test_create_booking_rejects_unknown_provider(
    customer_client, prebooking_graph, mock_razorpay
):
    payload = _booking_payload(prebooking_graph, idempotency_key="intake-key-2")
    payload["provider_id"] = 999999
    resp = await customer_client.post("/api/v1/bookings", json=payload)
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_create_booking_rejects_vehicle_not_owned(
    customer_client, prebooking_graph, mock_razorpay
):
    payload = _booking_payload(prebooking_graph, idempotency_key="intake-key-3")
    payload["vehicle_id"] = 999999
    resp = await customer_client.post("/api/v1/bookings", json=payload)
    assert resp.status_code == 404


# ─── Direct module-level tests ─────────────────────────────────────────────

from app.schemas.booking import CreateBookingDTO
from app.services import booking_intake


def _dto(graph, idempotency_key="direct-key-1"):
    return CreateBookingDTO(
        provider_id=graph.provider.id,
        service_id=graph.service.id,
        vehicle_id=graph.vehicle.id,
        scheduled_at=_future_scheduled_at(),
        delivery_mode="self_dropoff",
        repair_payment_mode="online",
        idempotency_key=idempotency_key,
    )


@pytest.mark.asyncio
async def test_create_booking_draft_returns_response(
    db, fake_redis, prebooking_graph, mock_razorpay
):
    result = await booking_intake.create_booking_draft(
        _dto(prebooking_graph), prebooking_graph.customer, db, fake_redis
    )
    assert result.razorpay_order_id
    assert result.currency == "INR"
    assert result.booking_draft_id == "direct-key-1"


@pytest.mark.asyncio
async def test_create_booking_draft_is_idempotent(
    db, fake_redis, prebooking_graph, mock_razorpay
):
    dto = _dto(prebooking_graph, idempotency_key="direct-idem")
    first = await booking_intake.create_booking_draft(
        dto, prebooking_graph.customer, db, fake_redis
    )
    second = await booking_intake.create_booking_draft(
        dto, prebooking_graph.customer, db, fake_redis
    )
    # Same idempotency key → same Razorpay order returned, no new order
    assert second.razorpay_order_id == first.razorpay_order_id


@pytest.mark.asyncio
async def test_create_booking_draft_rejects_unknown_provider(
    db, fake_redis, prebooking_graph, mock_razorpay
):
    from app.core.errors import AppException

    dto = _dto(prebooking_graph, idempotency_key="direct-badprov")
    dto.provider_id = 999999
    with pytest.raises(AppException) as exc:
        await booking_intake.create_booking_draft(
            dto, prebooking_graph.customer, db, fake_redis
        )
    assert exc.value.status_code == 404
