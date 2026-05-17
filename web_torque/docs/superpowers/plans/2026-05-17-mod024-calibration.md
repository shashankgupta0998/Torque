# MOD-024 — Odometer-Calibrated Distance Estimation — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Derive a vehicle's real monthly distance from its service-visit odometer readings, correct the self-reported km band when they disagree, and surface the correction to the customer.

**Architecture:** Per SPECS §19.2 and BR-USAGE-003, once ≥2 `service_visit` odometer readings exist for a vehicle, the *measured* monthly distance (km delta ÷ months elapsed between the earliest and latest reading) overrides the self-reported `monthly_km_band`. A new `usage_service` owns the calibration: `measured_monthly_km(readings)` and `band_for_km(km)` are pure functions; `calibrate_vehicle(vehicle_id, db)` loads the readings + the `vehicle_usage` row, and when the measured band differs from the stored band it updates `vehicle_usage.monthly_km_band` and writes a gentle `calibration_note`. Calibration runs automatically when a provider records an odometer reading (the `record_odometer` endpoint from #11). The customer sees the note via the existing `GET /customers/me/vehicles/{id}/usage` endpoint.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy async, Alembic, pytest.

**Covers:** GitHub issue #12 (MOD-024: Odometer-calibrated distance estimation). Blocked-by #10 and #11 — both merged.

**Scope note:** Backend only. Calibration uses the earliest and latest `service_visit` readings (the average rate over the whole observed span).

---

### Task 1: The `calibration_note` column

**Files:**
- Modify: `web_torque/app/models/vehicle_usage.py`
- Create: `web_torque/migrations/versions/009_mod024_calibration_note.py`

- [ ] **Step 1: Add the column to `VehicleUsage`**

In `web_torque/app/models/vehicle_usage.py`, in the `VehicleUsage` class, add a column after `use_type`:

```python
    calibration_note: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
```

- [ ] **Step 2: Create the migration**

Create `web_torque/migrations/versions/009_mod024_calibration_note.py`:

```python
"""009 — MOD-024 vehicle_usage.calibration_note column (SPECS §19.2, BR-USAGE-003).

Holds the gentle message shown to a customer when odometer calibration has
corrected their self-reported monthly-km estimate.

Revision ID: 009
"""
from alembic import op
import sqlalchemy as sa

revision = "009"
down_revision = "008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "vehicle_usage",
        sa.Column("calibration_note", sa.String(300), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("vehicle_usage", "calibration_note")
```

- [ ] **Step 3: Verify**

Run:
```
cd web_torque && python3 -c "from app.models import VehicleUsage; print('calibration_note' in VehicleUsage.__table__.columns)"
cd web_torque && python3 -c "import ast; ast.parse(open('migrations/versions/009_mod024_calibration_note.py').read()); print('migration OK')"
cd web_torque && python3 -m pytest -q
```
Expected: prints `True`, `migration OK`, full suite green (104, unchanged).

- [ ] **Step 4: Commit**

```bash
cd web_torque && git add app/models/vehicle_usage.py migrations/versions/009_mod024_calibration_note.py
git commit -m "feat: add vehicle_usage.calibration_note column (MOD-024)"
```

---

### Task 2: The `usage_service` calibration logic

**Files:**
- Modify: `web_torque/app/repositories/odometer_repo.py`
- Create: `web_torque/app/services/usage_service.py`
- Create: `web_torque/tests/test_usage_service.py`

- [ ] **Step 1: Add a reading-list helper to `odometer_repo`**

Append to `web_torque/app/repositories/odometer_repo.py`:

```python
async def list_service_visit_readings(
    db: AsyncSession, vehicle_id: int
) -> list[OdometerReading]:
    """All `service_visit` readings for a vehicle, oldest first."""
    result = await db.execute(
        select(OdometerReading)
        .where(
            OdometerReading.vehicle_id == vehicle_id,
            OdometerReading.source == "service_visit",
        )
        .order_by(OdometerReading.recorded_at.asc())
    )
    return list(result.scalars().all())
```

- [ ] **Step 2: Write the failing tests**

Create `web_torque/tests/test_usage_service.py`:

```python
"""Tests for MOD-024 odometer-calibrated distance estimation (SPECS §19.2)."""
from datetime import datetime, timedelta, timezone

import pytest_asyncio

from app.models.user import User
from app.models.vehicle import Vehicle
from app.models.vehicle_usage import OdometerReading, VehicleUsage
from app.services import usage_service


def test_band_for_km_maps_each_range():
    assert usage_service.band_for_km(200) == "lt_500"
    assert usage_service.band_for_km(900) == "500_1500"
    assert usage_service.band_for_km(2000) == "1500_3000"
    assert usage_service.band_for_km(5000) == "gt_3000"
    # band boundaries are lower-inclusive
    assert usage_service.band_for_km(500) == "500_1500"
    assert usage_service.band_for_km(3000) == "gt_3000"


def _reading(km, days_ago):
    now = datetime.now(timezone.utc)
    return OdometerReading(
        vehicle_id=1, reading_km=km, source="service_visit",
        recorded_at=now - timedelta(days=days_ago),
    )


def test_measured_monthly_km_needs_two_readings():
    assert usage_service.measured_monthly_km([]) is None
    assert usage_service.measured_monthly_km([_reading(10000, 0)]) is None


def test_measured_monthly_km_computes_the_delta_rate():
    # 3000 km over 60 days ≈ 1500 km / 30-day month
    readings = [_reading(10000, 60), _reading(13000, 0)]
    measured = usage_service.measured_monthly_km(readings)
    assert measured is not None
    assert 1400 < measured < 1600


def test_measured_monthly_km_ignores_non_service_visit_readings():
    now = datetime.now(timezone.utc)
    readings = [
        _reading(10000, 60),
        OdometerReading(
            vehicle_id=1, reading_km=99999, source="self_report",
            recorded_at=now,
        ),
        _reading(13000, 0),
    ]
    measured = usage_service.measured_monthly_km(readings)
    assert 1400 < measured < 1600


@pytest_asyncio.fixture
async def usage_vehicle(db):
    """A customer + vehicle + a registration-time vehicle_usage row."""
    customer = User(
        name="Calib Cust", email="calibcust@test.com", phone="9530000001",
        password_hash="x", role="customer", status="active", kyc_status="verified",
    )
    db.add(customer)
    await db.flush()
    vehicle = Vehicle(
        customer_id=customer.id, registration_number="KA09CALIB1",
        make="Maruti", model_name="Swift", year=2021, rc_owner_name="Calib Cust",
        verification_source="manual", verification_status="pending",
    )
    db.add(vehicle)
    await db.flush()
    db.add(
        VehicleUsage(
            vehicle_id=vehicle.id, terrain_profile="city",
            monthly_km_band="lt_500", profile_source="registration",
        )
    )
    await db.flush()
    return vehicle


async def test_calibrate_vehicle_no_correction_with_fewer_than_two_readings(
    db, usage_vehicle
):
    result = await usage_service.calibrate_vehicle(usage_vehicle.id, db)
    assert result.corrected is False
    # self-reported band is untouched
    usage = await db.get(VehicleUsage, usage_vehicle.id)
    assert usage.monthly_km_band == "lt_500"
    assert usage.calibration_note is None


async def test_calibrate_vehicle_corrects_band_and_writes_note(db, usage_vehicle):
    now = datetime.now(timezone.utc)
    # self-reported lt_500, but the odometer shows ~1500 km/month
    db.add_all([
        OdometerReading(
            vehicle_id=usage_vehicle.id, reading_km=10000, source="service_visit",
            recorded_at=now - timedelta(days=60),
        ),
        OdometerReading(
            vehicle_id=usage_vehicle.id, reading_km=13000, source="service_visit",
            recorded_at=now,
        ),
    ])
    await db.flush()

    result = await usage_service.calibrate_vehicle(usage_vehicle.id, db)

    assert result.corrected is True
    assert result.effective_band != "lt_500"
    assert result.message is not None

    usage = await db.get(VehicleUsage, usage_vehicle.id)
    assert usage.monthly_km_band == result.effective_band  # stored band overridden
    assert usage.calibration_note == result.message


async def test_calibrate_vehicle_no_correction_when_measured_band_matches(
    db, usage_vehicle
):
    # self-reported lt_500, and the odometer also shows < 500 km/month
    now = datetime.now(timezone.utc)
    db.add_all([
        OdometerReading(
            vehicle_id=usage_vehicle.id, reading_km=10000, source="service_visit",
            recorded_at=now - timedelta(days=60),
        ),
        OdometerReading(
            vehicle_id=usage_vehicle.id, reading_km=10300, source="service_visit",
            recorded_at=now,
        ),
    ])
    await db.flush()

    result = await usage_service.calibrate_vehicle(usage_vehicle.id, db)

    assert result.corrected is False
    usage = await db.get(VehicleUsage, usage_vehicle.id)
    assert usage.monthly_km_band == "lt_500"
    assert usage.calibration_note is None
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `cd web_torque && python3 -m pytest tests/test_usage_service.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.services.usage_service'`.

- [ ] **Step 4: Create `web_torque/app/services/usage_service.py`**

```python
"""Odometer-calibrated distance estimation (MOD-024, SPECS §19.2, BR-USAGE-003).

Once ≥2 service-visit odometer readings exist, the measured monthly distance
overrides the customer's self-reported monthly_km_band. The correction is
written to vehicle_usage and surfaced to the customer via a gentle note.
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.vehicle_usage import OdometerReading, VehicleUsage
from app.repositories import odometer_repo

# band name → upper bound (km/month); the last band is open-ended.
_BANDS: tuple[tuple[str, float], ...] = (
    ("lt_500", 500.0),
    ("500_1500", 1500.0),
    ("1500_3000", 3000.0),
    ("gt_3000", float("inf")),
)


@dataclass
class CalibrationResult:
    """Outcome of a calibration run."""

    corrected: bool
    effective_band: str
    measured_monthly_km: float | None
    message: str | None


def band_for_km(monthly_km: float) -> str:
    """Map a measured monthly-km figure to its band (lower-inclusive ranges)."""
    for name, upper in _BANDS:
        if monthly_km < upper:
            return name
    return "gt_3000"


def measured_monthly_km(readings: list[OdometerReading]) -> float | None:
    """Effective monthly distance from ≥2 service-visit readings, else None.

    Uses the earliest and latest `service_visit` readings: the km delta over
    the elapsed time, expressed per 30-day month.
    """
    service = sorted(
        (r for r in readings if r.source == "service_visit"),
        key=lambda r: r.recorded_at,
    )
    if len(service) < 2:
        return None
    first, last = service[0], service[-1]
    days = (last.recorded_at - first.recorded_at).total_seconds() / 86400.0
    if days <= 0:
        return None
    km_delta = last.reading_km - first.reading_km
    return km_delta / (days / 30.0)


async def calibrate_vehicle(vehicle_id: int, db: AsyncSession) -> CalibrationResult:
    """Recalibrate a vehicle's monthly-km band against its odometer readings.

    With ≥2 service-visit readings whose measured band differs from the stored
    band, the stored band is corrected and a gentle note is written. The caller
    commits.
    """
    usage = await db.get(VehicleUsage, vehicle_id)
    if usage is None:
        return CalibrationResult(False, "", None, None)

    readings = await odometer_repo.list_service_visit_readings(db, vehicle_id)
    measured = measured_monthly_km(readings)
    if measured is None:
        # fewer than 2 readings — the self-reported band stands
        return CalibrationResult(False, usage.monthly_km_band, None, None)

    measured_band = band_for_km(measured)
    if measured_band == usage.monthly_km_band:
        return CalibrationResult(False, measured_band, measured, None)

    # correction — override the stored band and inform the customer
    note = (
        f"We noticed this vehicle covers about {round(measured):,} km a month, "
        f"so we've updated your driving estimate from the value you entered."
    )
    usage.monthly_km_band = measured_band
    usage.calibration_note = note
    await db.flush()
    return CalibrationResult(True, measured_band, measured, note)
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `cd web_torque && python3 -m pytest tests/test_usage_service.py -v`
Expected: PASS — all 8 tests green.

If a test fails, fix the module, not the test.

- [ ] **Step 6: Commit**

```bash
cd web_torque && git add app/repositories/odometer_repo.py app/services/usage_service.py tests/test_usage_service.py
git commit -m "feat: add odometer-calibrated distance estimation (MOD-024)"
```

---

### Task 3: Wire calibration into the odometer endpoint + surface the note

**Files:**
- Modify: `web_torque/app/routers/bookings.py` (the `record_odometer` handler)
- Modify: `web_torque/app/routers/customers.py` (`VehicleUsageResponse` + the usage endpoints)
- Modify: `web_torque/tests/test_odometer.py`

- [ ] **Step 1: Run calibration when an odometer reading is recorded**

In `web_torque/app/routers/bookings.py`, in `record_odometer`, after `await odometer_repo.add_reading(...)` and BEFORE `await db.commit()`, add a calibration call:

```python
    # BR-USAGE-003: recalibrate the monthly-km estimate against the readings
    await usage_service.calibrate_vehicle(booking.vehicle_id, db)
```

Add `usage_service` to the `from app.services import (...)` group in `bookings.py` (keep it alphabetically tidy).

- [ ] **Step 2: Surface `calibration_note` in the usage endpoints**

In `web_torque/app/routers/customers.py`:

Add a field to the `VehicleUsageResponse` model:
```python
    calibration_note: str | None = None
```

In both `set_vehicle_usage` and `get_vehicle_usage`, the `VehicleUsageResponse(...)` is built from the `usage` row — add `calibration_note=usage.calibration_note` to each.

In `set_vehicle_usage` (the customer manually updating their profile), clear a stale note: when the customer re-sets their profile by hand, set `usage.calibration_note = None` before the response is built (both the create-new and the update-existing branches — for the new-row branch it is already `None`, so just add it to the update branch where `usage` already existed).

- [ ] **Step 3: Append the integration tests to `tests/test_odometer.py`**

Append to `web_torque/tests/test_odometer.py`:

```python
from datetime import datetime, timedelta, timezone

from app.models.vehicle_usage import OdometerReading, VehicleUsage


async def test_recording_a_reading_calibrates_the_monthly_km_band(
    as_owner, cancellation_graph, db
):
    # BR-USAGE-003: with a prior reading 60 days old, a new reading that implies
    # ~1500 km/month corrects a self-reported "lt_500" band.
    vehicle = cancellation_graph.vehicle
    db.add(
        VehicleUsage(
            vehicle_id=vehicle.id, terrain_profile="city",
            monthly_km_band="lt_500", profile_source="registration",
        )
    )
    db.add(
        OdometerReading(
            vehicle_id=vehicle.id, reading_km=10000, source="service_visit",
            recorded_at=datetime.now(timezone.utc) - timedelta(days=60),
        )
    )
    await db.flush()

    booking = await cancellation_graph.make_booking(status="confirmed")
    resp = await as_owner.post(
        _ODO.format(id=booking.id), json={"reading_km": 13000}
    )
    assert resp.status_code == 201

    usage = await db.get(VehicleUsage, vehicle.id)
    await db.refresh(usage)
    assert usage.monthly_km_band != "lt_500"          # band overridden
    assert usage.calibration_note is not None          # customer informed
```

Note: `cancellation_graph` builds one shared `vehicle`; every `make_booking()` uses it, so readings accumulate on that vehicle across the test.

- [ ] **Step 4: Run the tests, then the full suite**

Run:
```
cd web_torque && python3 -m pytest tests/test_odometer.py tests/test_usage_service.py -v
cd web_torque && python3 -m pytest -q
```
Expected: the odometer + usage_service tests pass; full suite green (113 passed: 104 + 8 usage_service + 1 new odometer).

- [ ] **Step 5: Commit**

```bash
cd web_torque && git add app/routers/bookings.py app/routers/customers.py tests/test_odometer.py
git commit -m "feat: calibrate monthly-km band on odometer capture (MOD-024)"
```

---

## Definition of Done

- [ ] With ≥2 service-visit readings, the effective monthly distance is the measured delta (`measured_monthly_km`)
- [ ] The measured band overrides the stored self-reported band when they differ
- [ ] The customer is informed via `vehicle_usage.calibration_note`, surfaced on `GET /customers/me/vehicles/{id}/usage`
- [ ] With fewer than 2 readings, the self-reported band is left untouched
- [ ] Calibration runs automatically when a provider records an odometer reading
- [ ] `cd web_torque && pytest -q` runs green (full suite)
- [ ] GitHub issue #12 can be closed; MOD-024 (Vehicle Usage Tracking) is complete
