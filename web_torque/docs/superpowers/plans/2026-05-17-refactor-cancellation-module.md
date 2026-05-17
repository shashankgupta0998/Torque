# Cancellation Module Refactor — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Consolidate the booking-cancellation refund policy — today duplicated across three router handlers — into one testable `cancellation_service` module, with no change in behaviour.

**Architecture:** Cancellation logic is scattered across `app/routers/bookings.py`: `cancel_booking` (customer/admin), `reject_booking` (provider rejects a pending booking), and `admin_act_cancellation_request` (admin approves a provider's cancellation request). All three end with the same triad — transition the booking to `cancelled` via the state machine, set `booking_fee_refunded = True`, and dispatch `refund_booking_fee.delay(...)` — copy-pasted four times. The 2-hour refund-window rule (BR-CANCEL-001/002/003) is buried inside one branch of `cancel_booking`. This refactor extracts `app/services/cancellation_service.py` with two functions: `customer_refund_due(scheduled_at)` (the pure 2-hour-window rule) and `cancel_with_refund(booking, ...)` (the transition + refund mechanics). It is a **pure lift-and-move** — behaviour is unchanged. Safety net: HTTP characterization tests written *first* (Task 1) pin current behaviour and must keep passing after the extraction (Task 2); direct module tests (Task 3) are the new test surface.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy async, pytest, httpx, fakeredis.

**Covers:** architecture audit candidate #2 ("Cancellation policy has no module"). This also delivers the cancellation test coverage deferred from Plan 4.

**Scope note:** Only the **refund/transition triad** moves. The `AdminLog` log-before-act in `admin_act_cancellation_request`, the `CancellationRequest` row writes, the role/ownership guards, and the `cancellation_reason` assignment all stay in their routers — they are not duplicated and are out of scope. `transition_sync` (the Celery 24-hour auto-cancel path) is not touched.

---

### Task 1: Test fixtures + HTTP characterization tests

**Files:**
- Modify: `web_torque/tests/conftest.py`
- Create: `web_torque/tests/test_cancellation_service.py`

Before refactoring, pin the current behaviour of all three cancellation paths with tests that pass against the code as it is today. They are the safety net for Task 2.

- [ ] **Step 1: Add a `mock_refund` fixture to `web_torque/tests/conftest.py`**

The cancellation handlers dispatch a Celery task (`refund_booking_fee.delay(...)`) — calling `.delay()` for real would try to reach a broker. Append this fixture to `conftest.py` (after the `mock_razorpay` fixture):

```python
@pytest.fixture
def mock_refund(monkeypatch):
    """Patch the Celery refund task so .delay() records calls instead of
    enqueueing to a real broker.

    Both the cancellation handlers (today) and cancellation_service (after the
    refactor) import refund_booking_fee lazily — `from app.jobs.payment_jobs
    import refund_booking_fee` inside the function body — so patching the
    module attribute is picked up at call time.
    """
    fake = MagicMock()
    monkeypatch.setattr("app.jobs.payment_jobs.refund_booking_fee", fake)
    return fake
```

`MagicMock` is already imported at the top of `conftest.py` (`from unittest.mock import AsyncMock, MagicMock`).

- [ ] **Step 2: Add a `cancellation_graph` fixture to `web_torque/tests/conftest.py`**

It builds the object graph the cancellation endpoints need — a KYC-verified customer, an admin, a provider owner (with `provider_id` set so `_verify_booking_provider` passes), and the provider/service/vehicle — plus an async `make_booking(status, scheduled_at)` helper bound to that graph. Append to `conftest.py`:

```python
@pytest_asyncio.fixture
async def cancellation_graph(db):
    """Customer + admin + provider_owner (with provider_id) + provider/service/
    vehicle, plus an async make_booking() helper bound to this graph.

    Usage:  booking = await cancellation_graph.make_booking(status="confirmed")
    """
    from datetime import datetime, timezone
    from decimal import Decimal
    from types import SimpleNamespace

    from app.models.booking import Booking
    from app.models.provider import ServiceProvider
    from app.models.service import Service, ServiceCategory
    from app.models.user import User
    from app.models.vehicle import Vehicle

    customer = User(
        name="Cancel Cust", email="cancelcust@test.com", phone="9700000001",
        password_hash="x", role="customer", status="active", kyc_status="verified",
    )
    admin = User(
        name="Cancel Admin", email="canceladmin@test.com", phone="9700000002",
        password_hash="x", role="admin", status="active",
    )
    owner = User(
        name="Cancel Owner", email="cancelowner@test.com", phone="9700000003",
        password_hash="x", role="provider_owner", status="active",
    )
    db.add_all([customer, admin, owner])
    await db.flush()

    provider = ServiceProvider(
        user_id=owner.id, business_name="Cancel Garage",
        address="1 Test Rd", city="Mumbai",
    )
    category = ServiceCategory(name="Cancel Category")
    db.add_all([provider, category])
    await db.flush()

    owner.provider_id = provider.id  # so _verify_booking_provider passes
    service = Service(
        provider_id=provider.id, category_id=category.id, name="Oil Change",
        price=Decimal("1000.00"), estimated_duration_mins=60,
    )
    vehicle = Vehicle(
        customer_id=customer.id, registration_number="MH01CC0001",
        make="Maruti", model_name="Swift", year=2021, rc_owner_name="Cancel Cust",
        verification_source="digilocker", verification_status="verified",
    )
    db.add_all([service, vehicle])
    await db.flush()

    _counter = {"n": 0}

    async def make_booking(status: str = "confirmed", *, scheduled_at=None) -> Booking:
        _counter["n"] += 1
        booking = Booking(
            customer_id=customer.id, provider_id=provider.id, vehicle_id=vehicle.id,
            service_id=service.id, status=status,
            scheduled_at=scheduled_at
            or datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc),
            booking_fee=Decimal("50.00"), booking_fee_gst_amount=Decimal("9.00"),
            repair_cost=Decimal("1000.00"), repair_payment_status="pending",
            idempotency_key=f"cancel-idem-{_counter['n']}", version=1,
        )
        db.add(booking)
        await db.flush()
        return booking

    return SimpleNamespace(
        customer=customer, admin=admin, owner=owner,
        provider=provider, service=service, vehicle=vehicle,
        make_booking=make_booking,
    )
```

- [ ] **Step 3: Verify the fixtures import cleanly**

Run: `cd web_torque && python3 -c "import tests.conftest"` — must import cleanly. If a model has a required field this fixture omits, read the model and add it (the `booking_factory` and `prebooking_graph` fixtures in the same file are references for the same models).

- [ ] **Step 4: Write the HTTP characterization tests**

Create `web_torque/tests/test_cancellation_service.py`. Every cancellation endpoint roots its auth in `get_current_user` — `cancel_booking` depends on it directly; `reject_booking` and the cancellation-request endpoints depend on `require_role(...)`, whose inner dependency calls `get_current_user`. So overriding `get_current_user` is enough to act as any role.

```python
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
```

- [ ] **Step 5: Run the tests against the CURRENT (unrefactored) code**

Run: `cd web_torque && python3 -m pytest tests/test_cancellation_service.py -v`
Expected: all 8 PASS — they characterize the current handlers.

If a test does not pass, the test setup is most likely wrong, not the app — investigate and fix the test setup. Common causes: a model field the `cancellation_graph` fixture omits (read the model, compare to `booking_factory`); `mock_refund` not patching the right path (confirm the handlers do `from app.jobs.payment_jobs import refund_booking_fee`). But if you confirm the app genuinely behaves differently from what a test asserts, that is a real bug — STOP and report it; do not paper over a failure. The 8 tests MUST pass against current code before proceeding — they are the refactor's safety net.

- [ ] **Step 6: Commit**

```bash
cd web_torque && git add tests/conftest.py tests/test_cancellation_service.py
git commit -m "test: characterization tests for cancellation policy before refactor"
```

---

### Task 2: Extract the `cancellation_service` module

**Files:**
- Create: `web_torque/app/services/cancellation_service.py`
- Modify: `web_torque/app/routers/bookings.py` (`cancel_booking`, `reject_booking`, `admin_act_cancellation_request`)

A pure lift-and-move: the duplicated transition + refund triad becomes one module function; the 2-hour-window rule becomes one pure function; the three handlers call them.

- [ ] **Step 1: Create `web_torque/app/services/cancellation_service.py`**

```python
"""Cancellation policy — the single place that turns a cancellation into a
booking transition + refund. Extracted from three scattered router handlers
(cancel_booking, reject_booking, admin_act_cancellation_request — audit #2).

The 2-hour refund window (BR-CANCEL-001/002/003) is the pure helper
`customer_refund_due`; the transition + refund mechanics are `cancel_with_refund`.
"""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.booking import Booking
from app.services import booking_state_machine

IST = ZoneInfo("Asia/Kolkata")


def customer_refund_due(scheduled_at: datetime) -> bool:
    """BR-CANCEL-001/002/003: a customer gets a full Booking Fee refund only
    when cancelling more than 2 hours before the slot. The window is computed
    server-side in IST.
    """
    now_ist = datetime.now(IST)
    scheduled_ist = scheduled_at.astimezone(IST)
    return (scheduled_ist - now_ist).total_seconds() > 7200


async def cancel_with_refund(
    booking: Booking,
    *,
    actor_role: str,
    actor_id: int | None,
    note: str | None,
    refund: bool,
    db: AsyncSession,
) -> Booking:
    """Transition a booking to `cancelled` and, when `refund` is True, flag the
    Booking Fee as refunded and dispatch the async refund job (BR-CANCEL-008).

    Behaviour is identical to the inline logic previously duplicated across
    cancel_booking, reject_booking and admin_act_cancellation_request. The
    caller commits the transaction and sets `cancellation_reason` if needed.
    """
    updated = await booking_state_machine.transition(
        booking, "cancelled", actor_role, actor_id, db, note=note
    )
    if refund:
        updated.booking_fee_refunded = True
        await db.flush()
        # Local import — matches the routers' deferred import of the Celery
        # task and avoids a jobs<->services import cycle at module load.
        from app.jobs.payment_jobs import refund_booking_fee

        refund_booking_fee.delay(booking.id)
    return updated
```

- [ ] **Step 2: Add `cancellation_service` to the services import in `web_torque/app/routers/bookings.py`**

Change the existing services import line:

```python
from app.services import booking_intake, booking_state_machine, payment_service, slot_service
```

to:

```python
from app.services import (
    booking_intake,
    booking_state_machine,
    cancellation_service,
    payment_service,
    slot_service,
)
```

- [ ] **Step 3: Rewrite the `cancel_booking` handler in `web_torque/app/routers/bookings.py`**

Replace the entire `cancel_booking` function body (everything after the docstring — currently the lines that fetch the booking, branch on admin/customer, transition, set the refund flag, dispatch the refund job, set `cancellation_reason`, and commit) with this. The decorator, signature, and docstring are unchanged:

```python
    booking = await booking_repo.get_or_404(db, booking_id)

    if user.role == "admin":
        # Admin override — note mandatory (BR-CANCEL-009)
        if not body.reason:
            raise AppException(
                400,
                "VALIDATION_ERROR",
                "Admin override cancellation requires a reason",
            )
        updated = await cancellation_service.cancel_with_refund(
            booking,
            actor_role="admin",
            actor_id=user.id,
            note=body.reason,
            refund=True,  # BR-CANCEL-009: admin always gets full refund
            db=db,
        )

    elif user.role == "customer":
        await _verify_booking_owner(booking, user)

        # BR-CANCEL-007: Cannot cancel certain statuses
        non_cancellable = {"in_progress", "awaiting_approval", "ready", "completed"}
        if booking.status in non_cancellable:
            raise AppException(
                409,
                "CANCELLATION_NOT_ALLOWED",
                f"Cannot cancel booking in {booking.status} status",
            )

        # BR-CANCEL-001/002: Refund only when cancelling > 2h before the slot
        refund = cancellation_service.customer_refund_due(booking.scheduled_at)
        updated = await cancellation_service.cancel_with_refund(
            booking,
            actor_role="customer",
            actor_id=user.id,
            note=body.reason,
            refund=refund,
            db=db,
        )
    else:
        raise AppException(403, "FORBIDDEN", "Only customers or admins can cancel")

    updated.cancellation_reason = body.reason
    await db.commit()
    return BookingSummary.model_validate(updated)
```

This is behaviour-preserving: the admin branch previously did `transition` + `booking_fee_refunded = True` + `flush` + `refund_booking_fee.delay`; `cancel_with_refund(refund=True)` does exactly that. The customer branch previously computed the 2-hour window inline and only set the flag + dispatched when `> 7200` seconds; `customer_refund_due` is that exact computation and `cancel_with_refund(refund=refund)` applies it. The `cancellation_reason` assignment and `commit` are unchanged.

- [ ] **Step 4: Rewrite the `reject_booking` handler in `web_torque/app/routers/bookings.py`**

Replace the `reject_booking` function body (after the docstring) with this. Decorator, signature, and docstring unchanged:

```python
    booking = await booking_repo.get_or_404(db, booking_id)
    await _verify_booking_provider(booking, user, db)

    # BR-CANCEL-004: Provider rejects a pending booking → full refund
    updated = await cancellation_service.cancel_with_refund(
        booking,
        actor_role=user.role,
        actor_id=user.id,
        note=body.reason,
        refund=True,
        db=db,
    )
    updated.cancellation_reason = body.reason
    await db.commit()
    return BookingSummary.model_validate(updated)
```

Behaviour-preserving: the old body did `transition(note=body.reason)` + `booking_fee_refunded = True` + `cancellation_reason = body.reason` + `flush` + `refund_booking_fee.delay` + `commit`. `cancel_with_refund(refund=True)` performs the transition + flag + flush + dispatch; the handler sets `cancellation_reason` and commits.

- [ ] **Step 5: Rewrite the approve branch of `admin_act_cancellation_request` in `web_torque/app/routers/bookings.py`**

In `admin_act_cancellation_request`, the `if body.action == "approve":` branch currently fetches the booking, calls `booking_state_machine.transition(...)`, sets `booking.booking_fee_refunded = True`, flushes, and dispatches `refund_booking_fee.delay(booking_id)`. Replace that transition/refund block so the branch reads:

```python
        if body.action == "approve":
            cr.status = "approved"
            cr.admin_note = body.note
            cr.reviewed_by = user.id
            cr.reviewed_at = now
            await db.flush()

            # Cancel the booking — full refund (BR-CANCEL-006)
            booking = await booking_repo.get_or_404(db, booking_id)
            await cancellation_service.cancel_with_refund(
                booking,
                actor_role="admin",
                actor_id=user.id,
                note=f"Provider cancellation approved: {body.note}",
                refund=True,
                db=db,
            )

            # BR-BOOK-006: Strike counted (handled by nightly Celery job)
            log.result = "success"
```

Leave the `else:  # reject` branch, the `AdminLog` write, the `try/except`, and the final `commit` exactly as they are. Behaviour-preserving: the old approve block did `transition` + `booking.booking_fee_refunded = True` + `flush` + `refund_booking_fee.delay(booking_id)`; `cancel_with_refund(refund=True)` does the same (`booking.id == booking_id`).

- [ ] **Step 6: Leave unrelated imports alone**

`bookings.py` still uses `booking_state_machine` directly in other handlers (`accept_booking`, status updates, etc.) — keep it imported. The module-level `IST` constant and any other imports may be used elsewhere in this ~960-line file — do NOT remove an import unless you confirm it is unused file-wide with a grep. The three function-local `from app.jobs.payment_jobs import refund_booking_fee` lines inside the rewritten handlers are gone (the import now lives in `cancellation_service`); that is expected.

- [ ] **Step 7: Run the characterization tests — they must still pass**

Run: `cd web_torque && python3 -m pytest tests/test_cancellation_service.py -v`
Expected: all 8 still PASS — identical behaviour through the new module. This proves the lift-and-move is correct.

If a test now fails, the extraction changed behaviour — diff the new handler against the original logic above and fix the service or handler. Do not edit the tests to make them pass.

- [ ] **Step 8: Run the full suite**

Run: `cd web_torque && python3 -m pytest -v`
Expected: PASS — every test green, no regression.

- [ ] **Step 9: Commit**

```bash
cd web_torque && git add app/services/cancellation_service.py app/routers/bookings.py
git commit -m "refactor: extract cancellation policy into a testable service module"
```

---

### Task 3: Direct module-level tests for `cancellation_service`

**Files:**
- Modify: `web_torque/tests/test_cancellation_service.py`

The payoff: with the module extracted, the 2-hour-window rule and the refund mechanics can be tested directly — no HTTP, no auth override — the clean test surface the refactor created.

- [ ] **Step 1: Append direct module tests**

Append to `web_torque/tests/test_cancellation_service.py`:

```python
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
```

Note on the direct mechanics tests: `actor_role="admin"` cancelling a `confirmed` booking is an admin override (the state machine requires a non-empty `note` for an admin cancel — `note` is supplied). `actor_role="customer"` cancelling a `confirmed` booking is a defined transition in the state machine's `ALLOWED` table. Both succeed.

- [ ] **Step 2: Run the module tests**

Run: `cd web_torque && python3 -m pytest tests/test_cancellation_service.py -v`
Expected: PASS — all 12 tests in the file green (8 HTTP + 4 direct).

If a test fails, investigate — real bug vs. wrong assumption — and report. Do not paper over a failure.

- [ ] **Step 3: Run the full suite**

Run: `cd web_torque && python3 -m pytest -v`
Expected: PASS — every test green.

- [ ] **Step 4: Commit**

```bash
cd web_torque && git add tests/test_cancellation_service.py
git commit -m "test: add direct module-level tests for cancellation_service"
```

---

## Definition of Done

- [ ] `app/services/cancellation_service.py` exists with `customer_refund_due(scheduled_at)` and `cancel_with_refund(booking, ...)`
- [ ] The transition + `booking_fee_refunded` + `refund_booking_fee.delay` triad appears exactly once (in `cancel_with_refund`) — no longer duplicated across `cancel_booking`, `reject_booking`, `admin_act_cancellation_request`
- [ ] Behaviour unchanged — the 8 HTTP characterization tests pass before AND after the extraction
- [ ] Cancellation policy is now directly testable; 12 tests cover it
- [ ] `cd web_torque && pytest -v` runs green (full suite)
- [ ] Architecture audit candidate #2 is resolved; the deferred cancellation tests are delivered
