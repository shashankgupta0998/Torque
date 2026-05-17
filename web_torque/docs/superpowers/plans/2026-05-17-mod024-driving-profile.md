# MOD-024 — Driving Profile at Vehicle Registration — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let a customer set a minimal driving profile — primary terrain and monthly-km band — when adding a vehicle, persist it, make it editable, and show it in the customer portal.

**Architecture:** Per SPECS §19.2 and BR-USAGE-001, a minimal driving profile (`terrain_profile` + `monthly_km_band`) is collected in the Add-Vehicle flow. A new `vehicle_usage` table holds one row per vehicle (`vehicle_id` PK/FK). `POST /customers/me/vehicles` gains two **required** profile fields — a request without them is rejected `422` (AC-USAGE-001) — and creates the `VehicleUsage` row alongside the `Vehicle`. `POST /customers/me/vehicles/{id}/usage` updates the profile later; `GET .../usage` reads it. The vehicle list/detail responses carry the profile so the frontend shows it. Frontend: the Add-Vehicle modal gains two dropdowns; the vehicle card shows the profile.

**API contract (authoritative — backend and frontend must match):**
- `POST /customers/me/vehicles` body: `{ registration_number: str, terrain_profile: str, monthly_km_band: str }` — all required.
- `terrain_profile` ∈ `city | highway | mixed | rough`; `monthly_km_band` ∈ `lt_500 | 500_1500 | 1500_3000 | gt_3000`.
- `GET /customers/me/vehicles` and `GET /customers/me/vehicles/{id}` responses gain `terrain_profile` and `monthly_km_band` (nullable strings).
- `POST /customers/me/vehicles/{id}/usage` body: `{ terrain_profile, monthly_km_band }`; `GET /customers/me/vehicles/{id}/usage` returns `{ vehicle_id, terrain_profile, monthly_km_band, profile_source, profile_updated_at }`.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy async, Alembic, pytest; React + TypeScript + react-hook-form (frontend).

**Covers:** GitHub issue #10 (MOD-024: Driving profile at vehicle registration).

**Scope note:** Only the registration-time minimal profile. `trip_pattern` / `use_type` (the richer profile gathered later by the buddy agent) and odometer capture (#11) are out of scope — those `vehicle_usage` columns exist but are left nullable/unused here.

---

### Task 1: The `vehicle_usage` table — model + migration

**Files:**
- Create: `web_torque/app/models/vehicle_usage.py`
- Modify: `web_torque/app/models/__init__.py`
- Create: `web_torque/migrations/versions/007_mod024_vehicle_usage.py`

- [ ] **Step 1: Create the `VehicleUsage` model**

Create `web_torque/app/models/vehicle_usage.py`:

```python
"""Vehicle usage models — MOD-024 (SPECS §19.2).

VehicleUsage: one row per vehicle — the driving profile. The minimal profile
(terrain_profile + monthly_km_band) is set at registration; trip_pattern and
use_type are enriched later by the buddy agent (MOD-028).
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import CheckConstraint, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

_TERRAIN = ("city", "highway", "mixed", "rough")
_KM_BAND = ("lt_500", "500_1500", "1500_3000", "gt_3000")
_SOURCE = ("registration", "buddy_agent")


class VehicleUsage(Base):
    """One row per vehicle — the driving profile (SPECS §19.2, BR-USAGE-001)."""

    __tablename__ = "vehicle_usage"

    vehicle_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("vehicles.id", ondelete="CASCADE"),
        primary_key=True,
    )
    terrain_profile: Mapped[str] = mapped_column(String(20), nullable=False)
    monthly_km_band: Mapped[str] = mapped_column(String(20), nullable=False)
    trip_pattern: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    use_type: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    profile_source: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="registration"
    )
    profile_updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        CheckConstraint(
            f"terrain_profile IN {_TERRAIN}", name="ck_vehicle_usage_terrain"
        ),
        CheckConstraint(
            f"monthly_km_band IN {_KM_BAND}", name="ck_vehicle_usage_km_band"
        ),
        CheckConstraint(
            f"profile_source IN {_SOURCE}", name="ck_vehicle_usage_source"
        ),
    )
```

- [ ] **Step 2: Register the model**

In `web_torque/app/models/__init__.py`, in the `v1.2 AI Platform` section (after the `CustomerContext` import), add:

```python
from app.models.vehicle_usage import VehicleUsage  # noqa: F401
```

- [ ] **Step 3: Create the migration**

Create `web_torque/migrations/versions/007_mod024_vehicle_usage.py`:

```python
"""007 — MOD-024 vehicle_usage table (SPECS §19.2).

One row per vehicle: the driving profile.

Revision ID: 007
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import TIMESTAMP

revision = "007"
down_revision = "006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "vehicle_usage",
        sa.Column(
            "vehicle_id",
            sa.Integer,
            sa.ForeignKey("vehicles.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("terrain_profile", sa.String(20), nullable=False),
        sa.Column("monthly_km_band", sa.String(20), nullable=False),
        sa.Column("trip_pattern", sa.String(50), nullable=True),
        sa.Column("use_type", sa.String(50), nullable=True),
        sa.Column(
            "profile_source",
            sa.String(20),
            nullable=False,
            server_default="registration",
        ),
        sa.Column(
            "profile_updated_at",
            TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "terrain_profile IN ('city','highway','mixed','rough')",
            name="ck_vehicle_usage_terrain",
        ),
        sa.CheckConstraint(
            "monthly_km_band IN ('lt_500','500_1500','1500_3000','gt_3000')",
            name="ck_vehicle_usage_km_band",
        ),
        sa.CheckConstraint(
            "profile_source IN ('registration','buddy_agent')",
            name="ck_vehicle_usage_source",
        ),
    )


def downgrade() -> None:
    op.drop_table("vehicle_usage")
```

- [ ] **Step 4: Verify**

Run:
```
cd web_torque && python3 -c "from app.models import VehicleUsage; print(VehicleUsage.__tablename__)"
cd web_torque && python3 -c "import ast; ast.parse(open('migrations/versions/007_mod024_vehicle_usage.py').read()); print('migration OK')"
cd web_torque && python3 -m pytest -q
```
Expected: prints `vehicle_usage`, `migration OK`, then the full suite passes (94, unchanged).

- [ ] **Step 5: Commit**

```bash
cd web_torque && git add app/models/vehicle_usage.py app/models/__init__.py migrations/versions/007_mod024_vehicle_usage.py
git commit -m "feat: add vehicle_usage table (MOD-024)"
```

---

### Task 2: Backend — driving-profile capture + usage endpoints

**Files:**
- Modify: `web_torque/app/routers/customers.py`
- Modify: `web_torque/app/schemas/customer.py` (the `VehicleListResponse` model)
- Create: `web_torque/tests/test_vehicle_usage.py`

- [ ] **Step 1: Add the profile fields to `VehicleListResponse`**

In `web_torque/app/schemas/customer.py`, find the `VehicleListResponse` model and add two optional fields (place them after `vehicle_type`):

```python
    terrain_profile: str | None = None
    monthly_km_band: str | None = None
```

- [ ] **Step 2: Update `AddVehicleDTO` and `add_vehicle` in `customers.py`**

Replace the `AddVehicleDTO` class with:

```python
class AddVehicleDTO(BaseModel):
    """Request for POST /customers/me/vehicles — add a vehicle manually.

    BR-USAGE-001: a minimal driving profile is mandatory at registration —
    a request without terrain_profile + monthly_km_band is rejected 422.
    """

    registration_number: str = Field(..., min_length=4, max_length=20)
    terrain_profile: Literal["city", "highway", "mixed", "rough"]
    monthly_km_band: Literal["lt_500", "500_1500", "1500_3000", "gt_3000"]
```

Ensure `Literal` is imported in `customers.py` (`from typing import Literal` — add it if absent).

In `add_vehicle`, after `await db.flush()` (which assigns `vehicle.id`) and BEFORE `await db.commit()`, create the usage row:

```python
    db.add(
        VehicleUsage(
            vehicle_id=vehicle.id,
            terrain_profile=body.terrain_profile,
            monthly_km_band=body.monthly_km_band,
            profile_source="registration",
        )
    )
```

Add `from app.models.vehicle_usage import VehicleUsage` to the imports. Then include the profile in the returned `VehicleListResponse`:

```python
        terrain_profile=body.terrain_profile,
        monthly_km_band=body.monthly_km_band,
```

- [ ] **Step 3: Include the profile in the list/detail responses**

In `list_vehicles` and `get_vehicle`, the `VehicleListResponse` is built per vehicle. For each vehicle, load its usage row and include the profile. Use `await db.get(VehicleUsage, v.id)` per vehicle; if `None`, pass `None` for both fields. Example for `list_vehicles`:

```python
    vehicles = await vehicle_repo.get_customer_vehicles(db, user.id)
    result = []
    for v in vehicles:
        usage = await db.get(VehicleUsage, v.id)
        result.append(
            VehicleListResponse(
                id=v.id,
                customer_id=v.customer_id,
                registration_number=v.registration_number,
                make=v.make,
                model=v.model_name,
                year=v.year,
                fuel_type=v.fuel_type or "petrol",
                vehicle_type=v.vehicle_type or "car",
                verification_source=v.verification_source,
                verification_status=v.verification_status,
                rc_expiry_date=v.rc_expiry_date,
                status=v.status,
                created_at=v.created_at,
                terrain_profile=usage.terrain_profile if usage else None,
                monthly_km_band=usage.monthly_km_band if usage else None,
            )
        )
    return result
```

Apply the equivalent change to `get_vehicle` (single vehicle).

- [ ] **Step 4: Add the two usage endpoints**

Add to `customers.py` (after the vehicle endpoints). The DTOs and handlers:

```python
class VehicleUsageDTO(BaseModel):
    """Request for POST /customers/me/vehicles/{id}/usage."""

    terrain_profile: Literal["city", "highway", "mixed", "rough"]
    monthly_km_band: Literal["lt_500", "500_1500", "1500_3000", "gt_3000"]


class VehicleUsageResponse(BaseModel):
    """Driving profile for a vehicle."""

    vehicle_id: int
    terrain_profile: str
    monthly_km_band: str
    profile_source: str
    profile_updated_at: datetime


async def _owned_vehicle_or_404(vehicle_id: int, user: User, db: AsyncSession) -> Vehicle:
    vehicle = await vehicle_repo.get_by_id(db, vehicle_id)
    if vehicle is None or vehicle.customer_id != user.id:
        raise AppException(404, "NOT_FOUND", "Vehicle not found")
    return vehicle


@router.post(
    "/customers/me/vehicles/{vehicle_id}/usage",
    response_model=VehicleUsageResponse,
)
async def set_vehicle_usage(
    vehicle_id: int,
    body: VehicleUsageDTO,
    user: User = Depends(require_kyc_verified),
    db: AsyncSession = Depends(get_db),
):
    """POST /customers/me/vehicles/{id}/usage — set/update the driving profile.

    BR-USAGE-001. Upserts the vehicle_usage row.
    """
    await _owned_vehicle_or_404(vehicle_id, user, db)

    usage = await db.get(VehicleUsage, vehicle_id)
    if usage is None:
        usage = VehicleUsage(
            vehicle_id=vehicle_id,
            terrain_profile=body.terrain_profile,
            monthly_km_band=body.monthly_km_band,
            profile_source="registration",
        )
        db.add(usage)
    else:
        usage.terrain_profile = body.terrain_profile
        usage.monthly_km_band = body.monthly_km_band
    await db.commit()
    await db.refresh(usage)

    return VehicleUsageResponse(
        vehicle_id=usage.vehicle_id,
        terrain_profile=usage.terrain_profile,
        monthly_km_band=usage.monthly_km_band,
        profile_source=usage.profile_source,
        profile_updated_at=usage.profile_updated_at,
    )


@router.get(
    "/customers/me/vehicles/{vehicle_id}/usage",
    response_model=VehicleUsageResponse,
)
async def get_vehicle_usage(
    vehicle_id: int,
    user: User = Depends(require_kyc_verified),
    db: AsyncSession = Depends(get_db),
):
    """GET /customers/me/vehicles/{id}/usage — read the driving profile."""
    await _owned_vehicle_or_404(vehicle_id, user, db)

    usage = await db.get(VehicleUsage, vehicle_id)
    if usage is None:
        raise AppException(404, "NOT_FOUND", "No driving profile for this vehicle")

    return VehicleUsageResponse(
        vehicle_id=usage.vehicle_id,
        terrain_profile=usage.terrain_profile,
        monthly_km_band=usage.monthly_km_band,
        profile_source=usage.profile_source,
        profile_updated_at=usage.profile_updated_at,
    )
```

Ensure `datetime` is imported in `customers.py` for `VehicleUsageResponse` (`from datetime import datetime` — add if absent).

- [ ] **Step 5: Write the backend tests**

Create `web_torque/tests/test_vehicle_usage.py`:

```python
"""Tests for the MOD-024 driving profile at vehicle registration (SPECS §19.2)."""
import pytest_asyncio

from app.dependencies.auth import require_kyc_verified
from app.main import app
from app.models.user import User


@pytest_asyncio.fixture
async def kyc_customer(db):
    user = User(
        name="Usage Cust", email="usagecust@test.com", phone="9520000001",
        password_hash="x", role="customer", status="active", kyc_status="verified",
    )
    db.add(user)
    await db.flush()
    return user


@pytest_asyncio.fixture
async def customer_client(client, kyc_customer):
    app.dependency_overrides[require_kyc_verified] = lambda: kyc_customer
    yield client
    app.dependency_overrides.pop(require_kyc_verified, None)


_VEHICLE = "/api/v1/customers/me/vehicles"


def _payload(reg="KA01AB1234"):
    return {
        "registration_number": reg,
        "terrain_profile": "city",
        "monthly_km_band": "500_1500",
    }


async def test_add_vehicle_with_profile_persists_usage(customer_client):
    resp = await customer_client.post(_VEHICLE, json=_payload())
    assert resp.status_code == 201
    body = resp.json()
    assert body["terrain_profile"] == "city"
    assert body["monthly_km_band"] == "500_1500"

    vid = body["id"]
    usage = await customer_client.get(f"{_VEHICLE}/{vid}/usage")
    assert usage.status_code == 200
    assert usage.json()["terrain_profile"] == "city"
    assert usage.json()["profile_source"] == "registration"


async def test_add_vehicle_without_profile_is_rejected_422(customer_client):
    # AC-USAGE-001: no driving profile → 422
    resp = await customer_client.post(
        _VEHICLE, json={"registration_number": "KA01AB9999"}
    )
    assert resp.status_code == 422


async def test_add_vehicle_with_invalid_terrain_is_rejected_422(customer_client):
    payload = _payload(reg="KA01AB8888")
    payload["terrain_profile"] = "moon"
    resp = await customer_client.post(_VEHICLE, json=payload)
    assert resp.status_code == 422


async def test_usage_profile_is_editable_later(customer_client):
    created = await customer_client.post(_VEHICLE, json=_payload(reg="KA02CD0001"))
    vid = created.json()["id"]

    updated = await customer_client.post(
        f"{_VEHICLE}/{vid}/usage",
        json={"terrain_profile": "rough", "monthly_km_band": "gt_3000"},
    )
    assert updated.status_code == 200
    assert updated.json()["terrain_profile"] == "rough"

    fetched = await customer_client.get(f"{_VEHICLE}/{vid}/usage")
    assert fetched.json()["terrain_profile"] == "rough"
    assert fetched.json()["monthly_km_band"] == "gt_3000"


async def test_vehicle_list_includes_the_profile(customer_client):
    await customer_client.post(_VEHICLE, json=_payload(reg="KA03EF0001"))

    listing = await customer_client.get(_VEHICLE)
    assert listing.status_code == 200
    rows = listing.json()
    assert len(rows) == 1
    assert rows[0]["terrain_profile"] == "city"
    assert rows[0]["monthly_km_band"] == "500_1500"
```

- [ ] **Step 6: Run the tests, then the full suite**

Run:
```
cd web_torque && python3 -m pytest tests/test_vehicle_usage.py -v
cd web_torque && python3 -m pytest -q
```
Expected: the 5 new tests pass; full suite green (99 passed: 94 + 5).

If a test fails, investigate — fix the app, not the test, unless the test setup is genuinely wrong. A likely thing to check: the `add_vehicle` handler must `db.add` the `VehicleUsage` after the vehicle's `id` exists (after `db.flush()`).

- [ ] **Step 7: Commit**

```bash
cd web_torque && git add app/routers/customers.py app/schemas/customer.py tests/test_vehicle_usage.py
git commit -m "feat: capture driving profile at vehicle registration (MOD-024)"
```

---

### Task 3: Frontend — Add-Vehicle profile fields + display

**Files:**
- Modify: `web_torque/frontend/src/services/customers.ts`
- Modify: `web_torque/frontend/src/portals/customer/pages/VehicleList.tsx`

- [ ] **Step 1: Update the API types in `customers.ts`**

In `web_torque/frontend/src/services/customers.ts`:

Add two type aliases near `VehicleType`:
```typescript
export type TerrainProfile = "city" | "highway" | "mixed" | "rough";
export type MonthlyKmBand = "lt_500" | "500_1500" | "1500_3000" | "gt_3000";
```

Add to the `Vehicle` interface (after `vehicle_type`):
```typescript
  terrain_profile: TerrainProfile | null;
  monthly_km_band: MonthlyKmBand | null;
```

Replace the `AddVehicleDTO` interface with:
```typescript
export interface AddVehicleDTO {
  registration_number: string;
  terrain_profile: TerrainProfile;
  monthly_km_band: MonthlyKmBand;
}
```

- [ ] **Step 2: Add the profile dropdowns to the Add-Vehicle form in `VehicleList.tsx`**

In `web_torque/frontend/src/portals/customer/pages/VehicleList.tsx`:

Add to the `AddVehicleForm` interface:
```typescript
  terrain_profile: string
  monthly_km_band: string
```

Add option lists near `FUEL_OPTIONS`:
```typescript
const TERRAIN_OPTIONS = [
  { value: 'city', label: 'Mostly city' },
  { value: 'highway', label: 'Mostly highway' },
  { value: 'mixed', label: 'Mixed city + highway' },
  { value: 'rough', label: 'Rough / unpaved roads' },
]

const KM_BAND_OPTIONS = [
  { value: 'lt_500', label: 'Under 500 km / month' },
  { value: '500_1500', label: '500–1,500 km / month' },
  { value: '1500_3000', label: '1,500–3,000 km / month' },
  { value: 'gt_3000', label: 'Over 3,000 km / month' },
]
```

Set sensible defaults in the `useForm` call:
```typescript
  const addForm = useForm<AddVehicleForm>({
    defaultValues: {
      fuel_type: 'petrol',
      vehicle_type: 'car',
      terrain_profile: 'mixed',
      monthly_km_band: '500_1500',
    },
  })
```

Update the `addMutation` to send the profile:
```typescript
  const addMutation = useMutation({
    mutationFn: (data: AddVehicleForm) =>
      addVehicle({
        registration_number: data.registration_number,
        terrain_profile: data.terrain_profile as AddVehicleDTO['terrain_profile'],
        monthly_km_band: data.monthly_km_band as AddVehicleDTO['monthly_km_band'],
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['vehicles'] })
      setShowAddModal(false)
      addForm.reset()
    },
  })
```

Import `AddVehicleDTO` as a type from `@/services/customers` (add it to the existing import line).

In the form JSX, after the Vehicle Type `<Select>`, add the two driving-profile dropdowns:
```tsx
          <Select
            label="Primary terrain"
            options={TERRAIN_OPTIONS}
            {...addForm.register('terrain_profile')}
          />
          <Select
            label="Monthly distance"
            options={KM_BAND_OPTIONS}
            {...addForm.register('monthly_km_band')}
          />
```

- [ ] **Step 3: Show the profile on the vehicle card**

In the vehicle card in `VehicleList.tsx`, after the fuel-type row, add a profile line. Map the raw enum to a friendly label using the option lists. Add a small helper above the component:

```tsx
const labelFor = (
  options: { value: string; label: string }[],
  value: string | null,
): string | null => options.find((o) => o.value === value)?.label ?? null
```

Then in the card, after the fuel `<div>`:
```tsx
              {vehicle.terrain_profile && (
                <div className="text-xs text-content-secondary">
                  {labelFor(TERRAIN_OPTIONS, vehicle.terrain_profile)}
                  {' · '}
                  {labelFor(KM_BAND_OPTIONS, vehicle.monthly_km_band)}
                </div>
              )}
```

- [ ] **Step 4: Verify the frontend**

Type-check / build the frontend:
```
cd web_torque/frontend && npm run build
```
Expected: the build succeeds with no TypeScript errors.

Then start the dev server and verify the Add-Vehicle flow in the browser preview: open the customer Vehicles page, click "Add Vehicle", confirm the two new dropdowns ("Primary terrain", "Monthly distance") render, add a vehicle, and confirm the new vehicle card shows the profile line. Capture a screenshot as proof. If the dev server / preview cannot be run in this environment, say so explicitly and fall back to a careful read-through of the changed JSX plus the successful `npm run build`.

- [ ] **Step 5: Commit**

```bash
cd web_torque && git add frontend/src/services/customers.ts frontend/src/portals/customer/pages/VehicleList.tsx
git commit -m "feat: capture + show driving profile in Add-Vehicle flow (MOD-024)"
```

---

## Definition of Done

- [ ] `vehicle_usage` table exists — `VehicleUsage` model + migration `007`
- [ ] Adding a vehicle captures `terrain_profile` + `monthly_km_band`; a request without them is rejected `422` (AC-USAGE-001)
- [ ] The profile persists to `vehicle_usage` and is editable via `POST /customers/me/vehicles/{id}/usage`
- [ ] The profile is returned on the vehicle list/detail and rendered on the vehicle card in the customer portal
- [ ] `cd web_torque && pytest -q` runs green; `cd web_torque/frontend && npm run build` succeeds
- [ ] GitHub issue #10 can be closed
