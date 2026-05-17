# Admin Audit Module Refactor — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the admin "log-before-act" ritual — copy-pasted across 16 handlers — with one tested `admin_audit` module, with no change in behaviour.

**Architecture:** Every admin mutation must, per ARCH-008 / BR-SEC-005, write an `AdminLog` row with `result="pending"` *before* the action, then set `result` to `"success"` or `"failed"` after. Today this 5-step ritual (build the log, `db.add`, `db.flush`, `try`/`except` setting the result, `commit`) is hand-written in 16 handlers across `admin_portal.py` (12), `kyc.py` (3), and `bookings.py` (1). Two structural variants exist and have drifted. This refactor extracts an async context manager — `app/services/admin_audit.py::admin_action(...)` — that owns the ritual; each handler wraps its action in `async with admin_action(...)`. It is a behaviour-preserving refactor. The context manager is fully unit-tested in isolation (Task 1); the migration (Tasks 2–3) is a mechanical transformation verified by keeping the full test suite green.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy async, pytest.

**Covers:** architecture audit candidate #3 ("the admin log-before-act ritual has no module").

**Scope note:** Only the audit-log ritual moves. The business work inside each handler, its pre-validation, its RBAC `Depends`, and its response shape are untouched. `AdminLog` query/list endpoints are not touched.

---

### Task 1: The `admin_audit` module + unit tests

**Files:**
- Create: `web_torque/app/services/admin_audit.py`
- Create: `web_torque/tests/test_admin_audit.py`

The context manager owns the ARCH-008 ritual. It is the new deep module; its behaviour is proven here in isolation before any handler is touched.

- [ ] **Step 1: Write the failing tests**

Create `web_torque/tests/test_admin_audit.py`:

```python
"""Tests for the admin_audit log-before-act context manager (ARCH-008 / BR-SEC-005)."""
import pytest
from sqlalchemy import select

from app.models.admin import AdminLog
from app.services import admin_audit


async def _make_admin(db):
    from app.models.user import User

    admin = User(
        name="Audit Admin", email="auditadmin@test.com", phone="9610000001",
        password_hash="x", role="admin", status="active",
    )
    db.add(admin)
    await db.flush()
    return admin


async def test_admin_action_success_writes_success_log(db):
    admin = await _make_admin(db)

    async with admin_audit.admin_action(
        db, admin_id=admin.id, action="test_action",
        entity_type="booking", entity_id=42, note="ok",
    ):
        pass  # the "work" succeeds

    rows = (await db.execute(select(AdminLog))).scalars().all()
    assert len(rows) == 1
    assert rows[0].result == "success"
    assert rows[0].action == "test_action"
    assert rows[0].entity_id == 42


async def test_admin_action_failure_writes_failed_log_and_reraises(db):
    admin = await _make_admin(db)

    with pytest.raises(ValueError):
        async with admin_audit.admin_action(
            db, admin_id=admin.id, action="test_action",
            entity_type="booking", entity_id=42, note="boom",
        ):
            raise ValueError("the work failed")

    # The failure must still leave a persisted 'failed' audit row (ARCH-008).
    rows = (await db.execute(select(AdminLog))).scalars().all()
    assert len(rows) == 1
    assert rows[0].result == "failed"


async def test_admin_action_yields_the_log_for_entity_id_backfill(db):
    admin = await _make_admin(db)

    async with admin_audit.admin_action(
        db, admin_id=admin.id, action="provider_create",
        entity_type="service_provider", entity_id=0, note="creating",
    ) as log:
        # Handlers that create a row backfill entity_id once the id is known.
        log.entity_id = 999

    rows = (await db.execute(select(AdminLog))).scalars().all()
    assert len(rows) == 1
    assert rows[0].entity_id == 999
    assert rows[0].result == "success"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd web_torque && python3 -m pytest tests/test_admin_audit.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.services.admin_audit'`.

- [ ] **Step 3: Create `web_torque/app/services/admin_audit.py`**

```python
"""Admin audit — the single owner of the ARCH-008 / BR-SEC-005 "log-before-act"
ritual. An AdminLog row is written with result="pending" BEFORE the action; on
success it becomes "success", on any exception it becomes "failed" and the
exception is re-raised. The failed audit row is committed regardless — the
audit trail is permanent.

Replaces the ritual previously hand-copied across 16 admin handlers.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.admin import AdminLog


@asynccontextmanager
async def admin_action(
    db: AsyncSession,
    *,
    admin_id: int,
    action: str,
    entity_type: str,
    entity_id: int,
    note: str | None,
) -> AsyncIterator[AdminLog]:
    """Wrap an admin mutation in the log-before-act ritual.

    Writes a `pending` AdminLog row and flushes it, then yields the row so the
    caller can run the action (and backfill `entity_id` for create actions).
    On clean exit the row is marked `success` and the transaction committed; on
    any exception it is marked `failed`, committed, and the exception re-raised.
    """
    log = AdminLog(
        admin_id=admin_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        note=note,
        result="pending",
    )
    db.add(log)
    await db.flush()

    try:
        yield log
    except Exception:
        log.result = "failed"
        await db.commit()
        raise
    else:
        log.result = "success"
        await db.commit()
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd web_torque && python3 -m pytest tests/test_admin_audit.py -v`
Expected: PASS — all 3 tests green.

- [ ] **Step 5: Commit**

```bash
cd web_torque && git add app/services/admin_audit.py tests/test_admin_audit.py
git commit -m "feat: add admin_audit log-before-act context manager"
```

---

### Task 2: Migrate the 12 `admin_portal.py` handlers

**Files:**
- Modify: `web_torque/app/routers/admin_portal.py`

Each of the 12 handlers currently inlines the ritual. Replace each with `async with admin_audit.admin_action(...)`. This is a behaviour-preserving mechanical transformation.

- [ ] **Step 1: Add the import**

At the top of `web_torque/app/routers/admin_portal.py`, add to the imports:

```python
from app.services import admin_audit
```

The existing `from app.models.admin import AdminLog` import may become unused after this task — check with grep at the end of the task and remove it only if unused file-wide.

- [ ] **Step 2: Understand the transformation**

Every target handler today has this shape:

```python
    # BR-SEC-005: Log-before-act
    log = AdminLog(
        admin_id=user.id,
        action="<ACTION>",
        entity_type="<ENTITY_TYPE>",
        entity_id=<ENTITY_ID_EXPR>,
        note=<NOTE_EXPR>,
        result="pending",
    )
    db.add(log)
    await db.flush()

    try:
        <WORK — one or more statements>
        log.result = "success"
        await db.commit()
    except Exception:
        log.result = "failed"
        await db.commit()
        raise

    return <RESPONSE>
```

Transform it to:

```python
    async with admin_audit.admin_action(
        db,
        admin_id=user.id,
        action="<ACTION>",
        entity_type="<ENTITY_TYPE>",
        entity_id=<ENTITY_ID_EXPR>,
        note=<NOTE_EXPR>,
    ) as log:
        <WORK — one or more statements, unchanged, indented one level>

    return <RESPONSE>
```

Rules:
- The `admin_action` argument values (`action`, `entity_type`, `entity_id`, `note`) are copied **verbatim** from the existing `AdminLog(...)` call. Drop only `result="pending"` (the context manager sets it).
- `<WORK>` is every statement that was between `await db.flush()` and `log.result = "success"` — moved verbatim into the `with` body, indented one level. Delete the `log.result = ...` / `await db.commit()` / `except` scaffolding lines.
- Anything before the `log = AdminLog(...)` line (the booking/entity fetch, pre-validation, `raise AppException(...)` guards) stays exactly where it is, BEFORE the `with`.
- Anything after the ritual (the `return`) stays after the `with`.
- Keep the `as log` binding. Two handlers need it (see Step 4); for the others it is harmless.

- [ ] **Step 3: Worked example — `settle_monthly_invoice` (standard case)**

Before:
```python
    invoice = await monthly_invoice_repo.get_or_404(db, invoice_id)

    if invoice.status == "settled":
        raise AppException(409, "CONFLICT", "Invoice is already settled")

    # BR-SEC-005: Log-before-act
    log = AdminLog(
        admin_id=user.id,
        action="monthly_invoice_settle",
        entity_type="monthly_invoice",
        entity_id=invoice_id,
        note=body.note,
        result="pending",
    )
    db.add(log)
    await db.flush()

    try:
        invoice = await monthly_invoice_repo.settle(db, invoice, user.id)
        await provider_repo.reinstate_invoice_status(db, invoice.provider_id)
        log.result = "success"
        await db.commit()
    except Exception:
        log.result = "failed"
        await db.commit()
        raise

    return MonthlyInvoiceResponse.model_validate(invoice)
```

After:
```python
    invoice = await monthly_invoice_repo.get_or_404(db, invoice_id)

    if invoice.status == "settled":
        raise AppException(409, "CONFLICT", "Invoice is already settled")

    async with admin_audit.admin_action(
        db,
        admin_id=user.id,
        action="monthly_invoice_settle",
        entity_type="monthly_invoice",
        entity_id=invoice_id,
        note=body.note,
    ) as log:
        invoice = await monthly_invoice_repo.settle(db, invoice, user.id)
        await provider_repo.reinstate_invoice_status(db, invoice.provider_id)

    return MonthlyInvoiceResponse.model_validate(invoice)
```

- [ ] **Step 4: Worked example — `create_provider` (entity_id backfill case)**

Two handlers — `create_provider` and `create_vehicle_document` — pass `entity_id=0` and then backfill `log.entity_id` once the new row's id is known. Keep that assignment inside the `with` body, using the `as log` binding. Example shape:

```python
    async with admin_audit.admin_action(
        db,
        admin_id=user.id,
        action="provider_create",
        entity_type="service_provider",
        entity_id=0,
        note=f"Creating provider: {body.business_name} in {body.city}",
    ) as log:
        provider = await provider_repo.create(db, ...)   # existing work, verbatim
        log.entity_id = provider.id                       # existing backfill, verbatim
        # ...any remaining existing work...

    return ProviderResponse.model_validate(provider)
```

If the existing handler sets `log.entity_id` somewhere in its work, that line is preserved verbatim inside the `with`. If it sets it differently (e.g. after the `try`), move it to the equivalent point inside the `with` body — the row must be updated before the `with` exits.

- [ ] **Step 5: Apply the transformation to all 12 handlers**

The 12 handlers in `web_torque/app/routers/admin_portal.py` (the `AdminLog(...)` call is near the cited line):

| Handler | `AdminLog` near line | Notes |
|---|---|---|
| `settle_monthly_invoice` | 130 | standard |
| `extend_invoice_grace` | 178 | standard |
| `replace_provider_slabs` | 228 | standard |
| `update_dispute` | 382 | standard |
| `create_provider` | 476 | `entity_id=0` → backfill (Step 4) |
| `edit_provider` | 596 | standard |
| `override_booking_status` | 698 | standard |
| `upsert_config` | 765 | standard |
| `resolve_reconciliation_alert` | 903 | standard |
| `action_scrape_queue_item` | 1044 | standard |
| `create_vehicle_document` | 1157 | `entity_id=0` → backfill (Step 4) |
| `update_vehicle_document` | 1217 | standard |

Read each handler, apply the Step 2 transformation. Preserve the `action` / `entity_type` / `entity_id` / `note` expressions verbatim. Do not change the business work, pre-validation, or response.

- [ ] **Step 6: Run the full suite**

Run: `cd web_torque && python3 -m pytest -q`
Expected: PASS — every test green (56 passed: the 53 prior + 3 new from Task 1). No regression.

If a test fails, a transformation changed behaviour — compare the failing handler against its original shape and fix. Do not edit tests.

- [ ] **Step 7: Check the `AdminLog` import**

Run: `cd web_torque && grep -n "AdminLog" app/routers/admin_portal.py`
If `AdminLog` no longer appears anywhere except the import line, remove the now-unused `from app.models.admin import AdminLog` import. If it is still used (e.g. by a list/query endpoint), leave it.

- [ ] **Step 8: Commit**

```bash
cd web_torque && git add app/routers/admin_portal.py
git commit -m "refactor: route admin_portal mutations through admin_audit"
```

---

### Task 3: Migrate the `kyc.py` and `bookings.py` handlers

**Files:**
- Modify: `web_torque/app/routers/kyc.py`
- Modify: `web_torque/app/routers/bookings.py`

These 4 handlers use a slightly different *structure* (the `commit` sits after the `try` block, not inside it) but the behaviour is identical to Task 2's. The same transformation applies.

- [ ] **Step 1: Migrate the 3 `kyc.py` handlers**

The handlers `admin_flag_customer_kyc` (`AdminLog` near line 505), `admin_clear_driver_kyc` (near 563), and `admin_reject_driver_kyc` (near 603) each have this shape:

```python
    # BR-SEC-005: Log admin action before executing
    from app.models.admin import AdminLog

    log = AdminLog(
        admin_id=user.id, action="<ACTION>", entity_type="<ENTITY_TYPE>",
        entity_id=<ENTITY_ID>, note=<NOTE>, result="pending",
    )
    db.add(log)
    await db.flush()

    try:
        <WORK>
        log.result = "success"
    except Exception:
        log.result = "failed"
        await db.commit()
        raise

    await db.commit()
    return {"success": True}
```

Transform to:

```python
    async with admin_audit.admin_action(
        db,
        admin_id=user.id,
        action="<ACTION>",
        entity_type="<ENTITY_TYPE>",
        entity_id=<ENTITY_ID>,
        note=<NOTE>,
    ):
        <WORK>

    return {"success": True}
```

Notes:
- Delete the function-local `from app.models.admin import AdminLog` line in each of these 3 handlers.
- The old structure committed after the `try` on success and inside the `except` on failure — the context manager does exactly the same (commit on clean exit, commit on exception). Behaviour is identical.
- Copy `action` / `entity_type` / `entity_id` / `note` verbatim from each existing `AdminLog(...)`.
- Add `from app.services import admin_audit` to the `kyc.py` imports at the top of the file.
- None of these 3 needs the `as log` binding (no `entity_id` backfill) — omit it.

- [ ] **Step 2: Migrate the 1 `bookings.py` handler**

`admin_act_cancellation_request` in `web_torque/app/routers/bookings.py` (`AdminLog` near line 759). This handler has an `if body.action == "approve": ... else: # reject ...` body inside its `try`. Apply the same transformation: wrap the work in `async with admin_audit.admin_action(...)`, dropping the `log = AdminLog(...)` / `db.add` / `flush` / `log.result` / `except` / trailing `commit` scaffolding.

Important — this handler currently sets `log.result = "success"` at the end of BOTH the `approve` and `reject` branches. With the context manager those assignments are deleted (the manager sets `result` on exit). Keep everything else in both branches verbatim: the `cr.status = ...` updates, the `cancellation_service.cancel_with_refund(...)` call, the `cr.reviewed_by` / `reviewed_at` writes. The handler's `from app.models.admin import AdminLog` function-local import is deleted.

`bookings.py` already imports `from app.services import (..., cancellation_service, ...)` — add `admin_audit` to that same import group.

Resulting shape:

```python
    cr = await booking_repo.get_cancellation_request(db, booking_id)
    if cr is None:
        raise AppException(404, "NOT_FOUND", "No cancellation request found for this booking")
    if cr.status != "pending":
        raise AppException(409, "CONFLICT", f"Cancellation request already {cr.status}")

    now = datetime.now(timezone.utc)

    async with admin_audit.admin_action(
        db,
        admin_id=user.id,
        action=f"cancellation_request_{body.action}",
        entity_type="cancellation_request",
        entity_id=cr.id,
        note=body.note,
    ):
        if body.action == "approve":
            <approve-branch work, verbatim, minus the `log.result = "success"` line>
        else:  # reject
            <reject-branch work, verbatim, minus the `log.result = "success"` line>

    return CancellationRequestResponse.model_validate(cr)
```

Read the current handler (around lines 743–823) to copy the exact `action` / `entity_type` / `entity_id` / `note` values and both branch bodies. Note `admin_act_cancellation_request` currently builds `action=f"cancellation_request_{body.action}"` — preserve that f-string verbatim.

- [ ] **Step 3: Run the full suite**

Run: `cd web_torque && python3 -m pytest -q`
Expected: PASS — every test green (56 passed). The 8 cancellation characterization tests from the prior refactor cover `admin_act_cancellation_request` — they must still pass, proving this handler's behaviour is unchanged.

If a test fails, compare the handler against its original shape and fix. Do not edit tests.

- [ ] **Step 4: Commit**

```bash
cd web_torque && git add app/routers/kyc.py app/routers/bookings.py
git commit -m "refactor: route kyc and booking admin mutations through admin_audit"
```

---

## Definition of Done

- [ ] `app/services/admin_audit.py` exists with the `admin_action` context manager, covered by 3 unit tests
- [ ] All 16 admin handlers (12 in `admin_portal.py`, 3 in `kyc.py`, 1 in `bookings.py`) use `async with admin_audit.admin_action(...)` — the hand-rolled ritual appears nowhere else
- [ ] Behaviour unchanged — the full suite passes (56 tests), including the 8 cancellation characterization tests that exercise `admin_act_cancellation_request`
- [ ] `cd web_torque && pytest -q` runs green
- [ ] Architecture audit candidate #3 is resolved
