# MOD-026 Customer Maintenance Panel Plan

> **For agentic workers:** Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A customer-facing panel showing each vehicle's precomputed maintenance insights — with `not_needed` ("you don't need this work") items shown as first-class, equally prominent to `due` items — plus a scheduled email summary of key insights.

**Architecture:** The panel reads precomputed `maintenance_insights` rows (written by the #20 job) — a single indexed read, never a live computation (ARCH-021). One aggregated endpoint `GET /customers/me/maintenance` returns every owned vehicle with its insights nested. A weekly Celery digest composes per-customer summary emails of the *key* insights (`due`, `due_soon`, `not_needed`) and dispatches them via the existing `send_email_task`. The React panel renders `not_needed` cards with the same visual weight as `due` cards — the anti-upsell mission made visible.

**Tech Stack:** Python 3.12, FastAPI, Pydantic v2, Celery, React 18 + Vite + TypeScript + Tailwind, pytest-asyncio.

---

### Task 1: Insight repository — multi-vehicle read

**Files:**
- Modify: `app/repositories/insight_repo.py`

- [ ] Add `list_for_vehicles(db, vehicle_ids)` — every insight for a set of vehicles in one `IN` query, ordered by `(vehicle_id, task_code)`.

---

### Task 2: Customer maintenance-panel endpoint

**Files:**
- Modify: `app/routers/customers.py`

- [ ] Add `MaintenanceInsightItem` and `VehicleMaintenancePanel` Pydantic response models. Add `GET /customers/me/maintenance` (`require_kyc_verified`, ARCH-002): load the customer's vehicles via `vehicle_repo`, their insights via `insight_repo.list_for_vehicles`, group, return `list[VehicleMaintenancePanel]`. A pure read of precomputed rows — fast (AC3).

---

### Task 3: Email summary job + schedule

**Files:**
- Modify: `app/jobs/maintenance_jobs.py`, `app/jobs/celery_app.py`

- [ ] Add a pure `compose_summary(customer_name, panels)` — `panels` is a list of `(vehicle_label, insights)`; returns `(subject, body)` of the *key* insights (`due`/`due_soon`/`not_needed`), or `None` when there is nothing key to report. `not_needed` items are listed as reassurances ("you can skip"), `due` items as actions.
- [ ] Add the `email_maintenance_summaries` Celery task — for every customer with vehicles, gather insights, `compose_summary`, and enqueue `send_email_task.delay(email, subject, body)` when there is something to send.
- [ ] `celery_app.py` — beat entry: weekly, `crontab(minute=0, hour=3, day_of_week=1)` (Monday 08:30 IST).

---

### Task 4: Backend tests

**Files:**
- Test: `tests/test_maintenance_panel.py`

- [ ] Covers: the endpoint returns precomputed insights grouped per vehicle; only the caller's own vehicles; `not_needed` insights are present in the payload; `compose_summary` includes `due` and `not_needed` and returns `None` when only `not_due`; `email_maintenance_summaries` enqueues `send_email_task` for a customer with key insights.
- [ ] **Run** `python3 -m pytest -q` — full suite PASS.

---

### Task 5: Frontend maintenance panel

**Files:**
- Modify: `frontend/src/services/customers.ts`, `frontend/src/App.tsx`, `frontend/src/portals/customer/CustomerLayout.tsx`
- Create: `frontend/src/portals/customer/pages/MaintenancePanel.tsx`

- [ ] `customers.ts` — `MaintenanceInsight` + `VehicleMaintenance` types and `getMaintenancePanel()` calling `GET /customers/me/maintenance`.
- [ ] `MaintenancePanel.tsx` — React Query page: per vehicle, render an insight card per task. `due` and `not_needed` cards have **equal visual weight** (same size/border treatment, distinct colour + label only) — `not_needed` shown as a positive "You can skip this" card, never hidden or secondary (AC2). `<Skeleton>` while loading, `<EmptyState>` when a vehicle has no insights yet. Design-system imports only; semantic tokens; responsive grid.
- [ ] `App.tsx` — lazy route `vehicles/maintenance` → `MaintenancePanel`.
- [ ] `CustomerLayout.tsx` — add a `Maintenance` desktop nav link.
- [ ] **Run** `cd frontend && npm run build` — TypeScript compiles clean.

- [ ] **Commit** — `feat: customer maintenance panel + email summary (MOD-026, #21)`.

---

## Self-Review

- **AC coverage:** panel shows precomputed insights per vehicle — endpoint + page ✓; `not_needed` equal prominence — same-weight card treatment ✓; loads fast — pure precomputed read, no live compute ✓; key insights via email summary — weekly digest job ✓.
- **Out of scope:** mobile bottom-tab entry for the panel (desktop nav + URL only — bottom bar is already full at 5 tabs).
- **Verification limit:** the React panel follows design-system patterns and type-checks, but visual/responsive behaviour is not browser-verified in this environment — flag for the user's run.
