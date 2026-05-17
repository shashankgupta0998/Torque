# MOD-025 Expert Rule Overrides + not_needed Outcome Plan

> **For agentic workers:** Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let the `expert` role create / edit / retire versioned maintenance-rule overrides on top of the manufacturer baseline, with every action logged to `expert_curation_log`; the rules engine consumes those overrides and can return the anti-upsell `not_needed` status with a stated reason.

**Architecture:** A new `maintenance_rules` table stores expert overrides — each row is one immutable version of a logical rule keyed by `(vehicle_type, make, model, year, task_code)`. "Edit" supersedes the active row and inserts `version + 1`; "retire" marks it retired. Only `expert`-role endpoints write rules (`require_expert`, ARCH-027). The rules engine (#17) gains an `overrides` input: a matching rule either flips a task to `not_needed` (with `reason`) or replaces its service intervals — still pure deterministic code, no LLM (ARCH-020).

**Tech Stack:** Python 3.12, SQLAlchemy 2.x async, Alembic, FastAPI, Pydantic v2, pytest-asyncio.

---

### Task 1: maintenance_rules table + model

**Files:**
- Create: `migrations/versions/014_mod025_maintenance_rules.py`
- Modify: `app/models/maintenance.py`, `app/models/__init__.py`

- [ ] **Step 1: Migration** — `014_mod025_maintenance_rules.py` (`revision="014"`, `down_revision="013"`): create `maintenance_rules` with columns `id`, `vehicle_type`, `make`, `model`, `year` (nullable → Type B), `task_code`, `is_not_needed` (bool, default false), `override_interval_km`/`override_interval_months` (nullable int), `reason` (Text, NOT NULL), `version` (int, NOT NULL), `status` (default `active`), `created_by` (FK users, ondelete SET NULL, nullable), `created_at`. CHECK `vehicle_type IN ('car','two_wheeler')`, CHECK `status IN ('active','retired','superseded')`. Index `idx_maintenance_rules_lookup` on `(vehicle_type, make, model, status)`.

- [ ] **Step 2: `MaintenanceRule` model** in `app/models/maintenance.py` mirroring the migration.

- [ ] **Step 3: Register** `MaintenanceRule` in `app/models/__init__.py`.

- [ ] **Step 4: Commit** — `feat: add maintenance_rules table (MOD-025)`.

---

### Task 2: Repository + curation-log entity_type

**Files:**
- Create: `app/repositories/maintenance_rules_repo.py`
- Modify: `app/repositories/knowledge_repo.py`

- [ ] **Step 1:** Add an `entity_type: str = "knowledge_item"` parameter to `knowledge_repo.log_curation_action` so the same writer serves `maintenance_rule` audit rows. Existing callers unaffected.

- [ ] **Step 2:** `maintenance_rules_repo.py` — `list_active_for_vehicle`, `list_all`, `get_rule`, `get_active_for_scope`, `create_rule` (version 1), `supersede_and_create` (edit → old `superseded` + new active `version+1`), `retire_rule`.

- [ ] **Step 3: Commit** — `feat: add maintenance_rules repository (MOD-025)`.

---

### Task 3: Engine consumes overrides + not_needed

**Files:**
- Modify: `app/maintenance/rules_engine.py`
- Test: `tests/test_maintenance_rules.py` (engine portion)

- [ ] **Step 1:** Add `RuleOverride` dataclass (`is_not_needed`, `reason`, `interval_km`, `interval_months`); add `reason: str | None` to `TaskStatus`; `compute_statuses` gains `overrides: dict[str, RuleOverride] | None = None` — a not_needed override → status `not_needed` + `reason`; an interval override → replace the selected variant's km/month interval before banding. Add private `_resolve_overrides(rules, vehicle_year)` (Type A/B). `evaluate_vehicle` loads active rules and passes the resolved overrides.

- [ ] **Step 2:** Verify the 16 existing `test_rules_engine.py` tests still pass (default `overrides=None`).

- [ ] **Step 3: Commit** — folded into Task 4's commit.

---

### Task 4: Expert maintenance-rule endpoints + tests

**Files:**
- Modify: `app/routers/expert.py`
- Test: `tests/test_maintenance_rules.py`

- [ ] **Step 1:** Add to `expert.py`: `GET /expert/maintenance-rules` (list), `POST /expert/maintenance-rules` (create — 409 if an active rule already covers the scope), `PUT /expert/maintenance-rules/{id}` (edit → version), `POST /expert/maintenance-rules/{id}/retire`. Each write logs an `expert_curation_log` row (`rule_create`/`rule_edit`/`rule_retire`, `entity_type="maintenance_rule"`). DTO validation: a `not_needed` rule must not set intervals; an interval rule must set at least one. All gated by `require_expert` (ARCH-027).

- [ ] **Step 2:** `tests/test_maintenance_rules.py` — see test code below.

- [ ] **Step 3: Run** `python3 -m pytest tests/test_maintenance_rules.py tests/test_rules_engine.py -q` — expect PASS.

- [ ] **Step 4: Run** `python3 -m pytest -q` — full suite PASS.

- [ ] **Step 5: Commit** — `feat: expert maintenance-rule overrides + not_needed engine outcome (MOD-025, #18)`.

#### Test file (`tests/test_maintenance_rules.py`)

Covers: RBAC (only expert writes), versioning (edit → v2 + v1 superseded; retire), curation-log row per action, duplicate-scope 409, DTO validation, engine `not_needed` + reason, interval override, end-to-end `evaluate_vehicle` applying a rule.

---

## Self-Review

- **AC coverage:** create/edit/retire + versioned (Task 1 `version`/`status`, Task 2 `supersede_and_create`) ✓; only expert writes — `require_expert` (ARCH-027) ✓; every action → `expert_curation_log` row ✓; engine produces `not_needed` + populated `reason` ✓.
- **Out of scope:** expert-rules UI → deferred to a MOD-029/026 frontend issue; `maintenance_insights` precompute → MOD-026.
- **Type consistency:** `RuleOverride`, `MaintenanceRule`, `compute_statuses(overrides=…)`, `evaluate_vehicle`, repo function names used identically across tasks.
