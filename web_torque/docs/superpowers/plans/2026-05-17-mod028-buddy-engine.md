# MOD-028 Buddy Conversation Engine Plan

> **For agentic workers:** Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A bounded, goal-driven "car buddy" conversation engine — a fixed field checklist, a turn budget, and a warm persona — running on the cheap model tier with a cached persona prompt. Testable via a harness independent of WhatsApp. On completion it writes gathered data to `vehicle_usage` and `customer_context`.

**Architecture:** The engine is a deterministic state machine (`app/buddy/conversation.py`): it walks a fixed `CHECKLIST` of fields, asks one at a time, and **always ends within `MAX_TURNS`** — checklist complete or budget exhausted. The two model-facing operations — *extract a field value from a reply* and *compose the next warm question* — are **injected callables**, so the engine runs in tests with deterministic fakes and no WhatsApp, no LLM. The production callables (`app/buddy/llm.py`) use the cheap model tier (`model_router.resolve("cheap")`) with the persona as a cacheable prompt block, falling back to deterministic templates when no model is configured. On completion, `persist_buddy_data` writes the gathered fields to `vehicle_usage` (marked `profile_source = "buddy_agent"`) and `customer_context`.

**Tech Stack:** Python 3.12, SQLAlchemy 2.x async, pytest-asyncio.

---

### Task 1: Conversation engine

**Files:**
- Create: `app/buddy/__init__.py`, `app/buddy/conversation.py`

- [ ] `BuddyField` (name, target `vehicle_usage`/`customer_context`, `question_hint`, `allowed` values or None); `CHECKLIST` — `trip_pattern` + `use_type` (→ vehicle_usage), `recent_issue` (free text → customer_context); `MAX_TURNS = 8`; `BUDDY_PERSONA` (warm constant, prompt-cache friendly).
- [ ] `BuddyState` (gathered dict, turns, asked_field); `next_pending_field`; `is_complete`; async `step(state, customer_message, *, extract, compose) -> BuddyTurn` — records an answer to the previously-asked field, increments the turn counter, then either asks the next pending field or ends (all gathered, or `turns >= MAX_TURNS`).

---

### Task 2: Model-facing callables + persistence

**Files:**
- Create: `app/buddy/llm.py`, `app/buddy/persist.py`

- [ ] **`llm.py`** — async `extract(message, field)` and `compose(field, gathered)`: cheap-tier model when `ANTHROPIC_API_KEY` is set (persona as a cacheable block, `model_router.resolve("cheap")`); deterministic template fallback otherwise — `extract` matches `allowed` values or returns trimmed free text, `compose` returns the field's warm `question_hint`.
- [ ] **`persist.py`** — `persist_buddy_data(state, vehicle_id, customer_id, db)`: write `vehicle_usage` fields onto the `VehicleUsage` row (`profile_source = "buddy_agent"`), and `customer_context` fields via `context_service.upsert_facts`.

---

### Task 3: Tests + verification

**Files:**
- Test: `tests/test_buddy_conversation.py`

- [ ] Harness-driven tests (no WhatsApp, no LLM — deterministic injected `extract`/`compose`): a scripted conversation gathers every checklist field and ends; an uncooperative customer (extractor always returns None) still ends within `MAX_TURNS`; `is_complete` logic; `persist_buddy_data` writes `trip_pattern`/`use_type` to `vehicle_usage` with `profile_source = "buddy_agent"` and `recent_issue` to `customer_context`; template `extract` matches allowed values; template `compose` returns a question.
- [ ] **Run** `python3 -m pytest -q` — full suite PASS.
- [ ] **Commit** — `feat: bounded buddy conversation engine (MOD-028, #23)`.

---

## Self-Review

- **AC coverage:** gathers checklist fields and ends within the turn budget — `step` ends on completion or `turns >= MAX_TURNS` ✓; cheap model tier + cached persona — `model_router.resolve("cheap")`, persona constant as a cacheable block (ARCH-025) ✓; completed data written to `vehicle_usage`/`customer_context` — `persist_buddy_data` ✓; testable without a live WhatsApp connection — injected `extract`/`compose` seam, harness-driven tests ✓.
- **Out of scope:** the WhatsApp channel wiring (sending the buddy's turns over WhatsApp) — that composes this engine with the MOD-027 channel in a later issue; this slice is the channel-independent engine.
- **Type consistency:** `BuddyField`, `BuddyState`, `BuddyTurn`, `CHECKLIST`, `MAX_TURNS`, `step`, `is_complete`, `extract`/`compose`, `persist_buddy_data` used identically across tasks.
