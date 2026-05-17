# Booking Intake Module Refactor — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Extract the 155-line `create_booking` web handler into a testable `booking_intake` service module, with no change in behaviour, so booking creation can finally be tested directly.

**Architecture:** Today `app/routers/bookings.py::create_booking` (lines ~129–284) inlines all 12 steps of booking intake — pickup/feature-flag validation, advance-window check, provider/service/vehicle verification, idempotency, fee+GST snapshot, soft+hard slot locks, Razorpay order, Redis draft. This refactor is a **pure lift-and-move**: the logic moves verbatim into `app/services/booking_intake.py::create_booking_draft(dto, user, db, redis)`; the handler shrinks to a thin wrapper. Behaviour is unchanged. Safety net: HTTP characterization tests written *first* (Task 1) pin current behaviour and must keep passing after the move (Task 2); direct module tests (Task 3) are the new test surface.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy async, pytest, httpx, fakeredis.

**Covers:** architecture audit candidate #1 ("Booking creation has no module"). This also delivers the booking-creation test coverage deferred from Plan 4.

**Scope note:** Only the **intake** handler (`POST /bookings`, which creates the Razorpay order + Redis draft). The actual `Booking` row is created later by the `payment.captured` webhook — that code is NOT touched here.

---

### Task 1: `prebooking_graph` fixture + HTTP characterization tests

**Files:**
- Modify: `web_torque/tests/conftest.py`
- Create: `web_torque/tests/test_booking_intake.py`

Before refactoring, pin the current behaviour of `POST /api/v1/bookings` with tests that pass against the code as it is today. They are the safety net for Task 2.

- [ ] **Step 1: Add a `prebooking_graph` fixture to `web_torque/tests/conftest.py`**

It builds the object graph a booking needs — a KYC-verified customer, an active provider, an active service, an active vehicle — but NOT a `Booking`. Append:

```python
@pytest_asyncio.fixture
async def prebooking_graph(db):
    """Builds customer + provider + service + vehicle for booking-intake tests.

    Returns an object with: customer (User), provider (ServiceProvider),
    service (Service), vehicle (Vehicle).
    """
    from datetime import datetime, timezone
    from decimal import Decimal
    from types import SimpleNamespace

    from app.models.provider import ServiceProvider
    from app.models.service import Service, ServiceCategory
    from app.models.user import User
    from app.models.vehicle import Vehicle

    customer = User(
        name="Intake Cust", email="intakecust@test.com", phone="9800000001",
        password_hash="x", role="customer", status="active", kyc_status="verified",
    )
    owner = User(
        name="Intake Owner", email="intakeowner@test.com", phone="9810000001",
        password_hash="x", role="provider_owner", status="active",
    )
    db.add_all([customer, owner])
    await db.flush()

    provider = ServiceProvider(
        user_id=owner.id, business_name="Intake Garage",
        address="1 Test Rd", city="Mumbai",
    )
    category = ServiceCategory(name="Intake Category")
    db.add_all([provider, category])
    await db.flush()

    service = Service(
        provider_id=provider.id, category_id=category.id, name="Oil Change",
        price=Decimal("1000.00"), estimated_duration_mins=60,
    )
    vehicle = Vehicle(
        customer_id=customer.id, registration_number="MH01XX0001",
        make="Maruti", model_name="Swift", year=2021, rc_owner_name="Intake Cust",
        verification_source="digilocker", verification_status="verified",
    )
    db.add_all([service, vehicle])
    await db.flush()

    return SimpleNamespace(
        customer=customer, provider=provider, service=service, vehicle=vehicle
    )
```

- [ ] **Step 2: Verify the fixture works**

Run: `cd web_torque && python3 -c "import tests.conftest"` — must import cleanly. If a model has a required field this fixture omits, read the model and add it (the `booking_factory` fixture in the same file is a reference for the same models).

- [ ] **Step 3: Write the HTTP characterization tests**

Create `web_torque/tests/test_booking_intake.py`. The `POST /bookings` endpoint requires a KYC-verified customer (`Depends(require_kyc_verified)`); the test overrides that dependency to return the fixture's customer. `scheduled_at` must be ≥ 2h in the future (BR-BOOK-002).

```python
"""Characterization + module tests for booking intake (audit candidate #1)."""
from datetime import datetime, timedelta, timezone

import pytest_asyncio

from app.dependencies.auth import require_kyc_verified
from app.main import app


def _future_scheduled_at() -> datetime:
    """A valid scheduled_at: well beyond now + 2h, rounded to a full hour."""
    dt = datetime.now(timezone.utc) + timedelta(days=2)
    return dt.replace(minute=0, second=0, microsecond=0)


@pytest_asyncio.fixture
async def customer_client(client, prebooking_graph):
    """The test client, with require_kyc_verified overridden to the fixture customer."""
    app.dependency_overrides[require_kyc_verified] = lambda: prebooking_graph.customer
    yield client
    app.dependency_overrides.pop(require_kyc_verified, None)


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


async def test_create_booking_rejects_unknown_provider(
    customer_client, prebooking_graph, mock_razorpay
):
    payload = _booking_payload(prebooking_graph, idempotency_key="intake-key-2")
    payload["provider_id"] = 999999
    resp = await customer_client.post("/api/v1/bookings", json=payload)
    assert resp.status_code == 404


async def test_create_booking_rejects_vehicle_not_owned(
    customer_client, prebooking_graph, mock_razorpay
):
    payload = _booking_payload(prebooking_graph, idempotency_key="intake-key-3")
    payload["vehicle_id"] = 999999
    resp = await customer_client.post("/api/v1/bookings", json=payload)
    assert resp.status_code == 404
```

- [ ] **Step 4: Run the tests against the CURRENT (unrefactored) code**

Run: `cd web_torque && python3 -m pytest tests/test_booking_intake.py -v`
Expected: all 3 PASS — they characterize the current `create_booking` handler.

If a test does not pass, the test setup is wrong, not the app — investigate and fix the test setup (common causes: `mock_razorpay` does not patch the call `payment_service.create_booking_fee_order` actually makes — read `app/services/payment_service.py` `create_booking_fee_order` and `app/integrations/razorpay_client.py`, and patch the right function in `mock_razorpay` or add a local patch; or `scheduled_at` not far enough in the future). The 3 tests MUST pass against current code before proceeding — they are the refactor's safety net.

- [ ] **Step 5: Commit**

```bash
cd web_torque && git add tests/conftest.py tests/test_booking_intake.py
git commit -m "test: characterization tests for booking intake before refactor"
```

---

### Task 2: Extract the `booking_intake` module

**Files:**
- Create: `web_torque/app/services/booking_intake.py`
- Modify: `web_torque/app/routers/bookings.py` (the `create_booking` handler, ~lines 129–284)

A pure lift-and-move: the handler body becomes a module function; the handler calls it.

- [ ] **Step 1: Create `web_torque/app/services/booking_intake.py`**

Move the **body** of `create_booking` (everything from `r = redis_client` through the `return CreateBookingResponse(...)`) into a new function. Take `redis` as a parameter instead of using the module global. The function:

```python
"""Booking intake — validates a booking request and creates the Razorpay
order + Redis draft. Extracted from the create_booking handler (audit #1).

The Booking row itself is created later by the payment.captured webhook.
"""
from __future__ import annotations

import json
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppException
from app.models.service import Service
from app.models.user import User
from app.models.vehicle import Vehicle
from app.repositories import booking_repo, config_repo, provider_repo
from app.schemas.booking import CreateBookingDTO, CreateBookingResponse
from app.services import payment_service, slot_service

IST = ZoneInfo("Asia/Kolkata")


async def create_booking_draft(
    dto: CreateBookingDTO,
    user: User,
    db: AsyncSession,
    redis,
) -> CreateBookingResponse:
    """Validate a booking request, create the Razorpay order, store the Redis draft.

    Behaviour is identical to the original create_booking handler body.
    """
    # >>> PASTE THE EXACT HANDLER BODY HERE <<<
    # Move lines from `r = redis_client` ... through `return CreateBookingResponse(...)`
    # of the old handler, with this single change:
    #   - delete the line `r = redis_client`
    #   - use the `redis` parameter instead of `r` everywhere (or keep `r = redis`)
    # Do NOT change any logic, any check, any order of operations.
```

**Implementer:** copy the current handler body verbatim into this function. The ONLY change permitted is the redis source: the old body starts with `r = redis_client`; replace that with `r = redis` (so `r` now refers to the parameter). Every other line — validation, snapshot, locks, order, draft, return — is moved unchanged. Keep the imports this module needs (the draft block uses `json`, `Decimal`; `IST` is defined above).

- [ ] **Step 2: Thin the `create_booking` handler in `web_torque/app/routers/bookings.py`**

Replace the entire body of `create_booking` (everything after the docstring) with a call to the module. The handler keeps its decorator, signature, and docstring; the body becomes:

```python
    return await booking_intake.create_booking_draft(body, user, db, redis_client)
```

Add `booking_intake` to the services import in `bookings.py`:
```python
from app.services import booking_intake, booking_state_machine, payment_service, slot_service
```
Leave `redis_client` imported (the handler still passes it). If `payment_service` / `slot_service` / other names are now unused in `bookings.py` because only `create_booking` used them, leave the imports — other endpoints in the 961-line file may use them; do not remove imports unless you confirm they are unused file-wide.

- [ ] **Step 3: Run the characterization tests — they must still pass**

Run: `cd web_torque && python3 -m pytest tests/test_booking_intake.py -v`
Expected: all 3 still PASS — identical behaviour through the thin handler. This proves the lift-and-move is correct.

- [ ] **Step 4: Run the full suite**

Run: `cd web_torque && python3 -m pytest -v`
Expected: PASS — every test green, no regression.

- [ ] **Step 5: Commit**

```bash
cd web_torque && git add app/services/booking_intake.py app/routers/bookings.py
git commit -m "refactor: extract booking intake into a testable service module"
```

---

### Task 3: Direct module-level tests for `create_booking_draft`

**Files:**
- Modify: `web_torque/tests/test_booking_intake.py`

The payoff: with the module extracted, `create_booking_draft` can be tested directly — no HTTP, no auth override — the clean test surface the refactor created.

- [ ] **Step 1: Append direct module tests**

Append to `web_torque/tests/test_booking_intake.py`:

```python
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


async def test_create_booking_draft_returns_response(
    db, fake_redis, prebooking_graph, mock_razorpay
):
    result = await booking_intake.create_booking_draft(
        _dto(prebooking_graph), prebooking_graph.customer, db, fake_redis
    )
    assert result.razorpay_order_id
    assert result.currency == "INR"
    assert result.booking_draft_id == "direct-key-1"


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


async def test_create_booking_draft_rejects_unknown_provider(
    db, fake_redis, prebooking_graph, mock_razorpay
):
    import pytest

    from app.core.errors import AppException

    dto = _dto(prebooking_graph, idempotency_key="direct-badprov")
    dto.provider_id = 999999
    with pytest.raises(AppException) as exc:
        await booking_intake.create_booking_draft(
            dto, prebooking_graph.customer, db, fake_redis
        )
    assert exc.value.status_code == 404
```

- [ ] **Step 2: Run the module tests**

Run: `cd web_torque && python3 -m pytest tests/test_booking_intake.py -v`
Expected: PASS — all 6 tests in the file green (3 HTTP + 3 direct).

If the idempotency test fails: the original handler reads the Redis draft via the module-global `redis_client`, but `create_booking_draft` now uses the `redis` parameter — confirm the moved body uses `r` (the parameter) for BOTH the idempotency read (`r.get(f"booking_draft:...")`) and the draft write (`r.setex(...)`). Both must use the parameter. Investigate and report if behaviour genuinely differs.

- [ ] **Step 3: Run the full suite**

Run: `cd web_torque && python3 -m pytest -v`
Expected: PASS — every test green.

- [ ] **Step 4: Commit**

```bash
cd web_torque && git add tests/test_booking_intake.py
git commit -m "test: add direct module-level tests for create_booking_draft"
```

---

## Definition of Done

- [ ] `app/services/booking_intake.py` exists with `create_booking_draft(dto, user, db, redis)`
- [ ] `create_booking` handler is a thin wrapper — one call to the module
- [ ] Behaviour unchanged — the HTTP characterization tests pass before AND after the extraction
- [ ] Booking intake is now directly testable; 6 tests cover it
- [ ] `cd web_torque && pytest -v` runs green (full suite)
- [ ] Architecture audit candidate #1 is resolved; the deferred booking-creation tests are delivered
