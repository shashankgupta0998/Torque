# Phase 0 — KYC Tests — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Cover the customer KYC logic with automated tests — the pure helper functions and the Aadhaar callback processing, including the critical "full Aadhaar number is never stored" guarantee.

**Architecture:** `app/services/kyc_service.py` has pure helpers (`normalise_registration`, `map_vehicle_type`) and `process_aadhaar_callback(customer_id, aadhaar_data, request_id, db)` — the function the Surepass Aadhaar webhook delegates to. The callback masks the Aadhaar number (`XXXX-XXXX-{last4}`), creates a `CustomerKYC` row, is idempotent, and fails KYC on a duplicate Aadhaar. These are **characterization tests** of existing behavior; a failure means a real bug to investigate.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy async, pytest.

**Covers:** the KYC portion of GitHub issue #3 — which, with Plans 3 (auth) and 4 (booking SM + webhooks), completes issue #3.

**Scope note:** Plan 5 of the staged effort. The full RC-verification flow (`verify_vehicle_rc` — fuzzy matching, many branches) and the issue-#4 flows (quotes, cancellation, driver tasks, invoices) are later plans.

---

### Task 1: Pure helper function tests

**Files:**
- Create: `web_torque/tests/test_kyc_service.py`

`normalise_registration` uppercases and strips spaces/hyphens. `map_vehicle_type` maps an RTO class code to `(vehicle_type, is_unknown)` — known codes return `is_unknown=False`, unknown codes return `("car", True)`.

- [ ] **Step 1: Write the pure-function tests**

Create `web_torque/tests/test_kyc_service.py`:

```python
"""Characterization tests for KYC service logic (SPECS §6.2, §6.3)."""
from app.services import kyc_service


def test_normalise_registration_strips_spaces_and_hyphens():
    assert kyc_service.normalise_registration("KA 01 AB-1234") == "KA01AB1234"
    assert kyc_service.normalise_registration("  mh01ab1234  ") == "MH01AB1234"


def test_map_vehicle_type_known_codes():
    assert kyc_service.map_vehicle_type("LMV") == ("car", False)
    assert kyc_service.map_vehicle_type("MCWG") == ("two_wheeler", False)
    # case-insensitive + whitespace tolerant
    assert kyc_service.map_vehicle_type("  lmv ") == ("car", False)


def test_map_vehicle_type_unknown_code_defaults_to_car_flagged():
    vehicle_type, is_unknown = kyc_service.map_vehicle_type("ZZZ-UNKNOWN")
    assert vehicle_type == "car"
    assert is_unknown is True
```

- [ ] **Step 2: Run the tests**

Run: `cd web_torque && python3 -m pytest tests/test_kyc_service.py -v`
Expected: PASS — all 3 tests green.

If a test fails, investigate `app/services/kyc_service.py` — real bug vs. wrong assumption — and report. Do not paper over a failure.

- [ ] **Step 3: Commit**

```bash
cd web_torque && git add tests/test_kyc_service.py
git commit -m "test: cover KYC pure helper functions"
```

---

### Task 2: Aadhaar callback — KYC created, full number never stored

**Files:**
- Modify: `web_torque/tests/test_kyc_service.py`

`process_aadhaar_callback(customer_id, aadhaar_data, request_id, db)` creates a `CustomerKYC` row. Per ARCH-012 / BR-KYC-003 the full 12-digit Aadhaar number must NEVER be stored — only the masked form `XXXX-XXXX-{last4}`.

- [ ] **Step 1: Append the tests**

Append to `web_torque/tests/test_kyc_service.py`:

```python
from sqlalchemy import text

from app.models.user import User
from app.repositories import kyc_repo


async def _make_customer(db, email="kyccust@test.com"):
    user = User(
        name="KYC Customer", email=email, phone="9876500000",
        password_hash="x", role="customer", status="active", kyc_status="pending",
    )
    db.add(user)
    await db.flush()
    return user


_AADHAAR_DATA = {
    "aadhaar_number": "123412341234",
    "name": "Verified Customer Name",
    "date_of_birth": "1990-01-01",
    "gender": "M",
}


async def test_aadhaar_callback_creates_customer_kyc(db):
    customer = await _make_customer(db)

    await kyc_service.process_aadhaar_callback(
        customer_id=customer.id, aadhaar_data=_AADHAAR_DATA,
        request_id="req-1", db=db,
    )

    kyc = await kyc_repo.get_customer_kyc(db, customer.id)
    assert kyc is not None
    # masked form only — last 4 digits
    assert kyc.aadhaar_number_masked == "XXXX-XXXX-1234"


async def test_aadhaar_callback_never_stores_full_number(db):
    customer = await _make_customer(db, email="nofull@test.com")

    await kyc_service.process_aadhaar_callback(
        customer_id=customer.id, aadhaar_data=_AADHAAR_DATA,
        request_id="req-2", db=db,
    )

    # The full 12-digit number must not appear in ANY column of customer_kyc
    rows = (await db.execute(text("SELECT * FROM customer_kyc"))).fetchall()
    assert rows, "expected a customer_kyc row"
    for row in rows:
        for value in row:
            assert "123412341234" not in str(value), "full Aadhaar leaked into the DB"
```

- [ ] **Step 2: Run the tests**

Run: `cd web_torque && python3 -m pytest tests/test_kyc_service.py -v`
Expected: PASS — all 5 tests in the file green.

If a test fails, investigate. The masking happens in `process_aadhaar_callback`; `verified_name`/`date_of_birth` are `EncryptedString` columns (stored encrypted as `BYTEA`) — the full-number check iterates raw column values, which is correct. If a genuine bug, do NOT fix the app — report. If a wrong test assumption, correct minimally and explain. Never paper over a failure.

- [ ] **Step 3: Commit**

```bash
cd web_torque && git add tests/test_kyc_service.py
git commit -m "test: cover Aadhaar callback KYC creation + no full-number storage"
```

---

### Task 3: Aadhaar callback — idempotency and duplicate detection

**Files:**
- Modify: `web_torque/tests/test_kyc_service.py`

`process_aadhaar_callback` is idempotent (BR-KYC-011: if a `CustomerKYC` row already exists, it returns without creating a second). And per BR-KYC-005, a duplicate masked Aadhaar across accounts sets the second customer's `kyc_status` to `failed` rather than creating a KYC row.

- [ ] **Step 1: Append the tests**

Append to `web_torque/tests/test_kyc_service.py`:

```python
async def test_aadhaar_callback_is_idempotent(db):
    customer = await _make_customer(db, email="idem@test.com")

    # First call creates the KYC row
    await kyc_service.process_aadhaar_callback(
        customer_id=customer.id, aadhaar_data=_AADHAAR_DATA, request_id="r1", db=db
    )
    # Second call with the same customer must NOT create a duplicate
    await kyc_service.process_aadhaar_callback(
        customer_id=customer.id, aadhaar_data=_AADHAAR_DATA, request_id="r2", db=db
    )

    count = (await db.execute(
        text("SELECT COUNT(*) FROM customer_kyc WHERE customer_id = :cid"),
        {"cid": customer.id},
    )).scalar()
    assert count == 1


async def test_aadhaar_callback_duplicate_aadhaar_fails_kyc(db):
    first = await _make_customer(db, email="first@test.com")
    second = await _make_customer(db, email="second@test.com")

    # First customer verifies with this Aadhaar
    await kyc_service.process_aadhaar_callback(
        customer_id=first.id, aadhaar_data=_AADHAAR_DATA, request_id="r1", db=db
    )
    # Second customer presents the SAME Aadhaar number
    await kyc_service.process_aadhaar_callback(
        customer_id=second.id, aadhaar_data=_AADHAAR_DATA, request_id="r2", db=db
    )

    # Second customer must NOT get a KYC row; their kyc_status becomes 'failed'
    second_kyc = await kyc_repo.get_customer_kyc(db, second.id)
    assert second_kyc is None
    refreshed = await db.get(User, second.id)
    await db.refresh(refreshed)
    assert refreshed.kyc_status == "failed"
```

- [ ] **Step 2: Run the tests**

Run: `cd web_torque && python3 -m pytest tests/test_kyc_service.py -v`
Expected: PASS — all 7 tests in the file green.

If a test fails, investigate `process_aadhaar_callback` in `app/services/kyc_service.py` — real bug vs. wrong assumption — and report. Never paper over a failure.

- [ ] **Step 3: Run the full suite**

Run: `cd web_torque && python3 -m pytest -v`
Expected: PASS — every test green.

- [ ] **Step 4: Commit**

```bash
cd web_torque && git add tests/test_kyc_service.py
git commit -m "test: cover Aadhaar callback idempotency + duplicate detection"
```

---

## Definition of Done

- [ ] Pure helpers covered: `normalise_registration`, `map_vehicle_type` (known + unknown)
- [ ] Aadhaar callback covered: creates `CustomerKYC`, masks the number, full 12-digit number never stored
- [ ] Aadhaar callback covered: idempotent on repeat, duplicate Aadhaar fails KYC
- [ ] `cd web_torque && pytest -v` runs green (full suite)
- [ ] With Plans 3 + 4, GitHub issue #3 is satisfied and can be closed
