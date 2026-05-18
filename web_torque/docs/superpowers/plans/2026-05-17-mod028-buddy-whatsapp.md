# MOD-028 Buddy over WhatsApp + Monthly Schedule Plan

> **For agentic workers:** Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Wire the buddy conversation engine (#23) to the WhatsApp channel (#22) — a pre-approved template opener, the free-form conversation inside the 24-hour window — and schedule the check-in monthly per opted-in customer.

**Architecture:** A new `buddy_conversations` table persists the engine's `BuddyState` per customer, with a **partial unique index** (`customer_id WHERE status = 'open'`) — one open buddy conversation per customer at the database level (AC4). The monthly Celery job sends each opted-in customer the **opener as an approved template** (the proactive window is closed). When the customer replies, the WhatsApp inbound webhook opens the 24-hour window and `buddy_service.advance` runs the engine's `step`, sending each turn **free-form inside the now-open window**. On completion the gathered data is persisted via `persist_buddy_data` and the conversation is marked `completed`.

**Tech Stack:** Python 3.12, SQLAlchemy 2.x async, Alembic, Celery, FastAPI, pytest-asyncio.

---

### Task 1: buddy_conversations table + model + config

**Files:**
- Create: `migrations/versions/017_mod028_buddy_conversations.py`, `app/models/buddy.py`
- Modify: `app/models/__init__.py`, `app/config.py`

- [ ] **Migration** (`revision="017"`, `down_revision="016"`): `buddy_conversations` — `id`, `customer_id` (FK users CASCADE), `vehicle_id` (FK vehicles CASCADE), `status` (default `open`), `state` (JSONB), `started_at`, `completed_at` (nullable). CHECK `status IN ('open','completed')`. **Partial unique index** on `customer_id` `WHERE status = 'open'`.
- [ ] **`BuddyConversation` model** mirroring it; register in `app/models/__init__.py`.
- [ ] **`config.py`** — `WHATSAPP_BUDDY_TEMPLATE = "buddy_checkin"`.

---

### Task 2: Repository + service

**Files:**
- Create: `app/repositories/buddy_repo.py`, `app/services/buddy_service.py`

- [ ] **`buddy_repo.py`** — `get_open_for_customer(db, customer_id)`.
- [ ] **`buddy_service.py`** — `_state_to_dict`/`_state_from_dict` (BuddyState ⇄ JSON); `start_checkin(db, customer_id, vehicle_id)` — returns a new open `BuddyConversation`, or `None` if one is already open (AC4); `advance(db, customer_id, message_text, *, send=whatsapp_service.send_to_customer)` — loads the open conversation, runs the engine `step`, persists state, on completion calls `persist_buddy_data` and marks `completed`, and sends the bot's turn over WhatsApp.

---

### Task 3: Monthly job + inbound webhook wiring

**Files:**
- Create: `app/jobs/buddy_jobs.py`
- Modify: `app/jobs/celery_app.py`, `app/routers/webhooks.py`

- [ ] **`buddy_jobs.py`** — `run_checkins(db, *, send_template=whatsapp.send_template)`: for every opted-in WhatsApp conversation whose customer has a vehicle and no open buddy conversation, `start_checkin` then send the opener template. `run_monthly_buddy_checkins` Celery task wraps it over a fresh session.
- [ ] **`celery_app.py`** — beat entry: monthly, `crontab(minute=0, hour=4, day_of_month=1)` (1st of month, 09:30 IST).
- [ ] **`webhooks.py`** — extend `whatsapp_inbound`: after `record_inbound` opens the window, look up the customer by `wa_phone` and call `buddy_service.advance` with the message text — driving the conversation free-form inside the window.

---

### Task 4: Tests + verification

**Files:**
- Test: `tests/test_buddy_whatsapp.py`

- [ ] Covers: `start_checkin` creates an open conversation; a second `start_checkin` returns `None` (one-open guard); `advance` progresses the engine and on completion marks `completed` + persists data; `run_checkins` starts a check-in for an opted-in customer with a vehicle and skips a non-opted-in one and sends the opener as a template; the inbound webhook advances an open buddy conversation.
- [ ] **Run** `python3 -m pytest -q` — full suite PASS.
- [ ] **Commit** — `feat: buddy over WhatsApp + monthly check-in schedule (MOD-028, #24)`.

---

## Self-Review

- **AC coverage:** monthly opener sent as an approved template — `run_checkins` → `whatsapp.send_template` (AC1) ✓; the conversation runs over WhatsApp inside the 24-hour window — webhook `record_inbound` opens the window, `advance` sends free-form via `send_to_customer` (AC2) ✓; a scheduled job runs the check-in monthly per opted-in customer (AC3) ✓; one open buddy conversation per customer — partial unique index + `start_checkin` guard (AC4) ✓.
- **Out of scope:** the buddy never sends free-form proactively — the opener is always a template; the conversation only continues once the customer replies.
- **Type consistency:** `BuddyConversation`, `get_open_for_customer`, `start_checkin`, `advance`, `run_checkins`, `WHATSAPP_BUDDY_TEMPLATE` used identically across tasks.
