# MOD-026 Insight Precompute Job Plan

> **For agentic workers:** Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A scheduled job that precomputes proactive maintenance insights per vehicle into `maintenance_insights` — the maintenance *decision* coming from the deterministic rules engine and a cheap-tier model only *rendering* the recommendation/reason text. Idempotent; also re-runs for a vehicle on each new odometer reading.

**Architecture:** `evaluate_vehicle` (rules engine, #17/#18) decides every task's status — the model never computes a decision (ARCH-020/ARCH-021). A renderer turns each decided `TaskStatus` into customer-facing recommendation/reason prose; the renderer is an injected seam — a cheap-tier model in production (`model_router.resolve("cheap")`, ARCH-025), a deterministic template fallback when no model is configured. `insight_service.recompute_vehicle` wires engine → renderer → `maintenance_insights` rows, replacing a vehicle's rows wholesale (idempotent). A Celery beat job recomputes all vehicles on a schedule; a per-vehicle task fires from the odometer-reading endpoint.

**Tech Stack:** Python 3.12, SQLAlchemy 2.x async, Alembic, Celery, pytest-asyncio.

---

### Task 1: maintenance_insights table + model

**Files:**
- Create: `migrations/versions/015_mod026_maintenance_insights.py`
- Modify: `app/models/maintenance.py`, `app/models/__init__.py`

- [ ] **Step 1: Migration** (`revision="015"`, `down_revision="014"`) — create `maintenance_insights`: `id`, `vehicle_id` (FK vehicles, ondelete CASCADE, not null), `task_code`, `task_label`, `status`, `schedule_variant`, `recommendation` (Text), `reason` (Text), `interval_km`/`interval_months` (nullable int), `generated_at` (timestamptz default NOW()). CHECK `status IN ('due','due_soon','not_due','not_needed')`. UNIQUE `(vehicle_id, task_code)`. Index on `vehicle_id`.

- [ ] **Step 2:** `MaintenanceInsight` model in `app/models/maintenance.py`; register in `app/models/__init__.py`.

- [ ] **Step 3: Commit** — folded into Task 5.

---

### Task 2: Insight repository

**Files:**
- Create: `app/repositories/insight_repo.py`

- [ ] `replace_vehicle_insights(db, vehicle_id, rows)` — delete the vehicle's existing rows, insert the new set (idempotent replace). `list_for_vehicle(db, vehicle_id)`.

---

### Task 3: Renderer + service

**Files:**
- Create: `app/maintenance/insight_renderer.py`, `app/maintenance/insight_service.py`

- [ ] **`insight_renderer.py`** — `InsightText` dataclass (`recommendation`, `reason`); `template_render(task, vehicle_label)` deterministic per-status prose (a `not_needed` task carries the expert rule's `reason` straight through); async `render_insights(tasks, vehicle_label)` — cheap-tier model when `ANTHROPIC_API_KEY` is set, template fallback otherwise and on any model error (AI features never hard-fail).

- [ ] **`insight_service.py`** — `recompute_vehicle(vehicle_id, db, *, render=render_insights, as_of=None) -> int`: call `evaluate_vehicle`, render each task, write rows via `insight_repo.replace_vehicle_insights`. `render` injected for tests. A vehicle with no schedule yields zero rows (and clears stale rows) — graceful.

---

### Task 4: Celery job + odometer trigger + schedule

**Files:**
- Create: `app/jobs/maintenance_jobs.py`
- Modify: `app/jobs/celery_app.py`, `app/routers/bookings.py`

- [ ] **`maintenance_jobs.py`** — `precompute_maintenance_insights` (scheduled, all vehicles) and `regenerate_vehicle_insights(vehicle_id)` (triggered, one vehicle). Both run an async core via a fresh event loop (mirrors `agent_jobs.summarise_session`), each `recompute_vehicle` then one `db.commit()`.

- [ ] **`celery_app.py`** — beat entry: `precompute_maintenance_insights` daily at `crontab(minute=30, hour=22)` (≈04:00 IST).

- [ ] **`bookings.py`** — after the odometer-reading endpoint commits, lazy-import and `regenerate_vehicle_insights.delay(booking.vehicle_id)`.

---

### Task 5: Tests + verification

**Files:**
- Test: `tests/test_insight_precompute.py`

- [ ] **Step 1: Write tests** (see code below).
- [ ] **Step 2: Run** `python3 -m pytest tests/test_insight_precompute.py -q` — expect PASS.
- [ ] **Step 3: Run** `python3 -m pytest -q` — full suite PASS.
- [ ] **Step 4: Commit** — `feat: precompute proactive maintenance insights (MOD-026, #20)`.

#### `tests/test_insight_precompute.py`

Covers: `template_render` per status; `recompute_vehicle` writes per-task rows with engine-decided status; idempotent re-run (no duplication); decision comes from the engine (a `due` vehicle → `due` row); a `not_needed` expert rule flows its reason into the insight; no-schedule vehicle → zero rows + stale rows cleared; injected renderer seam; the odometer endpoint enqueues `regenerate_vehicle_insights`.

---

## Self-Review

- **AC coverage:** job writes per-vehicle insights to `maintenance_insights` ✓; decision from rules engine, model only renders text — `evaluate_vehicle` decides, renderer only formats a decided `TaskStatus` ✓; idempotent — `replace_vehicle_insights` deletes then inserts ✓; new odometer reading triggers regeneration — `.delay` from the odometer endpoint ✓.
- **Out of scope:** the customer-facing companion endpoint that reads `maintenance_insights` → issue #21.
- **Type consistency:** `MaintenanceInsight`, `InsightText`, `template_render`, `render_insights`, `recompute_vehicle`, `replace_vehicle_insights`, `regenerate_vehicle_insights` used identically across tasks.
