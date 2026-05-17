# Phase 0 — Booking State Machine & Payment Webhook Tests — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Cover the two highest-risk money paths with automated tests: the booking state machine (every transition, role rules, optimistic locking) and the payment webhook (signature rejection, idempotency).

**Architecture:** A `booking_factory` fixture builds the FK object graph (customer, provider, service, vehicle) and persists a `Booking` in a chosen status — the state machine's `transition()` operates on a real persisted row. Webhook tests forge signatures with the app's own webhook secret. These are **characterization tests** of existing behavior; a failing test means a real bug to investigate, not a TDD red step.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy async, pytest, httpx.

**Covers:** the booking-state-machine and payment-webhook portions of GitHub issue #3.

**Scope note:** Plan 4 of the staged effort. Booking-*creation* end-to-end tests are deliberately excluded — that 165-line handler is the architecture audit's #1 refactor candidate ("Booking Intake module"); it will be tested after that refactor. The KYC tests and the issue-#4 flows are later plans.

---

### Task 1: `booking_factory` fixture (FK object graph)

**Files:**
- Modify: `web_torque/tests/conftest.py`

The state machine operates on a persisted `Booking`, which requires a customer, a provider (with its owner user), a service category, a service, and a vehicle. This fixture is an async factory that builds the whole graph and returns a `Booking` in a requested status.

- [ ] **Step 1: Read the models to confirm every required field**

Read `web_torque/app/models/{user,provider,service,vehicle,booking}.py`. For each model, note every column that is `nullable=False` with **no** `default`/`server_default` — those MUST be set explicitly by the factory.

- [ ] **Step 2: Add the `booking_factory` fixture to `web_torque/tests/conftest.py`**

Append this fixture. It is a **draft** built from the known required fields — when you run Step 3, fix any `NOT NULL` / `IntegrityError` by adding the missing field, using values consistent with the model:

```python
@pytest_asyncio.fixture
async def booking_factory(db):
    """Async factory: builds the FK object graph and returns a persisted Booking.

    Usage:  booking = await booking_factory(status="pending", version=1)
    """
    from datetime import datetime, timezone
    from decimal import Decimal

    from app.models.booking import Booking
    from app.models.provider import ServiceProvider
    from app.models.service import Service, ServiceCategory
    from app.models.user import User
    from app.models.vehicle import Vehicle

    _counter = {"n": 0}

    async def _make(status: str = "pending", version: int = 1) -> Booking:
        _counter["n"] += 1
        n = _counter["n"]

        customer = User(
            name=f"Cust {n}", email=f"cust{n}@test.com", phone=f"90000000{n:02d}",
            password_hash="x", role="customer", status="active", kyc_status="verified",
        )
        owner = User(
            name=f"Owner {n}", email=f"owner{n}@test.com", phone=f"91000000{n:02d}",
            password_hash="x", role="provider_owner", status="active",
        )
        db.add_all([customer, owner])
        await db.flush()

        provider = ServiceProvider(
            user_id=owner.id, business_name=f"Garage {n}",
            address="1 Test Rd", city="Mumbai",
        )
        category = ServiceCategory(name=f"Category {n}")
        db.add_all([provider, category])
        await db.flush()

        service = Service(
            provider_id=provider.id, category_id=category.id, name=f"Service {n}",
            price=Decimal("1000.00"), estimated_duration_mins=60,
        )
        vehicle = Vehicle(
            customer_id=customer.id, registration_number=f"MH01AB{n:04d}",
            make="Maruti", model_name="Swift", year=2021, rc_owner_name=f"Cust {n}",
            verification_source="digilocker", verification_status="verified",
        )
        db.add_all([service, vehicle])
        await db.flush()

        booking = Booking(
            customer_id=customer.id, provider_id=provider.id, vehicle_id=vehicle.id,
            service_id=service.id, status=status,
            scheduled_at=datetime(2026, 6, 1, 10, 0, tzinfo=timezone.utc),
            booking_fee=Decimal("50.00"), booking_fee_gst_amount=Decimal("9.00"),
            repair_cost=Decimal("1000.00"), repair_payment_status="pending",
            idempotency_key=f"idem-{n}", version=version,
        )
        db.add(booking)
        await db.flush()
        return booking

    return _make
```

- [ ] **Step 3: Verify the factory works**

Create a temporary check or add a quick test, then run it: a call `await booking_factory(status="pending")` must persist a `Booking` with no `IntegrityError`. If a `NOT NULL` violation occurs, read the offending model, add the missing required field to the factory with a sensible value, and re-run. Remove the temporary check before committing (the factory is exercised for real in Task 2).

- [ ] **Step 4: Verify conftest imports cleanly and the suite still passes**

Run: `cd web_torque && python3 -m pytest -v`
Expected: PASS — existing 18 tests still green.

- [ ] **Step 5: Commit**

```bash
cd web_torque && git add tests/conftest.py
git commit -m "test: add booking_factory fixture for state machine tests"
```

---

### Task 2: State machine — legal transition + history row

**Files:**
- Create: `web_torque/tests/test_booking_state_machine.py`

`booking_state_machine.transition()` performs a status change with optimistic locking and writes a `BookingStatusHistory` row in the same transaction (ARCH-013).

- [ ] **Step 1: Write the tests**

Create `web_torque/tests/test_booking_state_machine.py`:

```python
"""Characterization tests for the booking state machine (SPECS §5.1)."""
from sqlalchemy import select

from app.models.booking import BookingStatusHistory
from app.services import booking_state_machine


async def test_legal_transition_updates_status_and_bumps_version(db, booking_factory):
    booking = await booking_factory(status="pending", version=1)

    updated = await booking_state_machine.transition(
        booking, "confirmed", "provider_owner", actor_id=1, db=db
    )

    assert updated.status == "confirmed"
    assert updated.version == 2


async def test_transition_writes_a_history_row(db, booking_factory):
    booking = await booking_factory(status="pending", version=1)

    await booking_state_machine.transition(
        booking, "confirmed", "provider_owner", actor_id=7, db=db
    )

    rows = (
        await db.execute(
            select(BookingStatusHistory).where(
                BookingStatusHistory.booking_id == booking.id
            )
        )
    ).scalars().all()
    assert len(rows) == 1
    assert rows[0].from_status == "pending"
    assert rows[0].to_status == "confirmed"
    assert rows[0].actor_role == "provider_owner"
```

- [ ] **Step 2: Run the tests**

Run: `cd web_torque && python3 -m pytest tests/test_booking_state_machine.py -v`
Expected: PASS — both tests green.

If a test fails, investigate `app/services/booking_state_machine.py` — real bug vs. wrong test assumption — and report. Do not paper over a failure.

- [ ] **Step 3: Commit**

```bash
cd web_torque && git add tests/test_booking_state_machine.py
git commit -m "test: cover legal booking transition + history row"
```

---

### Task 3: State machine — invalid transition, wrong role, terminal guard

**Files:**
- Modify: `web_torque/tests/test_booking_state_machine.py`

`transition()` raises `AppException`: `409 CONFLICT` for an undefined transition, `403 FORBIDDEN` for a disallowed role, `409 CONFLICT` when the booking is already terminal.

- [ ] **Step 1: Append the tests**

Append to `web_torque/tests/test_booking_state_machine.py`:

```python
import pytest

from app.core.errors import AppException


async def test_undefined_transition_is_rejected(db, booking_factory):
    booking = await booking_factory(status="pending", version=1)
    with pytest.raises(AppException) as exc:
        await booking_state_machine.transition(
            booking, "ready", "provider_owner", actor_id=1, db=db
        )
    assert exc.value.status_code == 409


async def test_transition_by_disallowed_role_is_forbidden(db, booking_factory):
    booking = await booking_factory(status="pending", version=1)
    # 'customer' may not confirm a booking — only provider roles can
    with pytest.raises(AppException) as exc:
        await booking_state_machine.transition(
            booking, "confirmed", "customer", actor_id=1, db=db
        )
    assert exc.value.status_code == 403


async def test_transition_from_terminal_status_is_rejected(db, booking_factory):
    booking = await booking_factory(status="completed", version=1)
    with pytest.raises(AppException) as exc:
        await booking_state_machine.transition(
            booking, "in_progress", "provider_owner", actor_id=1, db=db
        )
    assert exc.value.status_code == 409
```

- [ ] **Step 2: Run the tests**

Run: `cd web_torque && python3 -m pytest tests/test_booking_state_machine.py -v`
Expected: PASS — all 5 tests in the file green.

If a test fails, investigate and report — do not paper over it.

- [ ] **Step 3: Commit**

```bash
cd web_torque && git add tests/test_booking_state_machine.py
git commit -m "test: cover invalid transition, wrong role, terminal guard"
```

---

### Task 4: State machine — optimistic lock conflict

**Files:**
- Modify: `web_torque/tests/test_booking_state_machine.py`

ARCH-014: the `UPDATE` is gated on `WHERE id=? AND version=?`. A transition against a stale `version` updates zero rows and raises `409 BOOKING_MODIFIED`.

- [ ] **Step 1: Append the test**

Append to `web_torque/tests/test_booking_state_machine.py`:

```python
async def test_stale_version_raises_booking_modified(db, booking_factory):
    # Booking row is at version 1; the in-memory instance claims version 99 (stale)
    booking = await booking_factory(status="pending", version=1)
    booking.version = 99  # simulate another request having advanced the row

    with pytest.raises(AppException) as exc:
        await booking_state_machine.transition(
            booking, "confirmed", "provider_owner", actor_id=1, db=db
        )
    assert exc.value.status_code == 409
    assert exc.value.code == "BOOKING_MODIFIED"
```

- [ ] **Step 2: Run the test**

Run: `cd web_torque && python3 -m pytest tests/test_booking_state_machine.py -v -k version`
Expected: PASS.

Note on the assertion: `AppException` exposes its error code — confirm the attribute name by reading `app/core/errors.py` (it is `code`). If the attribute differs, adjust the assertion to match and note it.

If the test fails for a non-assertion reason, investigate and report.

- [ ] **Step 3: Commit**

```bash
cd web_torque && git add tests/test_booking_state_machine.py
git commit -m "test: cover optimistic-lock BOOKING_MODIFIED conflict"
```

---

### Task 5: Payment webhook — invalid signature rejected

**Files:**
- Create: `web_torque/tests/test_webhooks.py`

`POST /api/v1/webhooks/razorpay` and `/webhooks/surepass/aadhaar` must reject a request whose signature does not verify — `400 VALIDATION_ERROR`, with no processing (AC-SEC-005, AC-SEC-006).

- [ ] **Step 1: Write the tests**

Create `web_torque/tests/test_webhooks.py`:

```python
"""Characterization tests for payment + KYC webhook security (SPECS §4)."""

_RAZORPAY = "/api/v1/webhooks/razorpay"
_SUREPASS_AADHAAR = "/api/v1/webhooks/surepass/aadhaar"


async def test_razorpay_webhook_rejects_invalid_signature(client):
    resp = await client.post(
        _RAZORPAY,
        json={"event": "payment.captured", "payload": {}},
        headers={"X-Razorpay-Signature": "not-a-valid-signature"},
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"


async def test_razorpay_webhook_rejects_missing_signature(client):
    resp = await client.post(
        _RAZORPAY, json={"event": "payment.captured", "payload": {}}
    )
    assert resp.status_code == 400


async def test_surepass_aadhaar_webhook_rejects_invalid_signature(client):
    resp = await client.post(
        _SUREPASS_AADHAAR,
        json={"customer_id": 1, "data": {}},
        headers={"X-Surepass-Signature": "not-a-valid-signature"},
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"
```

- [ ] **Step 2: Run the tests**

Run: `cd web_torque && python3 -m pytest tests/test_webhooks.py -v`
Expected: PASS — all 3 tests green.

If a test fails, investigate `app/routers/webhooks.py` and report.

- [ ] **Step 3: Commit**

```bash
cd web_torque && git add tests/test_webhooks.py
git commit -m "test: reject webhook requests with invalid signatures"
```

---

### Task 6: Payment webhook — idempotency on duplicate event

**Files:**
- Modify: `web_torque/tests/test_webhooks.py`

ARCH-016 / BR-PAY-003: a Razorpay webhook whose `gateway_event_id` already exists in `payment_events` must return `200 {"success": true}` and NOT process again — preventing double-charges/double-refunds.

- [ ] **Step 1: Determine how to forge a valid Razorpay signature**

Read `web_torque/app/integrations/razorpay_client.py` — find `verify_webhook_signature(raw_body, signature, secret)` and note exactly how it computes the expected signature (Razorpay standard: HMAC-SHA256 hex digest of the raw body with the webhook secret). The test must compute the signature the same way, using `settings.RAZORPAY_WEBHOOK_SECRET` (whatever its value — it may be empty in the test environment; HMAC with an empty-string key is still deterministic).

- [ ] **Step 2: Write the idempotency test**

Append to `web_torque/tests/test_webhooks.py`. This is a **draft** — adjust the signature computation in Step 3 to match what `razorpay_client.verify_webhook_signature` actually does:

```python
import hashlib
import hmac
import json

from app.config import settings
from app.models.payment import PaymentEvent


def _razorpay_signature(raw_body: bytes) -> str:
    secret = settings.RAZORPAY_WEBHOOK_SECRET.encode()
    return hmac.new(secret, raw_body, hashlib.sha256).hexdigest()


async def test_razorpay_webhook_is_idempotent_on_duplicate_event(client, db):
    event_id = "pay_duplicatetest123"

    # A PaymentEvent with this gateway_event_id already exists
    db.add(PaymentEvent(
        gateway_event_id=event_id,
        event_type="payment.captured",
        booking_id=None,
        amount=0,
        status="processed",
        raw_payload={},
    ))
    await db.commit()

    payload = {
        "event": "payment.captured",
        "payload": {"payment": {"entity": {"id": event_id, "amount": 5000, "notes": {}}}},
    }
    raw = json.dumps(payload).encode()
    resp = await client.post(
        _RAZORPAY,
        content=raw,
        headers={
            "X-Razorpay-Signature": _razorpay_signature(raw),
            "Content-Type": "application/json",
        },
    )

    assert resp.status_code == 200
    assert resp.json() == {"success": True}
```

- [ ] **Step 3: Run the test; align the signature + PaymentEvent fields with reality**

Run: `cd web_torque && python3 -m pytest tests/test_webhooks.py -v -k idempotent`

The test must PASS. Two things to verify and fix if needed:
1. **Signature** — if `verify_webhook_signature` computes the digest differently than `_razorpay_signature` above, make `_razorpay_signature` match it exactly. The webhook reaching the idempotency `200` (rather than `400`) proves the signature verified.
2. **`PaymentEvent` fields** — read `web_torque/app/models/payment.py`; if the `PaymentEvent` constructor in the test is missing a required (`NOT NULL`, no-default) column, add it with a sensible value.

If the webhook returns 400, the signature is still wrong — fix `_razorpay_signature`. If it returns 500, the idempotency short-circuit was not hit — investigate `app/routers/webhooks.py` and `payment_repo.gateway_event_exists`, and report.

- [ ] **Step 4: Run the full suite to confirm no regression**

Run: `cd web_torque && python3 -m pytest -v`
Expected: PASS — every test green.

- [ ] **Step 5: Commit**

```bash
cd web_torque && git add tests/test_webhooks.py
git commit -m "test: cover Razorpay webhook idempotency on duplicate event"
```

---

## Definition of Done

- [ ] `booking_factory` fixture builds the FK object graph and persists a `Booking`
- [ ] State machine covered: legal transition + history, invalid transition, wrong role, terminal guard, optimistic-lock conflict
- [ ] Payment webhook covered: invalid/missing signature rejected, duplicate-event idempotency
- [ ] `cd web_torque && pytest -v` runs green (full suite)
- [ ] The booking-state-machine and payment-webhook portions of GitHub issue #3 are satisfied
