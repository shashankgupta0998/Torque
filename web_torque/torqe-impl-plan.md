# Torqe — Initial Implementation Plan
> **Version:** 1.1 | **Date:** 2026-05-17 | **Based on:** Torqe PRD v2.1 + SPECS.md v2.2
> **Stack:** FastAPI (async) · SQLAlchemy 2.x · PostgreSQL 16 · Celery + Redis · Razorpay · Surepass · WhatsApp Cloud API
> **Changelog:** v1.0 → v1.1 — Added Areas 19–25 (v1.2 AI Maintenance Layer); v1.0 Areas 1–18 unchanged.

---

## Preamble: Guiding Principles

Before diving into each area, these rules apply **everywhere** without exception:

- All datetimes stored as `TIMESTAMPTZ` in UTC; displayed in IST (`Asia/Kolkata`) to users
- Every API error returns the Section 28.1 format: `{ "error": { "code": "...", "message": "...", "trace_id": "..." } }`
- All currency stored as `NUMERIC(12,2)` in the DB; displayed as `₹{amount:,.2f}`
- Full Aadhaar number is **never stored, never logged, never transmitted** after the Surepass callback
- Every write operation that affects booking state must emit a structured business event log (Section 27.1)
- RBAC enforced via FastAPI `Depends()` on every protected route — never in business logic

---

## Area 1: Customer Aadhaar KYC + Surepass/DigiLocker Flow

### Summary of Scope
Gate all customer functionality behind a one-time Aadhaar verification via Surepass DigiLocker API. Customer initiates → Surepass generates a DigiLocker consent URL → customer authenticates in DigiLocker → Surepass posts a callback to Torqe → Torqe stores masked Aadhaar + verified name, sets `kyc_status = verified`. Until verified, every API endpoint except `/auth/*` and `/kyc/*` returns `403 FORBIDDEN` for customers.

### Key Technical Choices
- **Surepass DigiLocker Aadhaar API** — no UIDAI empanelment needed; Surepass handles consent flow
- **Webhook callback pattern** — frontend polls `GET /kyc/status` after opening consent URL; backend updated by Surepass `POST /webhooks/surepass/aadhaar`
- **Webhook HMAC verification** — validate `X-Surepass-Signature` header on every callback before processing
- **Idempotent callback** — check `CustomerKYC` existence before writing; if already `verified`, return 200 and skip
- **AES-256 encryption** at application layer for `verified_name`, `date_of_birth` stored in `CustomerKYC`
- **KYC middleware** — FastAPI dependency `require_kyc_verified()` injected on all customer routes except auth and KYC initiation
- **Redis rate limiting** — 3 requests/user/hour on `POST /kyc/aadhaar/initiate` (Surepass charges per call)
- **`flagged` state** for admin fraud investigations — blocks customer access without exposing reason

### DB Changes Needed
```sql
-- Users table: add kyc_status column
ALTER TABLE users ADD COLUMN kyc_status VARCHAR(20)
  CHECK (kyc_status IN ('pending','verified','failed','flagged'))
  DEFAULT 'pending';
-- Only relevant for role = 'customer'; NULL for all other roles

-- New table
CREATE TABLE customer_kyc (
  id              SERIAL PRIMARY KEY,
  customer_id     INT UNIQUE NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
  aadhaar_number_masked  VARCHAR(20) NOT NULL,   -- e.g. "XXXX-XXXX-1234"
  verified_name   BYTEA NOT NULL,                -- AES-256 encrypted
  date_of_birth   BYTEA NOT NULL,                -- AES-256 encrypted
  gender          VARCHAR(10),
  verified_at     TIMESTAMPTZ NOT NULL,
  surepass_request_id VARCHAR(100),              -- for support/audit
  created_at      TIMESTAMPTZ DEFAULT NOW()
);

CREATE UNIQUE INDEX idx_customer_kyc_customer ON customer_kyc(customer_id);
CREATE INDEX idx_customer_kyc_masked ON customer_kyc(aadhaar_number_masked);
```

### Main API Endpoints
| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `POST` | `/kyc/aadhaar/initiate` | Customer (any kyc_status) | Call Surepass, return `{ consent_url, session_id }` |
| `GET` | `/kyc/status` | Customer | Return `{ kyc_status, verified_at }` — used for frontend polling |
| `POST` | `/webhooks/surepass/aadhaar` | Internal (HMAC) | Surepass callback — write CustomerKYC, update Users.kyc_status |
| `GET` | `/admin/customers/{id}/kyc` | Admin | View KYC status + surepass_request_id (no raw name/DOB) |
| `POST` | `/admin/customers/{id}/kyc/flag` | Admin | Set kyc_status = flagged / unflagged |

### Critical Edge Cases
| Scenario | Handling |
|----------|----------|
| Customer closes DigiLocker tab without completing | kyc_status stays `pending`; retry prompt on next login; no charge to Surepass |
| Surepass sends callback twice (duplicate) | Check `CustomerKYC` exists → return 200, skip write |
| Same Aadhaar on second account | Query `customer_kyc.aadhaar_number_masked` on callback; if found, return error, set kyc_status = `failed`, notify customer |
| Surepass API timeout (>10s) | Return 503 to customer; set kyc_status = `failed`; customer retries |
| Admin flags KYC mid-session | Access token still valid until expiry (15 min); `require_kyc_verified()` checks DB on every request, so effective lockout within 15 min |
| Customer tries any protected endpoint before KYC | `require_kyc_verified()` dependency returns `403 FORBIDDEN: KYC_REQUIRED` |

### Resolved Decisions (Surepass)
- **Aadhaar name format:** Single full-name string (e.g. `"Rahul Kumar"`). Used directly in name matching. If Surepass later returns split fields, concatenate `first_name + " " + last_name` before matching — one-line change.
- **Callback pattern:** Async webhook. Surepass POSTs to `/webhooks/surepass/aadhaar` on completion. Frontend polls `GET /kyc/status` every 5 seconds, 3-minute timeout. On timeout: show retry prompt, `kyc_status` stays `pending`.
- **`surepass_request_id`:** Stored for support audit. Revisit format once Surepass docs available.

---

## Area 2: Vehicle RC Verification + ≥90% Name Match

### Summary of Scope
After Aadhaar KYC, customers add vehicles by registration number only. Torqe calls Surepass DigiLocker RC API → receives RC data → runs fuzzy name match (`CustomerKYC.verified_name` vs `rc_owner_name`) using token sort ratio. ≥90% match → vehicle created. Below threshold or RC not found → 422 hard block, no vehicle created.

### Key Technical Choices
- **`thefuzz` (python-Levenshtein)** for token sort ratio — handles "Rahul Kumar" vs "Kumar Rahul", handles common OCR/spelling variations
- **Synchronous Surepass RC API** — single HTTP call, response < 2s; no callback needed
- **All vehicle fields auto-populated** from RC response; manual entry disabled at API level (no such fields in request schema)
- **Registration number normalisation** before API call and DB storage: uppercase, strip spaces/hyphens → `KA01AB1234`
- **Platform-wide unique constraint on registration_number** — prevents same vehicle on two accounts
- **RC expiry check** — if `rc_expiry_date` in RC response is past current date → 422 UNPROCESSABLE: `RC_EXPIRED`

### DB Changes Needed
```sql
CREATE TABLE vehicles (
  id                    SERIAL PRIMARY KEY,
  customer_id           INT NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
  registration_number   VARCHAR(20) UNIQUE NOT NULL,
  make                  VARCHAR(100) NOT NULL,
  model                 VARCHAR(100) NOT NULL,
  year                  INT NOT NULL,
  fuel_type             VARCHAR(20) CHECK (fuel_type IN ('petrol','diesel','electric','cng')),
  vehicle_type          VARCHAR(20) CHECK (vehicle_type IN ('car','two_wheeler')),
  rc_owner_name         BYTEA NOT NULL,          -- AES-256 encrypted
  verification_source   VARCHAR(20) DEFAULT 'digilocker',
  verification_status   VARCHAR(20) DEFAULT 'verified',
  rc_expiry_date        DATE,
  status                VARCHAR(20) DEFAULT 'active' CHECK (status IN ('active','deleted')),
  created_at            TIMESTAMPTZ DEFAULT NOW()
);

CREATE UNIQUE INDEX idx_vehicles_reg_number ON vehicles(registration_number);
CREATE INDEX idx_vehicles_customer_status ON vehicles(customer_id, status);
```

### Main API Endpoints
| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `POST` | `/kyc/vehicle/verify` | Customer (kyc=verified) | `{ registration_number }` → call Surepass RC → name match → create vehicle |
| `GET` | `/customers/me/vehicles` | Customer | List own vehicles |
| `GET` | `/customers/me/vehicles/{id}` | Customer | Vehicle detail + service history |
| `DELETE` | `/customers/me/vehicles/{id}` | Customer | Soft delete (blocked if active booking) |

### Critical Edge Cases
| Scenario | Handling |
|----------|----------|
| RC not found in DigiLocker | 422 `RC_NOT_FOUND`: "Vehicle's RC could not be found in DigiLocker" |
| Owner name similarity 85% (below 90%) | 422 `RC_NAME_MISMATCH`: "Registered owner does not match your identity" |
| RC expired | 422 `RC_EXPIRED`: "Vehicle RC is expired or suspended" |
| Same registration on another account | 422 `VEHICLE_DUPLICATE`: "Vehicle already registered on another account" |
| Customer tries to delete vehicle with active booking | 409 `BOOKING_ACTIVE`: "Cannot remove a vehicle with an active booking" |
| Surepass RC API down | 503; no vehicle created; customer shown retry message |
| Names with initials (e.g. "R. Kumar" vs "Rahul Kumar") | Token sort ratio handles partial token match; if < 90%, hard block is intentional — customer contacts support |
| Rate limit hit (5/hour) | 429 `RATE_LIMITED`; log to Sentry (potential abuse) |

### Resolved Decisions (Surepass RC)
- **Vehicle class mapping:** Surepass returns RTO vehicle class codes. Build a mapping table:

```python
RTO_CLASS_MAP = {
    # Cars / 4-wheelers
    "LMV": "car",       # Light Motor Vehicle
    "LMV-NT": "car",    # LMV Non-Transport
    "MCWG": "car",      # Motor Car With Gear (sometimes used for cars)
    "HMV": "car",       # Heavy Motor Vehicle (edge case — log + flag)
    # Two-wheelers
    "MCWOG": "two_wheeler",  # Motorcycle Without Gear (scooter)
    "MCWG": "two_wheeler",   # Motorcycle With Gear
    "2WN": "two_wheeler",    # Two Wheeler Non-Transport
    "M/CYCLE": "two_wheeler",
}

def map_vehicle_type(rto_class: str) -> str:
    normalized = rto_class.upper().strip()
    if normalized in RTO_CLASS_MAP:
        return RTO_CLASS_MAP[normalized]
    # Unknown code: default to 'car', log alert for manual review
    log_alert(f"Unknown RTO class code: {rto_class}")
    return "car"  # safe default, admin can correct
```

Unknown codes are logged to `ReconciliationAlerts` for admin review. Customer sees vehicle added normally.
- **90% threshold:** Stored in `PlatformConfig` as `kyc_name_match_threshold` (default `90`). Tunable without a deploy.

---

## Area 3: Razorpay Payments, Idempotency, Webhooks, Refunds

### Summary of Scope
Two distinct payment events: (A) Booking Fee at booking creation (online only), (B) Repair cost post-`ready` (online or at-garage). Both use Razorpay Orders API. Webhook handler processes `payment.captured`, `payment.failed`, `refund.processed` events with strict idempotency. Refunds triggered async via Celery task.

### Key Technical Choices
- **Razorpay Orders API** — create order server-side, return `order_id` + `key_id` to frontend; frontend uses Razorpay.js to complete payment
- **Idempotency key format**: `{booking_id}:{event_type}:{YYYY-MM-DD}` (e.g., `123:booking_fee:2026-03-05`)
- **`PaymentEvents` table** as the idempotency store for webhooks — `gateway_event_id` (Razorpay `payment_id`) must be unique
- **HMAC-SHA256 webhook signature** verification using `razorpay-webhook-secret` before any processing
- **Refund as Celery task** — `refund_booking_fee.delay(booking_id)` — retry 5x with exponential backoff (30s, 60s, 120s, 240s, 480s) → dead-letter to `FailedJobs`
- **Booking creation is atomic** — Razorpay order ID stored on booking record; booking only moves to `pending` after `payment.captured` webhook, NOT after frontend redirect
- **Repair payment order** — new Razorpay order created when provider marks `ready`; separate from booking fee order

### DB Changes Needed
```sql
-- Add to bookings table
ALTER TABLE bookings
  ADD COLUMN booking_fee_razorpay_order_id VARCHAR(100),
  ADD COLUMN repair_cost_razorpay_order_id VARCHAR(100),
  ADD COLUMN version INT DEFAULT 1;           -- optimistic locking

CREATE TABLE payment_events (
  id                SERIAL PRIMARY KEY,
  gateway_event_id  VARCHAR(100) UNIQUE NOT NULL,  -- Razorpay payment_id
  event_type        VARCHAR(50) NOT NULL,
  booking_id        INT REFERENCES bookings(id),
  amount            NUMERIC(12,2) NOT NULL,
  status            VARCHAR(30) NOT NULL,
  processed_at      TIMESTAMPTZ DEFAULT NOW(),
  raw_payload       JSONB NOT NULL
);

CREATE UNIQUE INDEX idx_payment_events_gateway ON payment_events(gateway_event_id);
CREATE INDEX idx_payment_events_booking ON payment_events(booking_id);

CREATE TABLE reconciliation_alerts (
  id            SERIAL PRIMARY KEY,
  alert_type    VARCHAR(50) NOT NULL,
  booking_id    INT REFERENCES bookings(id),
  gateway_ref   VARCHAR(100),
  description   TEXT NOT NULL,
  status        VARCHAR(20) DEFAULT 'open' CHECK (status IN ('open','resolved')),
  created_at    TIMESTAMPTZ DEFAULT NOW()
);
```

### Main API Endpoints
| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `POST` | `/bookings` | Customer | Creates Razorpay order; returns `{ order_id, booking_draft_id, amount, currency }` |
| `POST` | `/webhooks/razorpay` | Internal (HMAC) | Processes payment.captured, payment.failed, refund.processed |
| `POST` | `/bookings/{id}/payment` | Customer | Creates repair cost Razorpay order (after status=ready) |
| `POST` | `/bookings/{id}/mark-paid-at-garage` | Ops Manager | Sets repair_payment_status=paid, moves booking to completed |
| `GET` | `/admin/reconciliation` | Admin | List open reconciliation alerts |
| `PUT` | `/admin/reconciliation/{id}/resolve` | Admin | Mark alert resolved with note |

### Webhook Processing Flow
```
POST /webhooks/razorpay
1. Verify HMAC(raw_body, webhook_secret) == X-Razorpay-Signature → else 400
2. Extract event: payment.captured / payment.failed / refund.processed
3. Extract payment_id (gateway_event_id)
4. SELECT FROM payment_events WHERE gateway_event_id = payment_id
   → If found: return 200 OK (idempotent, already processed)
   → If not found: proceed
5. BEGIN TRANSACTION
   a. INSERT INTO payment_events (...)
   b. Process event:
      - payment.captured + event=booking_fee → UPDATE bookings SET status='pending', ...
      - payment.captured + event=repair_cost → UPDATE bookings SET repair_payment_status='paid', status='completed'
      - payment.failed → log, notify customer
      - refund.processed → UPDATE bookings SET booking_fee_refunded=true
6. COMMIT
7. Return 200 OK
8. On any exception: ROLLBACK, return 500 (Razorpay retries)
```

### Critical Edge Cases
| Scenario | Handling |
|----------|----------|
| Frontend redirect fires before webhook | Booking stays in draft; frontend polls `/bookings/{id}` for status change; webhook sets it to `pending` |
| Webhook arrives twice (Razorpay retry) | Idempotency check on `gateway_event_id` → return 200, skip |
| Payment captured but DB write fails | Return 500 → Razorpay retries webhook; idempotency prevents double-processing |
| Refund fails at Razorpay (e.g., payment too old) | Dead-letter to `FailedJobs`; admin alert; manual resolution via admin panel |
| Customer pays booking fee but provider rejects | `refund_booking_fee` Celery task triggered immediately on rejection |
| Repair payment initiated but booking moves to cancelled | Check booking status before creating repair Razorpay order; return 409 if cancelled |
| `booking_fee` amount changes in PlatformConfig between order creation and capture | Amount locked to Razorpay order at creation time — DB stores actual amount charged |

### Resolved Decisions (Razorpay)
- **Payment methods enabled at launch:** UPI, Cards (credit + debit), Netbanking. All three enabled in Razorpay dashboard.
- **Razorpay order `notes`:** Include `booking_id` and `event_type` for support reconciliation.

---

## Area 4: Booking State Machine + awaiting_approval Lock

### Summary of Scope
Enforce the exact state transitions from PRD Section 7.1. All transitions validated by a `BookingStateMachine` service class. `awaiting_approval` locks all provider status updates at API level. Optimistic locking via `version` field prevents concurrent conflicts.

### Key Technical Choices
- **`BookingStateMachine` service class** — single source of truth for allowed transitions; `transition(booking, new_status, actor_role)` raises `InvalidTransitionError` (→ 409) if not allowed
- **Optimistic locking** — every UPDATE includes `WHERE id=? AND version=?`; 0 rows affected → 409
- **`awaiting_approval` guard** as a separate FastAPI dependency — injected on all provider status-change endpoints
- **Side effects registry** — each transition has an associated list of side effects (notifications, refunds, score updates) executed in order within the same transaction or as Celery tasks depending on atomicity needs
- **AdminLog written before status override** — not after, to ensure audit even if override fails

### DB Changes Needed
```sql
-- Add version column to bookings (optimistic locking)
ALTER TABLE bookings ADD COLUMN version INT NOT NULL DEFAULT 1;

-- Status history table (derived from PRD structured log requirement)
CREATE TABLE booking_status_history (
  id            SERIAL PRIMARY KEY,
  booking_id    INT NOT NULL REFERENCES bookings(id),
  from_status   VARCHAR(30),
  to_status     VARCHAR(30) NOT NULL,
  actor_id      INT REFERENCES users(id),
  actor_role    VARCHAR(50),
  note          TEXT,
  created_at    TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_booking_status_history ON booking_status_history(booking_id, created_at);
```

### Transition Validation Logic (Pseudocode)
```python
ALLOWED_TRANSITIONS = {
    (None,                "pending"):            ["system"],
    ("pending",           "confirmed"):          ["provider_operations_manager"],
    ("pending",           "cancelled"):          ["provider_operations_manager", "system"],
    ("confirmed",         "in_progress"):        ["provider_operations_manager"],
    ("in_progress",       "awaiting_approval"):  ["provider_operations_manager"],
    ("awaiting_approval", "in_progress"):        ["customer", "system"],
    ("in_progress",       "ready"):              ["provider_operations_manager"],
    ("ready",             "completed"):          ["system"],
    ("confirmed",         "cancellation_requested"): ["provider_operations_manager"],
    (ANY_NON_TERMINAL,    "cancelled"):          ["admin"],
}

def transition(booking, new_status, actor_role):
    key = (booking.status, new_status)
    if key not in ALLOWED_TRANSITIONS:
        raise InvalidTransitionError(f"Cannot move {booking.status} → {new_status}")
    if actor_role not in ALLOWED_TRANSITIONS[key]:
        raise ForbiddenTransitionError(f"Role {actor_role} cannot perform this transition")
    if booking.status == "awaiting_approval" and actor_role == "provider_operations_manager":
        raise LockedTransitionError("Booking awaiting customer approval")
```

### Main API Endpoints
| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `POST` | `/bookings/{id}/accept` | Ops Manager | pending → confirmed |
| `POST` | `/bookings/{id}/reject` | Ops Manager | pending → cancelled + refund |
| `PUT` | `/bookings/{id}/status` | Ops Manager | confirmed→in_progress, in_progress→ready |
| `POST` | `/bookings/{id}/cancel` | Customer / Admin | Status-dependent cancellation |
| `PUT` | `/admin/bookings/{id}/status` | Admin | Override any non-terminal status |

### Critical Edge Cases
| Scenario | Handling |
|----------|----------|
| Provider tries to change status while `awaiting_approval` | Dependency guard returns 409 `AWAITING_APPROVAL_LOCK` before business logic runs |
| Two ops managers click "Accept" simultaneously | Optimistic lock: second request sees version mismatch → 409 `BOOKING_MODIFIED` |
| Admin overrides booking in `awaiting_approval` | Allowed — admin bypass written to AdminLogs with mandatory note |
| `ready → completed` — who triggers it? | System-only via webhook (`payment.captured`) or ops manager `mark-paid-at-garage` |
| Transition to `cancelled` from `in_progress` by customer | State machine rejects — PRD says not allowed; return 422 `CANCELLATION_NOT_ALLOWED` |

### Resolved Decisions (Cancellation)
- **`CancellationRequests`:** Separate table. Booking stays `confirmed` while request is pending admin review.
- **Admin cancellation refund:** Admin override always triggers full Booking Fee refund regardless of the 2-hour rule.

---

## Area 5: Slot Logic, 2-Hour Advance, Concurrency Locking

### Summary of Scope
Generate fixed 1-hour slots within provider working hours. Enforce 2-hour minimum advance booking. Prevent double-booking via Redis soft-lock (checkout entry) and PostgreSQL advisory lock (payment). Slot availability served in real time.

### Key Technical Choices
- **Slot generation is stateless** — computed on-the-fly from working hours + existing bookings; no `Slots` table needed
- **Redis soft-lock key**: `slot_lock:{provider_id}:{date}:{hour}` → TTL 300s (5 min)
- **PostgreSQL advisory lock**: `SELECT pg_try_advisory_xact_lock(provider_id * 10000 + epoch_hour)` inside payment transaction — prevents race between two simultaneous payments
- **Slot query** — COUNT confirmed/pending bookings at `(provider_id, scheduled_at_hour)` vs `bay_count`; if count < bay_count → available
- **2-hour advance window** — computed server-side in IST: `min_bookable = ceil_to_hour(now_ist + 2h)`; slots before this greyed out in response with `available: false, reason: "advance_window"`
- **Working hours stored as JSONB** — `{ "mon": {"open": "09:00", "close": "18:00"}, "sun": null, ... }`
- **Blocked dates as JSONB array** — `["2026-12-25", "2026-01-01", ...]`

### DB Changes Needed
```sql
-- No new tables; slots are computed, not stored
-- Ensure this index exists for slot availability queries:
CREATE INDEX idx_bookings_slot_lookup
  ON bookings(provider_id, scheduled_at, status)
  WHERE status NOT IN ('cancelled');

-- Add bay_count to service_providers if not present
ALTER TABLE service_providers ADD COLUMN IF NOT EXISTS bay_count INT NOT NULL DEFAULT 1;
```

### Slot Availability Algorithm
```python
def get_available_slots(provider_id, date, db, redis):
    provider = get_provider(provider_id)
    day_name = date.strftime("%a").lower()  # "mon", "tue", etc.
    hours = provider.working_hours.get(day_name)
    if not hours or date.isoformat() in provider.blocked_dates:
        return []

    open_h = int(hours["open"].split(":")[0])
    close_h = int(hours["close"].split(":")[0])

    # 2-hour advance: compute in IST
    now_ist = datetime.now(IST)
    min_bookable_ist = ceil_to_hour(now_ist + timedelta(hours=2))

    slots = []
    for hour in range(open_h, close_h):
        slot_dt_ist = IST.localize(datetime(date.year, date.month, date.day, hour))
        slot_dt_utc = slot_dt_ist.astimezone(UTC)

        # Check advance window
        if slot_dt_ist < min_bookable_ist:
            slots.append({"time": f"{hour:02d}:00", "available": False, "reason": "advance_window"})
            continue

        # Check capacity
        booked = count_active_bookings_at(provider_id, slot_dt_utc, db)
        redis_locked = redis.exists(f"slot_lock:{provider_id}:{date}:{hour}")

        available = (booked + redis_locked) < provider.bay_count
        slots.append({"time": f"{hour:02d}:00", "available": available})

    return slots
```

### Main API Endpoints
| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `GET` | `/providers/{id}/slots?date=2026-03-10` | Public | Returns hourly slots with availability |
| `POST` | `/bookings/hold-slot` | Customer (kyc=verified) | Writes Redis soft-lock; returns `hold_token` |
| `POST` | `/bookings` | Customer | Acquires PG advisory lock, creates Razorpay order |

### Critical Edge Cases
| Scenario | Handling |
|----------|----------|
| Customer holds slot, payment takes > 5 min | Redis TTL expires; slot re-opens; payment attempt returns 409 at advisory lock stage |
| Two simultaneous payments for same slot | PG advisory lock: second transaction gets `pg_try_advisory_xact_lock = false` → 409 `SLOT_CONFLICT` |
| Provider changes working hours while customer is in checkout | Slot validity re-checked at advisory lock time; if now outside working hours → 409 |
| Provider blocks a date after customer holds slot | Same — validated at payment time |
| `bay_count = 2`, both slots taken simultaneously | Count-based check inside advisory lock; only 2 bookings allowed per hour per provider |
| Customer books last slot on date, then cancels — slot should reopen | Cancellation removes booking record; next slot query reflects 0 bookings at that hour |

### Resolved Decisions (Slot Logic)
- **`bay_count` ownership:** Set and updated by the provider from their settings panel. Admin cannot modify it.
- **`bay_count` granularity:** Single fixed value per provider — applies to all days and hours. Per-day configuration is post-launch if providers request it.
- **`hold_token`:** Redis key is sufficient for slot hold verification. No token returned to or passed back from frontend.

---

## Area 6: Mid-Repair Updated Quote + 24h Expiry

### Summary of Scope
While a booking is `in_progress`, ops manager can send one updated quote at a time. Booking moves to `awaiting_approval`, locking further status changes. Customer has 24 hours to respond. Auto-rejection by Celery job if no response. PRD: no limit on total updated quotes per booking (OD-6 resolved).

### Key Technical Choices
- **`UpdatedQuotes` table** as the source of truth for pending quotes; status transitions mirror booking state
- **Celery `expire_updated_quotes` job** runs every 15 minutes; finds quotes where `expires_at < now() AND status = 'pending'` → auto-reject + return booking to `in_progress`
- **Auto-reject logic is idempotent** — checks `status = 'pending'` before writing; safe to retry
- **`awaiting_approval` lock** enforced by state machine (Area 4) — no separate guard needed
- **Repair cost update is transactional** — UPDATE bookings.repair_cost + UPDATE updated_quotes.status in single transaction
- **Invoice note** appended for rejected/expired quotes — stored in `Invoices.additional_issue_note`

### DB Changes Needed
```sql
CREATE TABLE updated_quotes (
  id                  SERIAL PRIMARY KEY,
  booking_id          INT NOT NULL REFERENCES bookings(id) ON DELETE RESTRICT,
  provider_id         INT NOT NULL REFERENCES service_providers(id),
  issue_description   TEXT NOT NULL,
  extra_cost          NUMERIC(12,2) NOT NULL CHECK (extra_cost > 0),
  status              VARCHAR(20) DEFAULT 'pending'
                      CHECK (status IN ('pending','approved','rejected','expired')),
  sent_at             TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  expires_at          TIMESTAMPTZ NOT NULL,           -- sent_at + 24h
  responded_at        TIMESTAMPTZ,
  created_at          TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_updated_quotes_booking_status ON updated_quotes(booking_id, status);
CREATE INDEX idx_updated_quotes_expiry ON updated_quotes(expires_at, status)
  WHERE status = 'pending';
```

### Main API Endpoints
| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `POST` | `/bookings/{id}/updated-quote` | Ops Manager | Create updated quote; booking → awaiting_approval |
| `POST` | `/bookings/{id}/updated-quote/respond` | Customer | `{ action: "approve" \| "reject" }` |
| `GET` | `/bookings/{id}/updated-quote/active` | Customer / Ops Manager | Get current pending updated quote |

### Approve Flow
```
POST /bookings/{id}/updated-quote/respond { action: "approve" }
BEGIN TRANSACTION
  1. SELECT updated_quotes WHERE booking_id=? AND status='pending' FOR UPDATE
  2. Validate: quote exists, not expired, booking in awaiting_approval
  3. UPDATE updated_quotes SET status='approved', responded_at=NOW()
  4. UPDATE bookings SET
       repair_cost = repair_cost + extra_cost,
       status = 'in_progress',
       version = version + 1
  5. INSERT INTO booking_status_history (...)
  6. INSERT INTO notifications (provider: customer approved)
COMMIT
7. Celery: send_email(provider, "customer_approved_updated_quote")
```

### Reject / Expire Flow
```
On reject (customer) or expire (system job):
BEGIN TRANSACTION
  1. UPDATE updated_quotes SET status='rejected'/'expired', responded_at=NOW()
  2. UPDATE bookings SET status='in_progress', version=version+1
  3. Store invoice note: issue_description (for later invoice generation)
COMMIT
4. Notify customer (expire only) + provider
```

### Critical Edge Cases
| Scenario | Handling |
|----------|----------|
| Provider sends 2nd updated quote while 1st pending | State machine rejects — booking still in `awaiting_approval`; 409 `AWAITING_APPROVAL_LOCK` |
| Customer approves 1 second before expiry job fires | Expiry job: `UPDATE ... WHERE status='pending'` — if customer already approved, 0 rows affected; idempotent |
| Repair cost update fails mid-transaction | Full rollback; booking stays `awaiting_approval`; provider sees error |
| Provider account suspended while quote pending | Background job: `expire_updated_quotes` detects suspended provider; auto-expires, returns booking to `in_progress` |
| Customer tries to cancel while `awaiting_approval` | State machine: 422 `CANCELLATION_NOT_ALLOWED` |

---

## Area 7: Driver Task State Machine (Pickup/Drop-Off)

### Summary of Scope
Driver task lifecycle runs parallel to booking. Ops Manager assigns driver → driver updates task status at each step → each update triggers customer notification. Task is only created for `delivery_mode = pickup` bookings.

### Key Technical Choices
- **`DriverTasks` table** with `UNIQUE(booking_id)` — one task per booking always
- **Separate state machine** from booking — driver task transitions are independent; only the `delivered_to_garage` → `en_route_return` transition requires booking to be in `ready` state
- **Driver can only update their own assigned task** — enforced via RBAC + ownership check
- **Celery `pickup_reminder_driver` job** — every 5 min, checks for tasks in `assigned` status where pickup_time is within 30 min; sends in-app notification
- **Ops manager can unassign/reassign** if task is still in `assigned` status

### DB Changes Needed
```sql
CREATE TABLE driver_tasks (
  id          SERIAL PRIMARY KEY,
  booking_id  INT UNIQUE NOT NULL REFERENCES bookings(id) ON DELETE RESTRICT,
  driver_id   INT NOT NULL REFERENCES users(id),
  status      VARCHAR(40) NOT NULL DEFAULT 'assigned'
              CHECK (status IN (
                'assigned','en_route_to_customer','vehicle_picked_up',
                'delivered_to_garage','en_route_return','returned_to_customer'
              )),
  assigned_at   TIMESTAMPTZ DEFAULT NOW(),
  completed_at  TIMESTAMPTZ
);

CREATE UNIQUE INDEX idx_driver_tasks_booking ON driver_tasks(booking_id);
CREATE INDEX idx_driver_tasks_driver_status ON driver_tasks(driver_id, status);
```

### Task Transition Rules
| From | To | Precondition |
|------|----|--------------|
| `assigned` | `en_route_to_customer` | None |
| `en_route_to_customer` | `vehicle_picked_up` | None |
| `vehicle_picked_up` | `delivered_to_garage` | None |
| `delivered_to_garage` | `en_route_return` | Booking status must be `ready` |
| `en_route_return` | `returned_to_customer` | None |

### Main API Endpoints
| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `GET` | `/driver/tasks` | Driver | Today's tasks sorted by pickup_time |
| `GET` | `/driver/tasks/{id}` | Driver | Task detail |
| `PUT` | `/driver/tasks/{id}/status` | Driver | `{ status: "en_route_to_customer" }` etc. |
| `POST` | `/provider/bookings/{id}/assign-driver` | Ops Manager / Owner | Assign driver to pickup booking |
| `PUT` | `/provider/bookings/{id}/reassign-driver` | Ops Manager / Owner | Only if task.status = assigned |

### Critical Edge Cases
| Scenario | Handling |
|----------|----------|
| Driver tries to move to `en_route_return` before booking is `ready` | State machine check: if booking.status != 'ready' → 422 `BOOKING_NOT_READY` |
| Driver deactivated mid-task | Task remains assigned; ops manager must reassign; customer not impacted until reassigned driver begins |
| Non-pickup booking gets driver assigned | Validate `booking.delivery_mode = 'pickup'` before creating `DriverTask`; else 422 |
| Driver assigned to booking with no pickup address | Should not happen — validated at booking creation; but guard at assignment layer anyway |
| Ops manager tries to unassign after driver started | 409 if task.status != 'assigned' |

---

## Area 8: Monthly Provider Invoicing + Slabs + Auto-Suspension

### Summary of Scope
Celery job on 1st of each month generates `MonthlyInvoice` for every active provider. Count = completed bookings in billing month. Matching slab determines fee. Day 8 unpaid → auto-suspend. Admin settles manually. Provider reinstated on settlement.

### Key Technical Choices
- **`generate_monthly_invoices` Celery beat job** — fires at 00:01 IST on 1st of month; idempotent via `UNIQUE(provider_id, month, year)` constraint — safe to retry
- **Slab matching**: find row where `bookings_from <= count <= bookings_to` (NULL `bookings_to` = open-ended); if no slab matches, fee = 0 and log warning to admin
- **`auto_suspend_providers` job** — runs daily 08:00 IST; checks invoices where `status = 'overdue'` and `due_date < today - 7 days`
- **Suspension sets `service_providers.invoice_status = 'suspended'`** — all slot availability queries filter this field
- **Settlement: admin-only** — `PUT /admin/invoices/{id}/settle` sets `status = 'settled'`, reinstates provider

### DB Changes Needed
```sql
CREATE TABLE monthly_invoices (
  id                    SERIAL PRIMARY KEY,
  provider_id           INT NOT NULL REFERENCES service_providers(id),
  month                 INT NOT NULL CHECK (month BETWEEN 1 AND 12),
  year                  INT NOT NULL,
  total_bookings        INT NOT NULL DEFAULT 0,
  slab_applied          JSONB,                 -- snapshot of slab at invoice time
  invoice_amount        NUMERIC(12,2) NOT NULL DEFAULT 0,
  due_date              DATE NOT NULL,
  grace_extended_until  DATE,
  status                VARCHAR(20) DEFAULT 'pending'
                        CHECK (status IN ('pending','settled','overdue','suspended')),
  settled_at            TIMESTAMPTZ,
  created_at            TIMESTAMPTZ DEFAULT NOW(),
  UNIQUE (provider_id, month, year)
);

CREATE TABLE provider_slabs (
  id              SERIAL PRIMARY KEY,
  provider_id     INT NOT NULL REFERENCES service_providers(id),
  bookings_from   INT NOT NULL,
  bookings_to     INT,                          -- NULL = no upper limit
  fee_amount      NUMERIC(12,2) NOT NULL,
  created_at      TIMESTAMPTZ DEFAULT NOW(),
  updated_at      TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_monthly_invoices_status_due ON monthly_invoices(status, due_date);
CREATE INDEX idx_provider_slabs_provider ON provider_slabs(provider_id);
```

### Invoice Generation Logic
```python
@celery.task(bind=True, max_retries=3)
def generate_monthly_invoices(self):
    # Called 1st of month at 00:01 IST
    billing_month = last_month()    # if running on 1st, bill for previous month
    for provider in get_active_providers():
        # Idempotent: skip if invoice already exists
        existing = get_invoice(provider.id, billing_month.month, billing_month.year)
        if existing:
            continue

        count = count_completed_bookings(provider.id, billing_month)
        slab = match_slab(provider.id, count)
        fee = slab.fee_amount if slab else Decimal("0.00")

        create_invoice(
            provider_id=provider.id,
            month=billing_month.month, year=billing_month.year,
            total_bookings=count,
            slab_applied=slab.__dict__ if slab else {},
            invoice_amount=fee,
            due_date=date.today() + timedelta(days=7),
            status="pending"
        )
        notify_provider(provider, "monthly_invoice_generated", fee=fee)
```

### Main API Endpoints
| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `GET` | `/provider/invoices` | Owner | Own monthly invoices list |
| `GET` | `/provider/invoices/{id}` | Owner | Invoice detail |
| `GET` | `/admin/invoices` | Admin | All invoices (filterable) |
| `PUT` | `/admin/invoices/{id}/settle` | Admin | Mark settled, reinstate provider |
| `PUT` | `/admin/invoices/{id}/extend-grace` | Admin | Extend due date with note |
| `POST` | `/admin/providers/{id}/slabs` | Admin | Add/replace slab structure |

### Critical Edge Cases
| Scenario | Handling |
|----------|----------|
| No slabs configured for provider | Invoice created with fee = 0; admin alerted via `ReconciliationAlerts` |
| Provider suspended mid-month — do those bookings count? | Yes — completed bookings count regardless; suspension only blocks new bookings |
| Job fires twice (at-least-once Celery) | UNIQUE constraint on (provider_id, month, year) → second insert fails silently; idempotent |
| Provider onboarded on 28th of month | Invoice generated on 1st covers full month; if 0 completed bookings, likely free-tier slab |
| Admin extends grace period but job already suspended | Admin `extend-grace` also reinstates provider; updates `grace_extended_until` |
| Slab structure changed mid-month | New slabs apply to next month's invoice; current month uses snapshot stored in `slab_applied` JSONB |

---

## Area 9: Custom Quote Request + Vehicle Lock

### Summary of Scope
Customer submits free-text problem description + optional photos. One active quote per vehicle at a time (vehicle lock in `QuoteRequests`). Provider responds with price + duration. Customer approves (pays Booking Fee, booking created) or declines. Auto-expire at 48 hours.

### Key Technical Choices
- **Vehicle lock**: `QuoteRequests` with `status IN ('pending', 'quote_sent')` for a vehicle_id = locked; checked before allowing new submission
- **Photo uploads**: Customer uploads to S3 via pre-signed URL (separate endpoint); returns `attachment_urls` array stored in `QuoteRequests.attachment_urls` JSONB
- **Quote approval triggers booking creation** — same flow as standard booking: create Razorpay order, wait for `payment.captured` webhook
- **`expire_quote_requests` Celery job** — every 30 min, expires requests where `expires_at < now() AND status IN ('pending', 'quote_sent')`
- **Provider 24-hour reminder** — Celery job checks for requests in `pending` status, no response, `expires_at - now() <= 24h`; sends notification

### DB Changes Needed
```sql
CREATE TABLE quote_requests (
  id                    SERIAL PRIMARY KEY,
  customer_id           INT NOT NULL REFERENCES users(id),
  provider_id           INT NOT NULL REFERENCES service_providers(id),
  vehicle_id            INT NOT NULL REFERENCES vehicles(id),
  problem_description   TEXT NOT NULL CHECK (length(problem_description) <= 1000),
  attachment_urls       JSONB DEFAULT '[]',      -- up to 5 S3 URLs
  preferred_date        DATE NOT NULL,
  preferred_time        TIME NOT NULL,
  delivery_mode         VARCHAR(20) CHECK (delivery_mode IN ('self_dropoff','pickup')),
  status                VARCHAR(20) DEFAULT 'pending'
                        CHECK (status IN ('pending','quote_sent','approved','declined','expired')),
  quoted_price          NUMERIC(12,2),
  quoted_duration_mins  INT,
  quote_sent_at         TIMESTAMPTZ,
  expires_at            TIMESTAMPTZ NOT NULL,    -- created_at + 48h
  responded_at          TIMESTAMPTZ,
  created_at            TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_quote_requests_vehicle_status ON quote_requests(vehicle_id, status);
CREATE INDEX idx_quote_requests_expiry ON quote_requests(expires_at, status)
  WHERE status IN ('pending', 'quote_sent');
CREATE INDEX idx_quote_requests_provider ON quote_requests(provider_id, status);
```

### Vehicle Lock Check
```python
def check_vehicle_lock(vehicle_id: int, db: AsyncSession) -> None:
    active = await db.execute(
        select(QuoteRequest)
        .where(QuoteRequest.vehicle_id == vehicle_id)
        .where(QuoteRequest.status.in_(["pending", "quote_sent"]))
    )
    if active.scalar_one_or_none():
        raise ConflictError("VEHICLE_QUOTE_LOCKED",
                           "Active quote request exists for this vehicle")
```

### Main API Endpoints
| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `POST` | `/quote-requests` | Customer (kyc=verified) | Submit request; vehicle lock applied |
| `GET` | `/quote-requests` | Customer / Provider | Filtered list |
| `POST` | `/quote-requests/{id}/respond` | Ops Manager | `{ quoted_price, quoted_duration_mins }` |
| `POST` | `/quote-requests/{id}/approve` | Customer | Creates Razorpay order for Booking Fee |
| `POST` | `/quote-requests/{id}/decline` | Customer | Closes request, vehicle unlocked |
| `DELETE` | `/quote-requests/{id}` | Customer | Customer cancels own pending request |

### Critical Edge Cases
| Scenario | Handling |
|----------|----------|
| Customer approves but payment fails | Quote stays `quote_sent`; customer can retry payment |
| Provider responds after 48-hr expiry | `expires_at < now()` check → 410 `GONE` |
| Customer submits 2nd request for same vehicle | Vehicle lock check → 409 `VEHICLE_QUOTE_LOCKED` |
| Provider suspended while quote pending | Background job auto-expires; vehicle unlocked; customer notified |
| Customer tries to book same provider via standard flow while quote pending | Allowed — different flow; only one active *quote request* per vehicle is blocked |

---

## Area 10: Cancellation Policy + Strikes + Refunds

### Summary of Scope
Enforce PRD Section 13 cancellation matrix exactly. Customer cancellations: self-serve with 2-hour threshold check. Provider post-confirmation cancellations: require admin approval, tracked via `CancellationRequests` table. Strike counter on `ServiceProviders`. Refund triggered as Celery task.

### Key Technical Choices
- **`CancellationRequests` table** for provider post-confirmation cancellations (not a booking status — booking stays `confirmed` until admin decides)
- **2-hour threshold**: computed server-side in IST at cancellation request time: `scheduled_at - now() > 2h`
- **Strike increment** in same transaction as booking cancellation approval — atomic
- **Strike reset** via `reset_cancellation_strikes` Celery job — daily, checks `cancellation_strikes_30d` against 30-day window using `booking_status_history` timestamps
- **Auto-flag at 3 strikes**: sets a `ServiceProviders.flagged_for_review` boolean + admin notification

### DB Changes Needed
```sql
CREATE TABLE cancellation_requests (
  id              SERIAL PRIMARY KEY,
  booking_id      INT UNIQUE NOT NULL REFERENCES bookings(id),
  provider_id     INT NOT NULL REFERENCES service_providers(id),
  reason          TEXT NOT NULL,
  status          VARCHAR(20) DEFAULT 'pending'
                  CHECK (status IN ('pending','approved','rejected')),
  admin_note      TEXT,
  reviewed_by     INT REFERENCES users(id),
  created_at      TIMESTAMPTZ DEFAULT NOW(),
  reviewed_at     TIMESTAMPTZ
);

-- Add to service_providers
ALTER TABLE service_providers
  ADD COLUMN IF NOT EXISTS cancellation_strikes_30d INT DEFAULT 0,
  ADD COLUMN IF NOT EXISTS flagged_for_review BOOLEAN DEFAULT FALSE;
```

### Cancellation Decision Matrix (Implementation)
```python
async def cancel_booking(booking_id, actor, reason, db):
    booking = await get_booking_locked(booking_id)  # SELECT FOR UPDATE

    # Customer cancellation
    if actor.role == "customer":
        if booking.status in ("in_progress", "awaiting_approval"):
            raise UnprocessableError("CANCELLATION_NOT_ALLOWED",
                                    "Cannot cancel a booking in progress")
        if booking.status == "confirmed":
            hours_until = (booking.scheduled_at - utcnow()).total_seconds() / 3600
            refund = hours_until > 2  # full refund if > 2 hours
            await do_cancel(booking, refund=refund)

    # Provider post-confirmation
    elif actor.role == "provider_operations_manager":
        if booking.status == "pending":
            await do_cancel(booking, refund=True)  # instant reject
        else:
            await create_cancellation_request(booking, actor, reason)
            await notify_admin("cancellation_request")

    # Admin override
    elif actor.role == "admin":
        await do_cancel(booking, refund=True)
        await log_admin_action(actor, booking, "cancel_override", reason)
```

### Main API Endpoints
| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `POST` | `/bookings/{id}/cancel` | Customer | Customer self-serve cancellation |
| `POST` | `/bookings/{id}/reject` | Ops Manager | Reject pending booking |
| `POST` | `/bookings/{id}/request-cancellation` | Ops Manager | Post-confirmation cancel request |
| `GET` | `/admin/cancellation-requests` | Admin | List pending requests |
| `PUT` | `/admin/cancellation-requests/{id}` | Admin | `{ action: "approve" \| "reject", note }` |

### Critical Edge Cases
| Scenario | Handling |
|----------|----------|
| Customer cancels exactly at 2-hour mark | `>` (strict), not `>=`; exactly 2 hours → Booking Fee forfeited |
| Provider requests cancellation for 3rd time in 30 days | Admin approved → strike logged → count reaches 3 → `flagged_for_review = true` → admin alert |
| Admin approves cancellation request but refund fails | Booking marked cancelled; refund queued in dead-letter; admin alerted separately |
| Booking cancelled after repair already started | State machine rejects customer cancellation from `in_progress`; only admin can override |
| Strike counter: what counts as "30 days"? | Rolling window from each strike's `reviewed_at` timestamp, not calendar month |

---

## Area 11: RBAC Enforcement

### Summary of Scope
Implement the full PRD Section 23 matrix as FastAPI dependencies. Every protected endpoint injects a role-checking dependency. No business logic layer should perform role checks — that's the dependency's job.

### Key Technical Choices
- **`get_current_user(token)`** — base dependency; decodes JWT, loads user from DB, returns User object
- **Role-specific dependencies** — `require_customer()`, `require_ops_manager()`, `require_admin()` etc. — composable
- **Ownership check dependencies** — `require_booking_owner(booking_id)`, `require_own_provider(provider_id)` — check FK relationships
- **KYC dependency** — `require_kyc_verified()` layered on top of `require_customer()`
- **Provider-scoped access** — staff roles have `users.provider_id`; all queries scoped to that provider

### Dependency Structure
```python
# Base
async def get_current_user(token: str = Depends(oauth2_scheme), db=Depends(get_db)) -> User:
    payload = decode_jwt(token)  # raises 401 on invalid/expired
    user = await db.get(User, payload["sub"])
    if not user or user.status != "active":
        raise HTTPException(401, ...)
    return user

# Role-specific
def require_role(*roles: str):
    async def dependency(current_user=Depends(get_current_user)):
        if current_user.role not in roles:
            raise HTTPException(403, error_response("FORBIDDEN", "Insufficient permissions"))
        return current_user
    return dependency

require_customer       = require_role("customer")
require_ops_manager    = require_role("provider_operations_manager", "provider_owner")
require_pricing_mgr    = require_role("provider_pricing_manager", "provider_owner")
require_owner          = require_role("provider_owner")
require_driver         = require_role("driver")
require_admin          = require_role("admin")

# KYC gate
async def require_kyc_verified(user=Depends(require_customer)):
    if user.kyc_status not in ("verified",):
        raise HTTPException(403, error_response("KYC_REQUIRED",
            "Please complete identity verification to continue"))
    return user

# Ownership
async def require_booking_customer(booking_id: int, user=Depends(require_customer), db=Depends(get_db)):
    booking = await db.get(Booking, booking_id)
    if not booking or booking.customer_id != user.id:
        raise HTTPException(404, error_response("NOT_FOUND", "Booking not found"))
    return booking

async def require_provider_booking(booking_id: int, user=Depends(require_ops_manager), db=Depends(get_db)):
    booking = await db.get(Booking, booking_id)
    if not booking or booking.provider_id != user.provider_id:
        raise HTTPException(404, error_response("NOT_FOUND", "Booking not found"))
    return booking
```

### Critical Edge Cases
| Scenario | Handling |
|----------|----------|
| Provider staff accesses another provider's data | `user.provider_id` scoping in all provider queries; 404 returned (not 403 — don't reveal existence) |
| Driver accesses booking they're not assigned to | Ownership check on `driver_tasks.driver_id == user.id` |
| Admin impersonates another role | No impersonation in v1 — admin has own elevated endpoints |
| Expired access token | `decode_jwt` raises 401; client uses refresh token |
| Refresh token reuse after rotation | Old refresh token invalidated on first use (stored hash in Redis); reuse returns 401 |

---

## Area 12: Background Jobs

### Summary of Scope
Nine Celery beat + triggered tasks from PRD Section 17. All idempotent. All failures → `FailedJobs` table + admin alert.

### Key Technical Choices
- **Celery Beat** for scheduled jobs; **`apply_async`** for triggered jobs (refunds, notifications)
- **All jobs use SELECT FOR UPDATE** or idempotency checks before writes
- **Dead-letter pattern**: after max retries, `INSERT INTO failed_jobs` + admin notification
- **Redis as Celery broker AND result backend** — keeps stack simple
- **IST-aware cron expressions** — `generate_monthly_invoices` must fire at 00:01 IST = 18:31 UTC previous day

### Job Definitions
```python
CELERYBEAT_SCHEDULE = {
    "expire_pending_bookings": {
        "task": "jobs.expire_pending_bookings",
        "schedule": crontab(minute="*/15"),          # every 15 min
    },
    "expire_quote_requests": {
        "task": "jobs.expire_quote_requests",
        "schedule": crontab(minute="*/30"),
    },
    "expire_updated_quotes": {
        "task": "jobs.expire_updated_quotes",
        "schedule": crontab(minute="*/15"),
    },
    "generate_monthly_invoices": {
        "task": "jobs.generate_monthly_invoices",
        "schedule": crontab(hour=18, minute=31, day_of_month=1),  # 00:01 IST
    },
    "auto_suspend_providers": {
        "task": "jobs.auto_suspend_providers",
        "schedule": crontab(hour=2, minute=30),      # 08:00 IST
    },
    "reset_cancellation_strikes": {
        "task": "jobs.reset_cancellation_strikes",
        "schedule": crontab(hour=18, minute=31),     # 00:01 IST daily
    },
    "pickup_reminder_driver": {
        "task": "jobs.pickup_reminder_driver",
        "schedule": crontab(minute="*/5"),
    },
    "reconciliation_check": {
        "task": "jobs.reconciliation_check",
        "schedule": crontab(hour=20, minute=30),     # 02:00 IST
    },
    "recalculate_ranking_scores": {
        "task": "jobs.recalculate_ranking_scores",
        "schedule": crontab(hour=21, minute=30),     # 03:00 IST
    },
}
```

### Dead-Letter Handler
```python
def on_task_failure(task_name, payload, error, retry_count):
    db.execute(insert(FailedJob).values(
        job_name=task_name,
        payload=payload,
        error=str(error),
        retry_count=retry_count,
    ))
    send_admin_alert(f"Job {task_name} dead-lettered after {retry_count} retries")
```

### DB Changes Needed
```sql
CREATE TABLE failed_jobs (
  id          SERIAL PRIMARY KEY,
  job_name    VARCHAR(100) NOT NULL,
  payload     JSONB NOT NULL,
  error       TEXT NOT NULL,
  retry_count INT DEFAULT 0,
  created_at  TIMESTAMPTZ DEFAULT NOW()
);
```

### Critical Edge Cases
| Scenario | Handling |
|----------|----------|
| `generate_monthly_invoices` fires twice (Celery restart) | UNIQUE(provider_id, month, year) blocks duplicate; idempotent |
| `expire_pending_bookings` runs while booking being accepted | SELECT FOR UPDATE on booking; if status no longer `pending`, skip |
| `refund_booking_fee` fails all 5 retries | Dead-letter → admin manually processes refund via Razorpay dashboard |
| Redis goes down — jobs don't fire | Monitoring alert; jobs resume when Redis restores; missed expiries caught on next run |
| `reconciliation_check` Razorpay API rate limited | Retry with backoff; partial results stored in `ReconciliationAlerts` |

---

## Area 13: Notifications (In-App + Email)

### Summary of Scope
In-app notifications stored in `Notifications` table, served via polling. Email via SendGrid/Resend for key events (PRD Section 6.2.9). Notification creation triggered as Celery task after each state change — never blocking the main request.

### Key Technical Choices
- **Polling-based in-app** (not WebSocket) for v1 — simpler, sufficient for web; poll interval 30s on active pages
- **Celery `send_notification` task** — async, retried on failure; decoupled from main request
- **`Notifications` table** as delivery store for in-app; email sent directly via SendGrid SDK within Celery task
- **Email templates** — simple HTML templates per event type; variables injected at send time
- **Unread badge** — `GET /notifications/unread-count` endpoint; frontend polls on page focus
- **Notification factory** — `NotificationService.dispatch(event_type, booking_id, user_ids[])` — looks up template, creates DB record + queues email if applicable

### DB Changes Needed
```sql
CREATE TABLE notifications (
  id          SERIAL PRIMARY KEY,
  user_id     INT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  event_type  VARCHAR(100) NOT NULL,
  title       VARCHAR(255) NOT NULL,
  body        TEXT NOT NULL,
  booking_id  INT REFERENCES bookings(id) ON DELETE SET NULL,
  is_read     BOOLEAN DEFAULT FALSE,
  read_at     TIMESTAMPTZ,
  created_at  TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_notifications_user_unread ON notifications(user_id, is_read)
  WHERE is_read = FALSE;
CREATE INDEX idx_notifications_user_created ON notifications(user_id, created_at DESC);
```

### Main API Endpoints
| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `GET` | `/notifications` | Any auth | Paginated list; `?is_read=false` filter |
| `GET` | `/notifications/unread-count` | Any auth | `{ count: 3 }` — for badge |
| `PUT` | `/notifications/mark-all-read` | Any auth | Mark all as read |
| `PUT` | `/notifications/{id}/read` | Any auth | Mark single as read |

### Notification Dispatch Pattern
```python
# Called after every booking state change
async def dispatch(event_type: str, booking_id: int, recipients: list[dict]):
    for recipient in recipients:
        template = NOTIFICATION_TEMPLATES[event_type]
        title = template["title"].format(**recipient["vars"])
        body = template["body"].format(**recipient["vars"])

        # In-app: DB write
        await create_notification(
            user_id=recipient["user_id"],
            event_type=event_type,
            title=title, body=body,
            booking_id=booking_id
        )

        # Email: Celery task (if event type requires email)
        if event_type in EMAIL_EVENTS:
            send_email.delay(
                to=recipient["email"],
                subject=title,
                body=render_email_template(event_type, recipient["vars"])
            )
```

### Critical Edge Cases
| Scenario | Handling |
|----------|----------|
| `send_email` fails (SendGrid down) | Retry 3x (5min, 15min, 60min); on final failure: log to `FailedJobs`, in-app notification already delivered |
| Notification created for deleted user | `ON DELETE CASCADE` on `notifications.user_id` — notifications removed when user hard-deleted |
| High volume: provider with 100 bookings gets 100 notifications | Batching not required in v1; accept the volume at launch scale |
| Duplicate notifications (job retried) | Check for existing notification with same `(user_id, event_type, booking_id)` before inserting; skip if exists |

---

## Area 14: Core DB Models + Constraints + Indexes

### Summary of Scope
Define all SQLAlchemy 2.x models, Alembic migration structure, and enforce all constraints from PRD Section 25.

### Key Technical Choices
- **SQLAlchemy 2.x declarative** with `mapped_column()` and type annotations
- **All PKs: `SERIAL` (integer)** — not UUID; simpler for advisory locks and JOINs
- **`TIMESTAMPTZ` everywhere** — SQLAlchemy `DateTime(timezone=True)` maps to this
- **AES-256 encrypted fields** use SQLAlchemy `TypeDecorator` — `EncryptedString` — encrypt on write, decrypt on read, transparent to business logic
- **JSONB for working_hours, blocked_dates, attachment_urls** — `JSONB` type in SQLAlchemy
- **Alembic autogenerate disabled** for encrypted columns — manual migrations to avoid accidental schema drift
- **Single Alembic `env.py`** with `run_migrations_online()` using async engine

### SQLAlchemy Model Pattern
```python
from sqlalchemy.orm import DeclarativeBase, mapped_column, Mapped
from sqlalchemy import String, Integer, Numeric, Boolean, Text, TIMESTAMP
from datetime import datetime
from typing import Optional

class Base(DeclarativeBase):
    pass

class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    phone: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)  # AES-256
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(50), nullable=False)
    provider_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("service_providers.id"))
    kyc_status: Mapped[Optional[str]] = mapped_column(String(20), default="pending")
    status: Mapped[str] = mapped_column(String(20), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), onupdate=func.now())
```

### Alembic Migration Strategy
```
migrations/
  versions/
    001_initial_schema.py          -- all tables
    002_add_customer_kyc.py        -- CustomerKYC table
    003_add_booking_version.py     -- optimistic locking column
    004_add_vehicle_kyc_fields.py  -- rc_owner_name, rc_expiry_date
    ...
```
- Each migration: `upgrade()` and `downgrade()` both implemented
- All migrations tested on staging before production
- Backward-compatible: ADD COLUMN with DEFAULT before removing old columns

### All Required Indexes Summary
```sql
-- Auth / lookup
CREATE UNIQUE INDEX idx_users_email ON users(email);
CREATE INDEX idx_users_role ON users(role);

-- KYC
CREATE UNIQUE INDEX idx_customer_kyc_customer ON customer_kyc(customer_id);
CREATE INDEX idx_customer_kyc_masked ON customer_kyc(aadhaar_number_masked);

-- Vehicles
CREATE UNIQUE INDEX idx_vehicles_reg ON vehicles(registration_number);
CREATE INDEX idx_vehicles_customer ON vehicles(customer_id, status);

-- Bookings (most critical)
CREATE UNIQUE INDEX idx_bookings_idempotency ON bookings(idempotency_key);
CREATE INDEX idx_bookings_provider_status ON bookings(provider_id, status, scheduled_at);
CREATE INDEX idx_bookings_customer_status ON bookings(customer_id, status);
CREATE INDEX idx_bookings_scheduled_status ON bookings(scheduled_at, status);
CREATE INDEX idx_bookings_slot_lookup ON bookings(provider_id, scheduled_at, status)
  WHERE status NOT IN ('cancelled');

-- Provider search
CREATE INDEX idx_providers_search ON service_providers(city, status, verification_status);
CREATE INDEX idx_providers_ranking ON service_providers(ranking_score DESC)
  WHERE status = 'active' AND verification_status = 'verified';

-- Jobs / expiry
CREATE INDEX idx_quote_requests_expiry ON quote_requests(expires_at, status)
  WHERE status IN ('pending', 'quote_sent');
CREATE INDEX idx_updated_quotes_expiry ON updated_quotes(expires_at, status)
  WHERE status = 'pending';
CREATE INDEX idx_monthly_invoices_job ON monthly_invoices(status, due_date);

-- Notifications
CREATE INDEX idx_notifications_unread ON notifications(user_id, is_read)
  WHERE is_read = FALSE;
```

---

## Area 15: Search Ranking (Bayesian, Proximity, etc.)

### Summary of Scope
Nightly Celery job recalculates `ranking_score` for all verified/active providers. Real-time availability filter applied on query. Bayesian average rating, haversine proximity, acceptance rate, booking volume, profile completeness combined per PRD Section 21.

### Key Technical Choices
- **Nightly batch job `recalculate_ranking_scores`** at 03:00 IST — stores composite score in `ServiceProviders.ranking_score`
- **Proximity computed at query time** — customer lat/lng passed as filter; haversine calculated in PostgreSQL using `earth_distance` extension or computed in Python
- **Final sort**: `ORDER BY ranking_score * proximity_weight DESC` with proximity adjusted per customer location
- **Bayesian formula**: `(v/(v+m)) * R + (m/(v+m)) * C` where m=10 (PlatformConfig: `bayesian_min_reviews`), C = platform avg (computed nightly)
- **Acceptance rate**: `accepted_bookings / (accepted_bookings + rejected_bookings)` in last 30 days
- **Profile completeness score**: boolean checks: has_description (1pt) + has_photos (2pt, min 2 photos) + has_working_hours (1pt) + has_at_least_5_services (1pt) = max 5 → normalised to 0-1

### DB Changes Needed
```sql
ALTER TABLE service_providers
  ADD COLUMN IF NOT EXISTS ranking_score FLOAT DEFAULT 0.0,
  ADD COLUMN IF NOT EXISTS acceptance_rate_30d FLOAT DEFAULT 1.0,
  ADD COLUMN IF NOT EXISTS bookings_30d INT DEFAULT 0;

CREATE INDEX idx_providers_ranking ON service_providers(ranking_score DESC)
  WHERE status = 'active' AND verification_status = 'verified';
```

### Ranking Score Formula
```python
def calculate_ranking_score(provider, platform_avg_rating, m=10):
    v = provider.review_count
    R = provider.raw_avg_rating
    C = platform_avg_rating

    bayesian_rating = (v / (v + m)) * R + (m / (v + m)) * C  # 0-5

    acceptance = provider.acceptance_rate_30d    # 0-1
    volume_score = min(provider.bookings_30d / 50, 1.0)  # normalised, cap at 50
    completeness = calc_profile_completeness(provider)    # 0-1

    # Weights from PRD Section 21.1 (proximity handled at query time)
    score = (
        (bayesian_rating / 5)   * 0.30 +   # 30%
        acceptance               * 0.15 +   # 15%
        volume_score             * 0.10 +   # 10%
        completeness             * 0.05     # 5%
    )
    # proximity (40%) applied at query time using customer location
    return round(score, 6)
```

### Main API Endpoints
| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `GET` | `/providers?city=bengaluru&lat=12.97&lng=77.59&service=oil_change&min_rating=4` | Public | Search + filter + sort |
| `GET` | `/providers/{id}` | Public | Profile detail |
| `GET` | `/providers/{id}/slots?date=2026-03-10` | Public | Slot availability |

### Critical Edge Cases
| Scenario | Handling |
|----------|----------|
| New provider with 0 reviews | Bayesian pulls toward platform average; not penalised harshly |
| Review bombing (> 5 in 24h) | Flagged reviews excluded from `raw_avg_rating` until moderated |
| Provider with `invoice_status = suspended` | Excluded from search results regardless of ranking_score |
| Customer provides no lat/lng | Sort by `ranking_score` only (no proximity component); city filter still applied |
| Tie-break | `review_count DESC`, then `created_at ASC` (most established) |

---

## Area 16: Reviews + Moderation

### Summary of Scope
Post-completion review flow for provider and driver. One review per booking per reviewee type. 30-day submission window. Bot detection. Admin moderation queue for flagged reviews. Bayesian rating update on each new review.

### Key Technical Choices
- **Review eligibility check**: booking.status = `completed` AND booking.customer_id = current_user.id AND no existing review for this (booking_id, reviewee_type, reviewee_id) AND `completed_at > now() - 30 days`
- **Submission time heuristic**: if `created_at - booking.completed_at < 30 seconds` → auto-flag (bot heuristic from PRD)
- **Keyword blacklist**: stored in `PlatformConfig` as JSON array; checked on comment field
- **Rating update**: after review insert, recalculate provider/driver average and review_count in same transaction
- **`status` column on reviews**: `published` (default for clean reviews), `flagged` (auto or reported), `removed`

### DB Changes Needed
```sql
CREATE TABLE reviews (
  id              SERIAL PRIMARY KEY,
  booking_id      INT NOT NULL REFERENCES bookings(id),
  customer_id     INT NOT NULL REFERENCES users(id),
  reviewee_type   VARCHAR(20) NOT NULL CHECK (reviewee_type IN ('provider','driver')),
  reviewee_id     INT NOT NULL,               -- provider_id or user_id(driver)
  rating          SMALLINT NOT NULL CHECK (rating BETWEEN 1 AND 5),
  comment         TEXT CHECK (length(comment) <= 500),
  status          VARCHAR(20) DEFAULT 'published'
                  CHECK (status IN ('published','flagged','removed')),
  created_at      TIMESTAMPTZ DEFAULT NOW(),
  UNIQUE (booking_id, reviewee_type, reviewee_id)
);

CREATE INDEX idx_reviews_reviewee ON reviews(reviewee_type, reviewee_id, status);
CREATE INDEX idx_reviews_customer ON reviews(customer_id);
```

### Review Submission Flow
```python
async def submit_review(booking_id, reviewee_type, reviewee_id, rating, comment, user, db):
    # 1. Eligibility checks
    booking = await validate_review_eligibility(booking_id, user.id, db)

    # 2. Duplicate check (UNIQUE constraint handles this, but give good error)
    existing = await get_review(booking_id, reviewee_type, reviewee_id, db)
    if existing:
        raise ConflictError("REVIEW_EXISTS", "You have already reviewed this booking")

    # 3. Bot detection
    seconds_since_completion = (utcnow() - booking.completed_at).total_seconds()
    flagged = seconds_since_completion < 30 or contains_blacklisted_keyword(comment)

    # 4. Create review
    review = Review(status="flagged" if flagged else "published", ...)
    db.add(review)

    # 5. Update rating score (only if published)
    if not flagged:
        await update_reviewee_rating(reviewee_type, reviewee_id, db)

    await db.commit()
```

### Main API Endpoints
| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `POST` | `/reviews` | Customer (kyc=verified) | Submit review |
| `GET` | `/reviews?reviewee_type=provider&reviewee_id=5` | Public | Public reviews list |
| `POST` | `/reviews/{id}/report` | Provider / Driver | Flag review as inappropriate |
| `GET` | `/admin/reviews?status=flagged` | Admin | Moderation queue |
| `PUT` | `/admin/reviews/{id}` | Admin | `{ action: "publish" \| "remove" }` |

---

## Area 17: Disputes

### Summary of Scope
Admin-managed dispute flow. Customer or provider raises dispute against a booking. Admin works through resolution. Outcomes may trigger refund. SLA targets tracked but not automated in v1.

### Key Technical Choices
- **`Disputes` table** with `raised_by_user_id` + `raised_by_role`
- **Disputes are admin-resolved only** — no automated resolution in v1
- **Refund on dispute resolution** is manual: admin triggers via existing `/admin/bookings/{id}/cancel` or a dedicated refund endpoint
- **SLA tracking**: `created_at` vs `resolved_at`; admin dashboard shows age of open disputes; no automated escalation in v1 (logged as alert if SLA breached)

### DB Changes Needed
```sql
CREATE TABLE disputes (
  id                  SERIAL PRIMARY KEY,
  booking_id          INT NOT NULL REFERENCES bookings(id),
  raised_by_user_id   INT NOT NULL REFERENCES users(id),
  raised_by_role      VARCHAR(50) NOT NULL,
  description         TEXT NOT NULL,
  status              VARCHAR(30) DEFAULT 'open'
                      CHECK (status IN ('open','under_review','resolved')),
  resolution          TEXT,
  resolved_by         INT REFERENCES users(id),
  created_at          TIMESTAMPTZ DEFAULT NOW(),
  resolved_at         TIMESTAMPTZ
);

CREATE INDEX idx_disputes_booking ON disputes(booking_id);
CREATE INDEX idx_disputes_status ON disputes(status, created_at);
```

### Main API Endpoints
| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `POST` | `/disputes` | Customer / Ops Manager | Raise dispute against booking |
| `GET` | `/admin/disputes` | Admin | List + filter by status |
| `GET` | `/admin/disputes/{id}` | Admin | Full detail with booking history |
| `PUT` | `/admin/disputes/{id}` | Admin | Update status + resolution |
| `POST` | `/admin/disputes/{id}/message` | Admin | Send message to customer/provider |

---

## Area 18: Admin Overrides + Audit Logs

### Summary of Scope
Every admin action on a booking, provider, KYC, invoice, or platform config is logged to `AdminLogs` with actor, action, entity, and note. Override endpoints bypass RBAC ownership checks but require admin role. Audit log is append-only, immutable.

### Key Technical Choices
- **`AdminLogs` table** — no FK cascades; audit data is permanent (2-year retention)
- **`audit_log` FastAPI dependency** — injected on all admin mutating endpoints; writes log entry before executing action
- **Log-before-act pattern** — log entry written before the action; if action fails, log entry stays (shows intent, not completion; use `result` field to distinguish)
- **Override note mandatory** — admin must provide `note` on all status overrides; validated at request schema level

### DB Changes Needed
```sql
CREATE TABLE admin_logs (
  id          SERIAL PRIMARY KEY,
  admin_id    INT NOT NULL REFERENCES users(id),
  action      VARCHAR(100) NOT NULL,
  entity_type VARCHAR(50) NOT NULL,
  entity_id   INT NOT NULL,
  note        TEXT,
  result      VARCHAR(20) DEFAULT 'success' CHECK (result IN ('success','failed')),
  created_at  TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_admin_logs_entity ON admin_logs(entity_type, entity_id);
CREATE INDEX idx_admin_logs_admin ON admin_logs(admin_id, created_at DESC);
CREATE INDEX idx_admin_logs_created ON admin_logs(created_at DESC);
```

### Admin Override Endpoints
| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `PUT` | `/admin/bookings/{id}/status` | Admin | Override any non-terminal status |
| `PUT` | `/admin/providers/{id}/status` | Admin | Activate / deactivate / suspend |
| `POST` | `/admin/customers/{id}/kyc/flag` | Admin | Flag/unflag KYC |
| `GET` | `/admin/logs` | Admin | Audit log with filters |
| `GET` | `/admin/logs?entity_type=booking&entity_id=123` | Admin | Audit trail for entity |

### Audit Log Pattern
```python
async def admin_override_booking_status(
    booking_id: int,
    body: AdminStatusOverride,
    admin = Depends(require_admin),
    db = Depends(get_db)
):
    # Write audit log FIRST
    log = AdminLog(
        admin_id=admin.id,
        action="booking_status_override",
        entity_type="booking",
        entity_id=booking_id,
        note=body.note,
        result="pending"
    )
    db.add(log)
    await db.flush()  # get log.id without committing

    try:
        booking = await get_booking(booking_id, db)
        await state_machine.admin_override(booking, body.status, admin)
        log.result = "success"
        await db.commit()
    except Exception as e:
        log.result = "failed"
        await db.commit()  # commit the failed log
        raise
```

---

## Post-18 Recommendations

### Priority Build Order (First Sprint — build & test these first)

| Rank | Area | Why First |
|------|------|-----------|
| **1** | **Area 14 — Core DB Models + Migrations** | Everything else depends on this. Complete all tables, constraints, indexes, Alembic setup before writing a single endpoint. Catch schema issues early. |
| **2** | **Area 11 — RBAC + Auth (JWT + Depends)** | Second dependency for all features. Build `get_current_user`, all role dependencies, `require_kyc_verified`, refresh token rotation. Test all roles with seed accounts before writing business logic. |
| **3** | **Area 3 — Razorpay Payments + Webhooks** | Highest financial risk. Must be bulletproof before anything else uses it. Build booking fee order creation + webhook handler + idempotency + refund task in isolation with Razorpay sandbox. |
| **4** | **Area 4 — Booking State Machine** | Core of the product. Once DB + auth + payments are done, the state machine is the backbone of every other feature. Build `BookingStateMachine`, all transitions, `booking_status_history`, optimistic locking. Then integrate with Area 3. |

After these four are solid, build Areas 1 & 2 (KYC) together, then 5 (slots), then 8 (invoicing), then the rest.

---

### Suggested Backend Folder Structure

```
torqe-backend/
├── app/
│   ├── main.py                    # FastAPI app, middleware, router registration
│   ├── config.py                  # Settings via pydantic-settings
│   ├── database.py                # Async SQLAlchemy engine + session factory
│   │
│   ├── models/                    # SQLAlchemy ORM models (one file per table group)
│   │   ├── __init__.py
│   │   ├── user.py                # User, CustomerKYC
│   │   ├── vehicle.py             # Vehicle
│   │   ├── provider.py            # ServiceProvider, ProviderSlab
│   │   ├── service.py             # ServiceCategory, Service
│   │   ├── booking.py             # Booking, BookingStatusHistory, CancellationRequest
│   │   ├── payment.py             # PaymentEvent, ReconciliationAlert
│   │   ├── quote.py               # QuoteRequest, UpdatedQuote
│   │   ├── driver.py              # DriverTask
│   │   ├── invoice.py             # Invoice, MonthlyInvoice
│   │   ├── review.py              # Review
│   │   ├── dispute.py             # Dispute
│   │   ├── notification.py        # Notification
│   │   ├── admin.py               # AdminLog, PlatformConfig, FailedJob
│   │
│   ├── schemas/                   # Pydantic v2 request/response schemas
│   │   ├── auth.py
│   │   ├── kyc.py
│   │   ├── booking.py
│   │   ├── payment.py
│   │   ├── quote.py
│   │   ├── provider.py
│   │   ├── review.py
│   │   └── common.py              # ErrorResponse, PaginatedResponse, etc.
│   │
│   ├── routers/                   # FastAPI routers (one per domain)
│   │   ├── auth.py
│   │   ├── kyc.py
│   │   ├── customers.py
│   │   ├── providers.py           # Public discovery endpoints
│   │   ├── bookings.py
│   │   ├── quote_requests.py
│   │   ├── driver.py
│   │   ├── provider_portal.py     # Provider-facing endpoints
│   │   ├── admin.py
│   │   ├── webhooks.py            # /webhooks/razorpay, /webhooks/surepass/*
│   │   └── notifications.py
│   │
│   ├── services/                  # Business logic (no DB queries, only repositories)
│   │   ├── booking_state_machine.py
│   │   ├── slot_service.py
│   │   ├── payment_service.py
│   │   ├── kyc_service.py
│   │   ├── ranking_service.py
│   │   ├── notification_service.py
│   │   ├── review_service.py
│   │   └── invoice_service.py
│   │
│   ├── repositories/              # All DB queries (async SQLAlchemy)
│   │   ├── booking_repo.py
│   │   ├── user_repo.py
│   │   ├── provider_repo.py
│   │   ├── vehicle_repo.py
│   │   └── ...
│   │
│   ├── dependencies/              # FastAPI Depends()
│   │   ├── auth.py                # get_current_user, require_role, require_kyc_verified
│   │   ├── pagination.py          # PaginationParams
│   │   └── rate_limit.py          # Redis-based rate limiting
│   │
│   ├── integrations/              # Third-party clients
│   │   ├── surepass.py            # Surepass API wrapper
│   │   ├── razorpay.py            # Razorpay wrapper + HMAC verification
│   │   ├── sendgrid.py            # Email sender
│   │   └── s3.py                  # S3 pre-signed URLs
│   │
│   ├── jobs/                      # Celery tasks
│   │   ├── celery_app.py          # Celery + Beat config
│   │   ├── booking_jobs.py        # expire_pending_bookings
│   │   ├── quote_jobs.py          # expire_quote_requests, expire_updated_quotes
│   │   ├── invoice_jobs.py        # generate_monthly_invoices, auto_suspend
│   │   ├── payment_jobs.py        # refund_booking_fee, reconciliation_check
│   │   ├── notification_jobs.py   # send_email
│   │   ├── ranking_jobs.py        # recalculate_ranking_scores
│   │   └── reminder_jobs.py       # pickup_reminder_driver
│   │
│   ├── core/
│   │   ├── security.py            # JWT encode/decode, bcrypt, AES encryption
│   │   ├── errors.py              # ErrorResponse builder, all custom exceptions
│   │   ├── pagination.py
│   │   └── constants.py           # IST timezone, role enums, status enums
│   │
│   └── middleware/
│       ├── trace_id.py            # Inject X-Trace-Id on every request
│       ├── rate_limit.py          # IP-based rate limiting
│       └── sentry.py             # Sentry error capture
│
├── migrations/
│   ├── env.py                     # Alembic async env
│   └── versions/
│       ├── 001_initial_schema.py
│       └── ...
│
├── tests/
│   ├── conftest.py                # Fixtures: test DB, seed data, mock Surepass/Razorpay
│   ├── unit/
│   │   ├── test_state_machine.py
│   │   ├── test_slot_logic.py
│   │   ├── test_ranking.py
│   │   └── test_name_matching.py
│   ├── integration/
│   │   ├── test_auth.py
│   │   ├── test_bookings.py
│   │   ├── test_payments.py
│   │   ├── test_kyc.py
│   │   └── test_webhooks.py
│   └── e2e/
│       ├── test_standard_booking_flow.py
│       ├── test_kyc_vehicle_flow.py
│       └── test_cancellation_refund.py
│
├── pyproject.toml                 # Poetry deps
├── Dockerfile
├── docker-compose.yml             # postgres + redis + celery + api
└── .env.example
```

---

### PRD Gaps and Contradictions Found

| # | Gap / Contradiction | Location | Recommended Resolution |
|---|---|---|---|
| G-1 | `CancellationRequests` is described as a flow but has no explicit table in PRD Section 19 data models | Section 13, 6.3.4 | Add `cancellation_requests` table (defined in Area 10 above) |
| G-2 | PRD says `ready → completed` triggered by "system" when `repair_payment_status = paid` — but for `at_garage`, ops manager marks paid manually. Who then moves to `completed`? | Section 7.1 | For `at_garage`: `mark-paid-at-garage` endpoint should also transition to `completed` in same call |
| G-3 | `booking_status_history` is implied by Section 27 (full status change timestamps) but not defined in Section 19 data models | Section 19, 27 | Add `booking_status_history` table (defined in Area 4 above) |
| G-4 | Section 21 says proximity = 40% of ranking score, but proximity is per-customer (changes per query). The stored `ranking_score` can't include proximity. | Section 21 | PRD intends stored score = 60% (rating + acceptance + volume + completeness); proximity multiplied at query time. Store base score only. |
| G-5 | PRD says OD-6 resolved as "no limit" on updated quotes, but Section 10.2 edge cases still contain a row referencing "max limit" | Section 10.2 | Remove that row from edge cases — done in PRD update, confirm in code |
| G-6 | Section 6.3.4 says provider "cannot update booking status while `awaiting_approval`" but doesn't specify what happens to the `in_progress → ready` transition specifically — is it blocked too? | Section 6.3.4, 7.1 | Yes — all provider status updates blocked during `awaiting_approval`, including `ready` |
| G-7 | No explicit `repair_cost` initial value — when is it set? At booking creation (from service.price) or only at invoice generation? | Section 6.3.6, 19 | Set `repair_cost = service.price` at booking creation for standard bookings; for custom quotes, set to `quoted_price` on approval |
| G-8 | PRD does not specify what happens to existing `confirmed` bookings when a provider is suspended for invoice non-payment | Section 15.4, 11.4 | Confirmed bookings should be honoured (suspension only blocks new bookings). PRD Section 15.4 says "existing bookings handled" — recommend: existing confirmed bookings proceed; no new ones accepted |
| G-9 | `driver_tasks.delivered_to_garage → en_route_return` requires booking to be `ready` (PRD 7.2). But what if booking moves to `ready` hours later — driver has no trigger to start return? | Section 7.2 | Add notification to driver when booking reaches `ready` status: "Vehicle is ready — please collect and return" |
| G-10 | Section 16.2 says reviews submitted within 30 seconds are auto-flagged, but the 30-second window starts from "prompt" — when is the prompt shown? At booking completion? | Section 16.2 | Use `booking.completed_at` as the reference time; flag if `review.created_at - booking.completed_at < 30s` |
| G-11 | PRD mentions `Bookings.version` for optimistic locking in Section 26.2 but doesn't include it in the Section 19 data model | Section 19, 26.2 | Add `version INT DEFAULT 1` to `bookings` (done in Area 4) |
| G-12 | `PlatformConfig` stores Booking Fee amount, but the amount charged at booking time might change if admin updates it. Should invoices snapshot the fee? | Section 11, 6.5.5 | Yes — store `booking_fee` on the `Bookings` record at creation time (already in PRD data model). Never recompute from PlatformConfig post-booking. |

---

## v1.2 — AI Maintenance Layer (Areas 19–25)

> Added in Impl Plan v1.1. Full binding contracts live in **SPECS.md §19** (MOD-024–MOD-030);
> product intent in **PRD v2.1 §43–§52**. These areas cover technical choices and critical
> edge cases — refer to SPECS §19 for data tables, endpoints, business rules, and acceptance criteria.

### v1.2 Build Sequence

Phase 8 is sequential — MOD-030 is the foundation every other v1.2 module depends on:

```
Area 19 (MOD-030 AI Platform Layer)        ← build first
  → Area 20 (MOD-024 Vehicle Usage Tracking)
  → Area 25 (MOD-029 Expert Role + Curation)
  → Area 21 (MOD-025 Maintenance Knowledge Base + Rules Engine)
  → Area 22 (MOD-026 Proactive Maintenance Companion)
  → Area 23 (MOD-027 WhatsApp Channel)
  → Area 24 (MOD-028 Conversational Buddy Agent)
```

**Guiding principle for all v1.2 work:** maintenance decisions are deterministic (rules engine);
LLMs explain output, never decide it (ARCH-020). The AI layer is cost-engineered — tiered model
routing, precomputed insights, caching — and must never hard-fail.

---

## Area 19: AI Platform Layer (MOD-030)

### Summary of Scope

The cross-cutting AI foundation, built first: an **orchestrator** (routes each interaction to exactly one specialist), a **deterministic context-assembly service**, a scheduled **transcript summarizer**, a config-driven **model router**, and **cost controls**. New package: `app/ai_platform/`. Full contract: SPECS §19.8.

### Key Technical Choices

- **Orchestrator routing** — rules-first (keyword/intent heuristics); fall back to a cheap-tier LLM classifier only for genuinely ambiguous input. Routing must stay cheap and fast.
- **Context service** — pure code. Each specialist declares a field manifest; the service runs the matching DB queries against `customer_context` and renders a compact markdown block. No LLM call (ARCH-023).
- **Model router** — `app/ai_platform/model_router.py` exposes `get_model(tier)`; the `tier → model` map is env config. Feature code requests `cheap`/`mid`/`frontier`, never a model id (ARCH-025).
- **Caching** — Anthropic-style prompt caching on system prompts + shared context; a Redis semantic cache keyed on the normalized question for common chatbot answers.
- **Cost cap** — running spend tracked in Redis; on breach the router downgrades tier / serves cache and raises an alert.

### Critical Edge Cases

| Case | Handling |
|---|---|
| Orchestrator cannot classify intent | Route to the maintenance chatbot as the safe default — never error |
| `customer_context` empty (new customer) | Context service returns a valid minimal block, never null |
| Model provider returns 429 / error | Router retries once at the same tier, then degrades; AI never hard-fails (PRD §51.3) |
| Spend cap hit mid-conversation | Finish the current turn from cache / cheap tier; never abort the user mid-sentence |

---

## Area 20: Vehicle Usage Tracking (MOD-024)

### Summary of Scope

Capture real per-vehicle usage: a minimal driving profile at registration, an odometer reading at every service visit, and odometer-calibrated distance estimates. Tables: `vehicle_usage`, `odometer_readings`. Full contract: SPECS §19.2.

### Key Technical Choices

- `vehicle_usage` is one upserted row per vehicle; `odometer_readings` is append-only.
- Odometer captured on the provider side at booking intake; the booking cannot move to `in_progress` without it (BR-USAGE-002).
- Distance estimation: with ≥2 `service_visit` readings, use the measured delta; otherwise interpolate from the self-reported `monthly_km_band`.
- `severe` vs `normal` schedule classification (consumed by Area 21) is derived here from `terrain_profile` + trip pattern.

### Critical Edge Cases

| Case | Handling |
|---|---|
| Vehicle added with no driving profile | Reject at API — `422 VALIDATION_ERROR` |
| Odometer reading lower than the previous one | Reject — `422 UNPROCESSABLE` (odometer cannot decrease) |
| Self-reported km contradicts measured delta | Measured delta wins; stored estimate is corrected and surfaced gently to the customer |
| Vehicle never returns for a 2nd service | Estimation stays on the self-reported band — acceptable, flagged lower-confidence |

---

## Area 21: Maintenance Knowledge Base + Rules Engine (MOD-025)

### Summary of Scope

The deterministic core: decide per vehicle+task whether maintenance is `due` / `due_soon` / `not_due` / `not_needed`, including the anti-upsell outcome. New package: `app/maintenance/`. Tables: `maintenance_schedules`, `maintenance_rules`, `knowledge_sources`, `knowledge_items`. Full contract: SPECS §19.3.

### Key Technical Choices

- `rules_engine.py` is **pure deterministic Python — no LLM calls** (ARCH-020). Same inputs always yield the same decision.
- Resolution order per task: active `maintenance_rules` → `maintenance_schedules` Type A (make+model+year) → Type B (year NULL) → graceful "insufficient data".
- Manufacturer schedules seed the baseline; Torqe's aggregated booking history informs cost ranges and expert rule-making — it never silently overrides a rule.
- All tolerances / windows come from `PlatformConfig` (ARCH-009).

### Critical Edge Cases

| Case | Handling |
|---|---|
| Vehicle past manufacturer interval but inside an expert `not_needed` condition | Return `not_needed` with a populated `reason_text` and the condition that would make it `due` |
| No Type A or Type B schedule for the vehicle | Graceful "insufficient data" outcome — never an error, never a guessed interval |
| Conflicting active rules for the same task | Most-specific scope wins; ties resolved by latest `version` |
| Manufacturer data and Torqe data disagree sharply | Surface to the expert for a rule; do not auto-resolve |

---

## Area 22: Proactive Maintenance Companion (MOD-026)

### Summary of Scope

Precompute and surface each vehicle's maintenance picture proactively — the "relationship manager" experience, including first-class anti-upsell ("you don't need this") items. Table: `maintenance_insights`. Job: `app/jobs/maintenance_jobs.py`. Full contract: SPECS §19.4.

### Key Technical Choices

- Insights are **precomputed** by a Celery job (weekly + on each new odometer reading) into `maintenance_insights`; request handlers only read (ARCH-021).
- The job calls the Area 21 rules engine, then a **cheap-tier LLM** renders `recommendation_text` / `reason_text` from the engine's structured output — the LLM never decides.
- The job is idempotent — re-running for a vehicle replaces that vehicle's rows without duplication.

### Critical Edge Cases

| Case | Handling |
|---|---|
| Insight requested before the first job run | Return an "analysis pending" state, not an empty screen |
| Job partially fails across many vehicles | Per-vehicle isolation — one vehicle's failure does not block others; failed ones retried |
| `not_needed` insights | Shown with equal prominence to `due` insights — never hidden (the anti-upsell promise) |

---

## Area 23: WhatsApp Channel Integration (MOD-027)

### Summary of Scope

Add WhatsApp as a customer channel via the Meta WhatsApp Cloud API (direct, no BSP), primarily to host the buddy check-in. Integration: `app/integrations/whatsapp.py`. Tables: `whatsapp_conversations`, `whatsapp_messages`. Full contract: SPECS §19.5.

### Key Technical Choices

- Inbound webhook (`POST /webhooks/whatsapp`) verifies the Meta signature before any processing — same discipline as the Razorpay webhook (ARCH-016 style).
- **24-hour window** tracked on `whatsapp_conversations.window_expires_at`; checked before every free-form outbound send. Outside the window → pre-approved template only (ARCH-024).
- `wa_phone` stored via `EncryptedString`; decrypted only at send time (ARCH-019 style).
- Opt-in required and consent-logged before any message is sent.

### Critical Edge Cases

| Case | Handling |
|---|---|
| Invalid Meta signature on inbound webhook | Reject `400`, no state change |
| Free-form send attempted outside the 24h window | Blocked; fall back to an approved template |
| Duplicate status callback (same `wa_message_id`) | Idempotent — acknowledge, no reprocessing |
| Customer not opted in | No message sent |

### Resolved Decisions (WhatsApp)

- Provider: **Meta Cloud API direct** (no BSP) — cheapest, most control.
- Meta business verification + template approval have calendar lead time — begin on day one of the build.

---

## Area 24: Conversational Buddy Check-in Agent (MOD-028)

### Summary of Scope

A monthly WhatsApp conversation in a warm "car buddy" persona that gathers the rich driving profile and surfaces problems — bounded, not open-ended. Package: `app/agent/buddy/`. Full contract: SPECS §19.6.

### Key Technical Choices

- **Bounded + goal-driven**: a fixed field checklist (`whatsapp_conversations.buddy_checklist`) + a turn budget (default 6). Each turn asks for the next missing field, dressed in persona; the agent concludes when the checklist is full or the budget is spent.
- Runs on the **cheap model tier** with a cached persona/system prompt (ARCH-025).
- Template opener; free-form conversation runs inside the 24h window opened by the customer's reply.
- On completion: writes `vehicle_usage` (`profile_source=buddy_agent`), any odometer figure to `odometer_readings`, any reported problem to `customer_context` as an open thread.
- A routed specialist — never calls another agent (ARCH-022).

### Critical Edge Cases

| Case | Handling |
|---|---|
| Customer never replies to the template opener | No window opens — no further messages; retry next cycle |
| Customer goes off-topic / chatty | Persona acknowledges warmly, steers back; turn budget still caps the conversation |
| Turn budget reached before checklist complete | Save partial data, conclude warmly, mark remaining fields for next month |
| Two monthly cycles overlap | One open buddy conversation per customer at a time (idempotent schedule) |

---

## Area 25: Expert Role + Knowledge Curation (MOD-029)

### Summary of Scope

A new independent `expert` role that owns the maintenance rules and gates scraped knowledge. Operates in a dedicated Admin-portal section. Table: `expert_curation_log`. Full contract: SPECS §19.7.

### Key Technical Choices

- `expert` is a new role (amends SPECS §2) — independent, no servicing income, not a provider sub-role.
- `maintenance_rules` writable **only** by `expert` (ARCH-027); providers may submit advisory observations only.
- Every expert action writes `expert_curation_log` before the action (log-before-act, ARCH-008 style).
- **Ingestion gate**: scraped content enters `knowledge_items` as `pending`; an off-hot-path LLM pre-classifier flags marketing, classifies `claim_type`, proposes a `trust_tier`; an expert confirms/corrects via the existing scrape approval queue. Only `approved` items are query-visible (ARCH-028).
- Torqe's own customer reviews bypass the gate — ingested at `trust_tier=gold`.

### Critical Edge Cases

| Case | Handling |
|---|---|
| Non-expert calls an expert endpoint | `403 FORBIDDEN` |
| Pending `knowledge_item` reaches a customer query | Must never happen — only `approved` items are query-visible |
| Classifier mislabels marketing as genuine | Expert correction is final; classifier output is only a proposal |
| Expert retires a rule still referenced by insights | Rule versioned to `retired`; next insight job recomputes without it |

---

*End of Torqe Implementation Plan v1.1*
*v1.0 next step: Begin with Areas 14 → 11 → 3 → 4 in order. Each area should have a feature branch, passing tests, and a deployed staging migration before merging.*
*v1.2 next step: Build Area 19 (AI Platform Layer) first, then follow the v1.2 Build Sequence above.*
