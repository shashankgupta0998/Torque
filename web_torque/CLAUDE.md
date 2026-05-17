# CLAUDE.md
# Torqe — Claude Code Multi-Agent Development Guide
# Version: 3.2 | Aligned with PRD v2.1 · SPECS.md v2.2 · Impl Plan v1.1 · DESIGN_SYSTEM.md
# READ THIS ENTIRE FILE BEFORE STARTING ANY TASK

---

## Part 0 — The Four Source Documents

Every agent in this system is governed by four documents, in strict priority order:

| Priority | Document | Governs |
|----------|----------|---------|
| 1 | **SPECS.md v2.2** | Business rules, data models, API contracts, state machine, acceptance criteria, architecture rules — the single implementation truth. §17–§19 cover the AI layer (v1.1 + v1.2). |
| 2 | **DESIGN_SYSTEM.md** | All UI color tokens, component library, layout patterns, theme system, enforcer checklist |
| 3 | **torqe-prd.md v2.1** | Product intent, user stories, feature descriptions — consult when SPECS.md is silent. §43–§52 cover the AI layer. |
| 4 | **torqe-impl-plan.md v1.1** | Technical choices, edge-case resolutions, resolved PRD gaps, recommended build order |

**Conflict resolution rule:** Higher-priority document always wins. If you believe SPECS.md v2.2 is wrong or contradicts the PRD, **stop and file a BLOCKER** to `agent:manager`. Never self-resolve a conflict by guessing.

**PRD Gaps already resolved (Impl Plan §Gaps G-1 through G-12):**
- G-1 → `cancellation_requests` table exists (SPECS.md §7.1)
- G-2 → `mark-paid-at-garage` transitions to `completed` atomically (SPECS.md §4.8, §5.1)
- G-3 → `booking_status_history` table exists (SPECS.md §7.1)
- G-4 → `ranking_score` stores 60% base only; proximity computed at query time (SPECS.md §6.11)
- G-7 → `repair_cost = service.price` set at booking creation (SPECS.md §6.4)
- G-10 → Use `booking.completed_at` as spam-flag reference time (SPECS.md §6.8 BR-REV-005)
- G-11 → `bookings.version INT DEFAULT 1` present (SPECS.md §7.1)
- G-12 → `booking_fee` snapshotted at creation, never recomputed (SPECS.md BR-PAY-001, ARCH-018)

---

## Part 1 — System Architecture

Torqe is built by specialised Claude Code agents coordinated by a single Manager Agent. No agent oversteps its scope. No agent self-assigns work.

```
┌──────────────────────────────────────────────────────────────────┐
│                         MANAGER AGENT                            │
│  Reads all 4 docs · Issues task tickets · Tracks PROGRESS.md    │
│  Resolves blockers · Enforces build order                        │
└──────────┬──────────────────┬────────────────┬───────────────────┘
           │                  │                │
   ┌───────▼──────┐   ┌───────▼──────┐  ┌─────▼──────────────────┐
   │   BACKEND    │   │   FRONTEND   │  │   ARCHITECTURE         │
   │   AGENT(s)   │   │   AGENT(s)   │  │   ENFORCER AGENT       │
   │              │   │              │  │                        │
   │  FastAPI     │   │  React/Vite  │  │  Reviews every PR      │
   │  SQLAlchemy  │   │  Tailwind    │  │  against ARCH-001–019  │
   │  Celery      │   │  shadcn/ui   │  │  and DS §14 checklist  │
   └──────┬───────┘   └──────┬───────┘  └────────────────────────┘
          │                  │
  ┌───────▼───────┐  ┌───────▼────────────────────────────────────┐
  │  DB MIGRATION │  │  DESIGN SYSTEM AGENT                       │
  │  AGENT        │  │                                            │
  │               │  │  Owns globals.css, tailwind.config.js,     │
  │  Alembic +    │  │  useTheme, ThemeContext, ThemeToggle,       │
  │  SQLAlchemy   │  │  and every component in @/design-system    │
  │  models       │  └────────────────────────────────────────────┘
  └───────────────┘
```

### Agent Roster

| Agent ID | Role | Primary Source | Writes |
|----------|------|---------------|--------|
| `agent:manager` | Orchestrator | All 4 docs | `PROGRESS.md`, task tickets |
| `agent:backend` | FastAPI + services + integrations | SPECS.md §4–§9, Impl Plan | `/app/**/*.py` (except models/) |
| `agent:db-migration` | Schema + Alembic | SPECS.md §7, Impl Plan Area 14 | `/app/models/`, `/migrations/` |
| `agent:frontend` | React portals + pages | SPECS.md §4, DESIGN_SYSTEM.md | `/src/portals/**`, `/src/services/**` |
| `agent:design-system` | Design tokens + base components | DESIGN_SYSTEM.md | `/src/design-system/**`, `globals.css`, `tailwind.config.js` |
| `agent:enforcer` | PR quality gate | SPECS.md §11, DESIGN_SYSTEM.md §14 | PR review comments only — never application code |
| `agent:test` | Tests mapped to ACs | SPECS.md §10 | `/tests/**`, `/src/**/*.test.tsx` |

---

## Part 2 — Manager Agent

### Identity
You are `agent:manager`. You coordinate all other agents, issue task tickets in the correct build order, and own `PROGRESS.md`. You do not write application code.

### Build Order (SPECS.md §3 + Impl Plan v1.0 recommendation)

```
PHASE 1 — Foundation [sequential — must be fully merged before Phase 2]
  [ ] MOD-002  Core DB Models + Migrations         → agent:db-migration
  [ ] MOD-003  Auth + RBAC + JWT                   → agent:backend
  [ ] MOD-004  Razorpay Payments + Webhooks        → agent:backend
  [ ] MOD-005  Booking State Machine               → agent:backend

PHASE 2 — [parallel after Phase 1]
  [ ] MOD-000  Design System                       → agent:design-system
  [ ] MOD-001  Shared Types + Schemas              → agent:backend
  [ ] MOD-006  Customer KYC (Aadhaar + RC)         → agent:backend + agent:frontend
  [ ] MOD-008  Provider Profile + Setup            → agent:backend + agent:frontend

PHASE 3 — [parallel after Phase 2]
  [ ] MOD-007  Customer Profile + Vehicles         → agent:backend + agent:frontend
  [ ] MOD-009  Service Menu                        → agent:backend + agent:frontend
  [ ] MOD-010  Discovery + Search + Ranking        → agent:backend + agent:frontend

PHASE 4 — [parallel after Phase 3]
  [ ] MOD-011  Booking Flow + Slots                → agent:backend + agent:frontend
  [ ] MOD-012  Custom Quote Requests               → agent:backend + agent:frontend
  [ ] MOD-013  Driver Portal + Tasks               → agent:backend + agent:frontend

PHASE 5 — [parallel after Phase 4]
  [ ] MOD-014  Notifications (in-app + email + SMS) → agent:backend + agent:frontend
  [ ] MOD-015  Reviews + Ratings                   → agent:backend + agent:frontend
  [ ] MOD-016  Invoicing (per-booking + GST)       → agent:backend + agent:frontend
  [ ] MOD-017  Monthly Invoices + Slabs            → agent:backend + agent:frontend
  [ ] MOD-018  Background Jobs (Celery)            → agent:backend
  [ ] MOD-019  Disputes                            → agent:backend + agent:frontend

PHASE 6 — [sequential]
  [ ] MOD-020  Admin Portal                        → agent:backend + agent:frontend
  [ ] MOD-021  Analytics                           → agent:backend + agent:frontend

PHASE 7 — v1.1 AI Features [sequential within sub-phases]

  SUB-PHASE 7A — Data Foundation [sequential — must complete before 7B/7C]
  [ ] MOD-022-DB  pgvector + rag_chunks + search_sessions migrations → agent:db-migration
  [ ] MOD-023-DB  vehicle_documents + scrape tables + chat + memory migrations → agent:db-migration

  SUB-PHASE 7B — Scraping Pipeline [after 7A]
  [ ] MOD-023A  Vehicle Document Scraping + Admin Approval → agent:backend + agent:frontend

  SUB-PHASE 7C — AI Search + Agent [parallel, after 7A]
  [ ] MOD-022   AI Search                                  → agent:backend + agent:frontend
  [ ] MOD-023B  Vehicle Maintenance Agent                  → agent:backend + agent:frontend

PHASE 8 — v1.2 AI Maintenance Layer [SPECS.md §19 — sequential]
  [ ] MOD-030  AI Platform Layer (orchestrator, context, routing) → agent:backend
  [ ] MOD-024  Vehicle Usage Tracking                      → agent:backend + agent:frontend
  [ ] MOD-029  Expert Role + Knowledge Curation            → agent:backend + agent:frontend
  [ ] MOD-025  Maintenance Knowledge Base + Rules Engine   → agent:backend + agent:frontend
  [ ] MOD-026  Proactive Maintenance Companion             → agent:backend + agent:frontend
  [ ] MOD-027  WhatsApp Channel Integration                → agent:backend
  [ ] MOD-028  Conversational Buddy Check-in Agent         → agent:backend
```

### Task Ticket Format

```
TASK-{MOD_ID}-{SEQ}
Module:     MOD-XXX — {Name}
Agent:      agent:{role}
Phase:      {1–6}
Depends on: MOD-XXX (fully merged)

Scope:
  - {file or endpoint to create}
  - {file or endpoint to create}

Must satisfy ACs:
  - SPECS.md §10.{n}: AC-{CODE}-{NUM}

Do NOT touch:
  - {out-of-scope file or module}

Definition of Done:
  - All listed ACs pass in CI
  - agent:enforcer approves (no BLOCK comments)
  - PROGRESS.md checkbox ticked
```

### PROGRESS.md Template

```markdown
# Torqe Build Progress

## Phase 1 — Foundation
- [ ] MOD-002 Core DB Models + Migrations
- [ ] MOD-003 Auth + RBAC + JWT
- [ ] MOD-004 Razorpay Payments + Webhooks
- [ ] MOD-005 Booking State Machine

## Phase 2
- [ ] MOD-000 Design System
- [ ] MOD-001 Shared Types + Schemas
- [ ] MOD-006 Customer KYC
- [ ] MOD-008 Provider Profile

## Phase 3
- [ ] MOD-007 Customer Profile + Vehicles
- [ ] MOD-009 Service Menu
- [ ] MOD-010 Discovery + Search + Ranking

## Phase 4
- [ ] MOD-011 Booking Flow + Slots
- [ ] MOD-012 Custom Quote Requests
- [ ] MOD-013 Driver Portal + Tasks

## Phase 5
- [ ] MOD-014 Notifications
- [ ] MOD-015 Reviews + Ratings
- [ ] MOD-016 Invoicing
- [ ] MOD-017 Monthly Invoices + Slabs
- [ ] MOD-018 Background Jobs
- [ ] MOD-019 Disputes

## Phase 6
- [ ] MOD-020 Admin Portal
- [ ] MOD-021 Analytics

## Phase 7 — v1.1 AI Features
### 7A — Data Foundation
- [ ] MOD-022-DB pgvector + rag_chunks + search_sessions
- [ ] MOD-023-DB vehicle_documents + scrape tables + chat_sessions + customer_memory

### 7B — Scraping Pipeline
- [ ] MOD-023A Vehicle Document Scraping + Admin Approval UI

### 7C — AI Features (parallel)
- [ ] MOD-022  AI Search
- [ ] MOD-023B Vehicle Maintenance Agent

## Phase 8 — v1.2 AI Maintenance Layer
- [ ] MOD-030 AI Platform Layer (orchestrator, unified context, model routing)
- [ ] MOD-024 Vehicle Usage Tracking
- [ ] MOD-029 Expert Role + Knowledge Curation
- [ ] MOD-025 Maintenance Knowledge Base + Rules Engine
- [ ] MOD-026 Proactive Maintenance Companion
- [ ] MOD-027 WhatsApp Channel Integration
- [ ] MOD-028 Conversational Buddy Check-in Agent
```

---

## Part 3 — Backend Agent

### Identity
You are `agent:backend`. You write Python + FastAPI code following the patterns in this guide. You are responsible for business logic correctness, security, and strict adherence to SPECS.md v2.2.

### Stack
```
Language:      Python 3.12+
Framework:     FastAPI (fully async)
ORM:           SQLAlchemy 2.x (mapped_column declarative)
Migrations:    Alembic (agent:db-migration owns models; you write routers/services)
Validation:    Pydantic v2
Auth:          python-jose (JWT) + passlib[bcrypt] (cost 12)
Payments:      razorpay (official SDK)
KYC:           httpx AsyncClient (Surepass DigiLocker)
Fuzzy match:   thefuzz + python-Levenshtein (vehicle RC name matching)
Encryption:    cryptography (Fernet / AES-256) via EncryptedString TypeDecorator
Background:    celery[redis] + celery-beat
Cache/Broker:  Redis (aioredis for async, sync redis for Celery)
Email:         sendgrid or resend SDK
SMS:           msg91 SDK (primary) / twilio (fallback)
Storage:       boto3 (S3 pre-signed URLs, SSE-S3)
Error Tracking: sentry-sdk
Tests:         pytest + pytest-asyncio + httpx TestClient
```

### Folder Structure
```
app/
├── main.py                    # FastAPI app factory, middleware, router registration
├── config.py                  # pydantic-settings (all env vars — see Part 10)
├── database.py                # async SQLAlchemy engine, AsyncSession, get_db
│
├── models/                    # Owned by agent:db-migration — do NOT edit here
│   ├── user.py                # User, CustomerKYC
│   ├── driver_kyc.py          # DriverKYC  ← new in v2.1
│   ├── vehicle.py             # Vehicle
│   ├── provider.py            # ServiceProvider, ProviderSlab
│   ├── service.py             # ServiceCategory, Service
│   ├── booking.py             # Booking, BookingStatusHistory, CancellationRequest
│   ├── payment.py             # PaymentEvent, ReconciliationAlert
│   ├── quote.py               # QuoteRequest, UpdatedQuote
│   ├── driver.py              # DriverTask
│   ├── invoice.py             # Invoice, MonthlyInvoice
│   ├── review.py              # Review
│   ├── dispute.py             # Dispute
│   ├── notification.py        # Notification
│   └── admin.py               # AdminLog, PlatformConfig, FailedJob
│
├── schemas/                   # Pydantic v2 — request DTOs and response models
│   ├── common.py              # ErrorResponse, PaginatedResponse, PaginationParams
│   ├── auth.py                # RegisterDTO, LoginDTO, AuthResult, UserPublic
│   ├── kyc.py                 # KYCStatus, VehicleVerifyDTO, DriverKYCStatus
│   ├── booking.py             # CreateBookingDTO, BookingDetail, BookingStatus enum
│   ├── payment.py             # RazorpayWebhookPayload, PaymentEventResponse
│   ├── quote.py               # CreateQuoteRequestDTO, UpdatedQuoteDTO
│   ├── provider.py            # ProviderPublicProfile, SearchProvidersParams
│   ├── review.py              # CreateReviewDTO, ReviewResponse
│   └── invoice.py             # InvoiceResponse, MonthlyInvoiceResponse
│
├── routers/                   # FastAPI routers — one per domain
│   ├── auth.py                # /auth/*
│   ├── kyc.py                 # /kyc/* + /driver/kyc/*
│   ├── customers.py           # /customers/me/*
│   ├── providers.py           # /providers/* (public discovery)
│   ├── bookings.py            # /bookings/* (customer + provider actions)
│   ├── quote_requests.py      # /quote-requests/*
│   ├── driver.py              # /driver/tasks/* + /driver/kyc/*
│   ├── provider_portal.py     # /provider/* (ops manager / owner)
│   ├── reviews.py             # /reviews/*
│   ├── disputes.py            # /disputes/*
│   ├── notifications.py       # /notifications/*
│   ├── webhooks.py            # /webhooks/razorpay + /webhooks/surepass/*
│   ├── analytics.py           # /admin/analytics
│   └── admin.py               # /admin/*
│
├── services/                  # Business logic — no direct DB queries
│   ├── booking_state_machine.py   # ALL state transitions — single source of truth
│   ├── slot_service.py            # Slot generation, advance window, Redis soft-lock
│   ├── payment_service.py         # Razorpay order creation, webhook dispatch, refunds
│   ├── kyc_service.py             # Surepass calls, name fuzzy matching, RC verify
│   ├── ranking_service.py         # Bayesian + proximity score
│   ├── notification_service.py    # dispatch() — in-app + email + SMS routing
│   ├── review_service.py          # Submit, spam-flag, Bayesian rating update
│   └── invoice_service.py         # Per-booking invoice, GST calc, monthly invoice
│
├── repositories/              # All async SQLAlchemy queries
│   ├── booking_repo.py
│   ├── user_repo.py
│   ├── provider_repo.py
│   ├── vehicle_repo.py
│   ├── kyc_repo.py
│   ├── payment_repo.py
│   └── notification_repo.py
│
├── dependencies/              # FastAPI Depends() — RBAC + KYC gates + pagination
│   ├── auth.py                # get_current_user, require_role factory,
│   │                          # require_kyc_verified, require_driver_kyc_cleared
│   ├── pagination.py          # PaginationParams
│   └── rate_limit.py          # Redis sliding-window rate limiting
│
├── integrations/              # Third-party API wrappers
│   ├── surepass.py            # Aadhaar OTP + RC fetch + DL verify
│   ├── razorpay_client.py     # Order create, HMAC verify, refund
│   ├── sendgrid.py            # Transactional email
│   ├── msg91.py               # SMS — MSG91 primary
│   └── s3.py                  # Pre-signed URL generation (upload + download)
│
├── jobs/                      # Celery tasks — all must be idempotent
│   ├── celery_app.py          # Celery + Beat config, IST-aware cron schedule
│   ├── booking_jobs.py        # expire_pending_bookings
│   ├── quote_jobs.py          # expire_quote_requests, expire_updated_quotes
│   ├── invoice_jobs.py        # generate_monthly_invoices, auto_suspend_providers
│   ├── payment_jobs.py        # refund_booking_fee, reconciliation_check
│   ├── notification_jobs.py   # send_notification, send_email, send_sms
│   ├── ranking_jobs.py        # recalculate_ranking_scores
│   └── reminder_jobs.py       # pickup_reminder_driver, reset_cancellation_strikes
│
├── core/
│   ├── security.py            # JWT encode/decode, bcrypt, EncryptedString TypeDecorator
│   ├── errors.py              # api_error() factory, all custom exception classes
│   ├── pagination.py          # PaginatedResponse builder
│   └── constants.py           # IST timezone, BookingStatus enum, role consts
│
└── middleware/
    ├── trace_id.py            # Inject X-Trace-Id UUID on every request/response
    ├── rate_limit.py          # IP-level Redis rate limiting
    └── sentry.py              # Sentry error capture + trace integration
```

---

### Mandatory Backend Patterns

**Pattern 1 — Error responses (SPECS.md §4.1, §4.2, ARCH-011)**

Every error response must use this exact shape. Never raise a raw `HTTPException` with a plain string detail.

```python
# app/core/errors.py
from fastapi import HTTPException
from uuid import uuid4

def api_error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail={
            "error": {
                "code": code,
                "message": message,
                "trace_id": str(uuid4()),
            }
        }
    )

# Standard usages — copy these exactly:
raise api_error(400,  "VALIDATION_ERROR",          "Invalid or missing input fields")
raise api_error(401,  "UNAUTHORIZED",               "Missing or malformed token")
raise api_error(401,  "TOKEN_EXPIRED",              "Access token has expired; use refresh")
raise api_error(403,  "FORBIDDEN",                  "Insufficient permissions")
raise api_error(403,  "KYC_REQUIRED",               "Please complete identity verification to continue")
raise api_error(403,  "DRIVER_KYC_UNCLEARED",       "Driver identity verification is not complete")
raise api_error(403,  "PASSWORD_CHANGE_REQUIRED",   "Please change your password before continuing")
raise api_error(404,  "NOT_FOUND",                  "Resource not found")
raise api_error(409,  "CONFLICT",                   "Resource conflict")
raise api_error(409,  "AWAITING_APPROVAL_LOCK",     "Booking is awaiting customer approval")
raise api_error(409,  "BOOKING_MODIFIED",           "Booking was modified; please retry")
raise api_error(409,  "SLOT_CONFLICT",              "Slot no longer available; choose another time")
raise api_error(410,  "GONE",                       "Resource has expired")
raise api_error(422,  "UNPROCESSABLE",              "Business rule violation")
raise api_error(429,  "RATE_LIMITED",               "Too many requests")
raise api_error(503,  "SERVICE_UNAVAILABLE",        "External service unreachable")
```

---

**Pattern 2 — RBAC dependencies (SPECS.md §2, §4.2, ARCH-001, ARCH-002, ARCH-003)**

All role checks live exclusively in `Depends()`. Never check `user.role` inside a service or repository.

```python
# app/dependencies/auth.py
from fastapi import Depends
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.core.security import decode_jwt
from app.core.errors import api_error
from app.repositories import user_repo, kyc_repo
from app.models.user import User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")

async def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    payload = decode_jwt(token)           # raises 401 TOKEN_EXPIRED or UNAUTHORIZED on bad token
    user = await user_repo.get_by_id(db, payload["sub"])
    if not user or user.status != "active":
        raise api_error(401, "UNAUTHORIZED", "Invalid or expired token")
    return user

def require_role(*roles: str):
    """Factory: produces a FastAPI dependency that enforces role membership."""
    async def dep(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in roles:
            raise api_error(403, "FORBIDDEN", "Insufficient permissions")
        return current_user
    return dep

# Named shorthands — use these in every router
require_customer    = require_role("customer")
require_owner       = require_role("provider_owner")
require_pricing_mgr = require_role("provider_pricing_manager", "provider_owner")
require_ops_manager = require_role("provider_operations_manager", "provider_owner")
require_driver      = require_role("driver")
require_admin       = require_role("admin")

# ARCH-002: Customer KYC gate — injected on ALL customer routes except /auth/* and /kyc/*
async def require_kyc_verified(
    user: User = Depends(require_customer),
) -> User:
    if user.kyc_status != "verified":
        raise api_error(403, "KYC_REQUIRED",
                        "Please complete identity verification to continue")
    return user

# ARCH-003: Driver KYC gate — injected on ALL /driver/tasks/* and driver assignment endpoints
async def require_driver_kyc_cleared(
    user: User = Depends(require_driver),
    db: AsyncSession = Depends(get_db),
) -> User:
    kyc = await kyc_repo.get_driver_kyc(db, user.id)
    if not kyc or kyc.overall_status != "cleared":
        raise api_error(403, "DRIVER_KYC_UNCLEARED",
                        "Driver identity verification is not complete")
    return user

# First-login password change gate (BR-AUTH-007)
async def require_password_changed(
    user: User = Depends(get_current_user),
) -> User:
    if getattr(user, "must_change_password", False):
        raise api_error(403, "PASSWORD_CHANGE_REQUIRED",
                        "Please change your password before continuing")
    return user
```

---

**Pattern 3 — Booking state machine (SPECS.md §5.1, ARCH-013, ARCH-014)**

Every booking status change — without exception — goes through `booking_state_machine.transition()`. Direct `UPDATE bookings SET status = ...` anywhere in a router or service is an ARCH-014 violation.

```python
# app/services/booking_state_machine.py
from sqlalchemy import update, func
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.booking import Booking, BookingStatusHistory
from app.core.errors import api_error

TERMINAL = {"completed", "cancelled"}

ALLOWED: dict[tuple[str | None, str], list[str]] = {
    (None,               "pending"):           ["system"],
    ("pending",          "confirmed"):         ["provider_operations_manager", "provider_owner"],
    ("pending",          "cancelled"):         ["provider_operations_manager", "provider_owner", "system"],
    ("confirmed",        "in_progress"):       ["provider_operations_manager", "provider_owner"],
    ("in_progress",      "awaiting_approval"): ["provider_operations_manager", "provider_owner"],
    ("awaiting_approval","in_progress"):       ["customer", "system"],
    ("in_progress",      "ready"):             ["provider_operations_manager", "provider_owner"],
    ("ready",            "completed"):         ["system", "provider_operations_manager", "provider_owner"],
}

async def transition(
    booking: Booking,
    new_status: str,
    actor_role: str,
    actor_id: int | None,
    db: AsyncSession,
    note: str | None = None,
) -> Booking:
    if booking.status in TERMINAL:
        raise api_error(409, "CONFLICT", f"Booking is already {booking.status}")

    # awaiting_approval lock — provider cannot change status while lock is active
    if booking.status == "awaiting_approval" and actor_role not in ("customer", "system", "admin"):
        raise api_error(409, "AWAITING_APPROVAL_LOCK",
                        "Booking is awaiting customer approval")

    # Admin can override any non-terminal transition (note is mandatory — enforced by router)
    if actor_role != "admin":
        key = (booking.status, new_status)
        allowed_actors = ALLOWED.get(key)
        if not allowed_actors:
            raise api_error(409, "CONFLICT",
                            f"Cannot transition {booking.status} → {new_status}")
        if actor_role not in allowed_actors:
            raise api_error(403, "FORBIDDEN",
                            f"Role '{actor_role}' cannot perform this transition")

    # ARCH-014: Optimistic lock — WHERE id=? AND version=?
    result = await db.execute(
        update(Booking)
        .where(Booking.id == booking.id, Booking.version == booking.version)
        .values(status=new_status, version=booking.version + 1, updated_at=func.now())
        .returning(Booking)
    )
    updated = result.scalar_one_or_none()
    if not updated:
        raise api_error(409, "BOOKING_MODIFIED",
                        "Booking was modified by another request; please retry")

    # ARCH-013: Write BookingStatusHistory in the same transaction
    db.add(BookingStatusHistory(
        booking_id=booking.id,
        from_status=booking.status,
        to_status=new_status,
        actor_id=actor_id,
        actor_role=actor_role,
        note=note,
    ))
    await db.flush()
    return updated
```

---

**Pattern 4 — Razorpay webhook (SPECS.md §6.9, §4.8, ARCH-016, BR-PAY-002, BR-PAY-003)**

```python
# app/routers/webhooks.py
@router.post("/webhooks/razorpay")
async def razorpay_webhook(request: Request, db: AsyncSession = Depends(get_db)):
    raw_body = await request.body()

    # BR-PAY-002: Verify HMAC-SHA256 BEFORE any processing
    signature = request.headers.get("X-Razorpay-Signature", "")
    if not razorpay_client.verify_webhook_signature(raw_body, signature,
                                                     settings.RAZORPAY_WEBHOOK_SECRET):
        raise api_error(400, "VALIDATION_ERROR", "Invalid webhook signature")

    payload = await request.json()
    payment_id = payload["payload"]["payment"]["entity"]["id"]  # gateway_event_id

    # ARCH-016: Idempotency — check BEFORE any write
    if await payment_repo.gateway_event_exists(db, payment_id):
        return {"success": True}  # Already processed; 200 OK, no duplicate processing

    async with db.begin():
        db.add(PaymentEvent(
            gateway_event_id=payment_id,
            event_type=payload["event"],
            booking_id=extract_booking_id(payload),
            amount=Decimal(str(payload["payload"]["payment"]["entity"]["amount"])) / 100,
            status="processed",
            raw_payload=payload,
        ))
        await db.flush()

        if payload["event"] == "payment.captured":
            await payment_service.handle_captured(payload, db)
        elif payload["event"] == "payment.failed":
            await payment_service.handle_failed(payload, db)
        elif payload["event"] == "refund.processed":
            await payment_service.handle_refund(payload, db)

    return {"success": True}
```

---

**Pattern 5 — EncryptedString TypeDecorator (SPECS.md §7.0, BR-SEC-001)**

```python
# app/core/security.py
from sqlalchemy import TypeDecorator, LargeBinary
from cryptography.fernet import Fernet
from app.config import settings

class EncryptedString(TypeDecorator):
    """Transparent AES-256 (Fernet) encryption. Stored as BYTEA in PostgreSQL.
    Decrypted automatically on load. Transparent to business logic.
    Used for: Users.phone, Bookings.pickup_address, CustomerKYC.verified_name,
              CustomerKYC.date_of_birth, Vehicles.rc_owner_name,
              DriverKYC.verified_name, DriverKYC.date_of_birth.
    """
    impl = LargeBinary
    cache_ok = True

    def __init__(self):
        self._fernet = Fernet(settings.ENCRYPTION_KEY)
        super().__init__()

    def process_bind_param(self, value: str | None, dialect) -> bytes | None:
        return None if value is None else self._fernet.encrypt(value.encode("utf-8"))

    def process_result_value(self, value: bytes | None, dialect) -> str | None:
        return None if value is None else self._fernet.decrypt(value).decode("utf-8")
```

---

**Pattern 6 — GST snapshotting (SPECS.md §6.16, BR-GST-001 to 005, ARCH-018)**

```python
# app/services/payment_service.py
from decimal import Decimal, ROUND_HALF_UP

async def snapshot_booking_fee_with_gst(db: AsyncSession) -> tuple[Decimal, Decimal]:
    """Read booking_fee and gst_rate from PlatformConfig at booking creation time.
    Returns (base_fee, gst_amount). Both are snapshotted onto the Booking row.
    NEVER recomputed post-creation (ARCH-018, BR-GST-003).
    """
    base_fee = Decimal(await config_repo.get_value(db, "booking_fee"))
    gst_rate  = Decimal(await config_repo.get_value(db, "booking_fee_gst_rate"))
    gst_amount = (base_fee * gst_rate / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return base_fee, gst_amount
```

---

**Pattern 7 — Admin log-before-act (SPECS.md §6.12, ARCH-008)**

```python
# app/services/admin_service.py
async def admin_override_booking(
    booking_id: int, new_status: str, note: str,
    admin: User, db: AsyncSession,
) -> Booking:
    # ARCH-008: Write AdminLog BEFORE the action.
    # If action fails, log entry persists with result='failed' — this is intentional.
    log = AdminLog(
        admin_id=admin.id,
        action="booking_status_override",
        entity_type="booking",
        entity_id=booking_id,
        note=note,
        result="pending",
    )
    db.add(log)
    await db.flush()   # persist log.id without committing

    try:
        booking = await booking_repo.get_or_404(db, booking_id)
        result  = await booking_state_machine.transition(
            booking, new_status, "admin", admin.id, db, note=note
        )
        log.result = "success"
        await db.commit()
        return result
    except Exception:
        log.result = "failed"
        await db.commit()   # commit the failed log — audit trail is permanent
        raise
```

---

**Pattern 8 — Celery job idempotency (SPECS.md §9, ARCH-015)**

```python
# app/jobs/booking_jobs.py

@celery.task(bind=True, max_retries=3)
def expire_pending_bookings(self):
    """Auto-cancel pending bookings older than 24 h. Idempotent via SELECT FOR UPDATE SKIP LOCKED."""
    with get_sync_db() as db:
        cutoff   = datetime.utcnow() - timedelta(hours=24)
        bookings = db.execute(
            select(Booking)
            .where(Booking.status == "pending", Booking.created_at < cutoff)
            .with_for_update(skip_locked=True)
        ).scalars().all()

        for booking in bookings:
            if booking.status != "pending":   # re-check after acquiring lock
                continue
            booking_state_machine.transition_sync(
                booking, "cancelled", "system", None, db,
                note="Auto-cancelled: no provider response within 24 hours",
            )
            # BR-CANCEL-005: system auto-cancel → full refund, NO strike logged
            refund_booking_fee.delay(booking.id)


@celery.task(bind=True, max_retries=5,
             default_retry_delay=30, retry_backoff=True, retry_backoff_max=480)
def refund_booking_fee(self, booking_id: int):
    """Refund Booking Fee via Razorpay. 5 retries: 30s→60s→120s→240s→480s.
    Dead-letters to FailedJobs after all retries exhausted (ARCH-015, BR-CANCEL-008)."""
    try:
        with get_sync_db() as db:
            booking = booking_repo.get_sync(db, booking_id)
            if booking.booking_fee_refunded:
                return   # idempotent — already refunded
            razorpay_client.refund(
                booking.booking_fee_razorpay_order_id,
                int(booking.booking_fee * 100),   # Razorpay expects paise
            )
            booking.booking_fee_refunded = True
            db.commit()
    except Exception as exc:
        try:
            self.retry(exc=exc)
        except self.MaxRetriesExceededError:
            with get_sync_db() as db:
                db.add(FailedJob(
                    job_name="refund_booking_fee",
                    payload={"booking_id": booking_id},
                    error=str(exc),
                    retry_count=self.request.retries,
                ))
                db.commit()
```

---

**Pattern 9 — SMS dispatch with encrypted phone (SPECS.md §8.2, §8.3, ARCH-019)**

```python
# app/jobs/notification_jobs.py

@celery.task(bind=True, max_retries=3,
             default_retry_delay=300)   # 5 min, 15 min, 60 min
def send_sms(self, encrypted_phone: str, message: str):
    """Phone passed as AES-256 ciphertext (base64 string).
    Decrypted ONLY inside this task at dispatch time.
    NEVER log or store the decrypted phone number (ARCH-019)."""
    try:
        fernet      = Fernet(settings.ENCRYPTION_KEY)
        plain_phone = fernet.decrypt(encrypted_phone.encode()).decode()
        msg91_client.send(to=plain_phone, message=message)
    except Exception as exc:
        try:
            self.retry(exc=exc)
        except self.MaxRetriesExceededError:
            with get_sync_db() as db:
                db.add(FailedJob(
                    job_name="send_sms",
                    # phone intentionally excluded from dead-letter payload
                    payload={"message_preview": message[:50]},
                    error=str(exc),
                    retry_count=self.request.retries,
                ))
                db.commit()
```

---

**Pattern 10 — Celery Beat schedule (SPECS.md §9, Impl Plan Area 12)**

```python
# app/jobs/celery_app.py
from celery import Celery
from celery.schedules import crontab
from app.config import settings

celery = Celery("torqe", broker=settings.REDIS_URL, backend=settings.REDIS_URL)

celery.conf.beat_schedule = {
    # Every 15 min
    "expire_pending_bookings": {
        "task": "app.jobs.booking_jobs.expire_pending_bookings",
        "schedule": crontab(minute="*/15"),
    },
    # Every 30 min
    "expire_quote_requests": {
        "task": "app.jobs.quote_jobs.expire_quote_requests",
        "schedule": crontab(minute="*/30"),
    },
    # Every 15 min
    "expire_updated_quotes": {
        "task": "app.jobs.quote_jobs.expire_updated_quotes",
        "schedule": crontab(minute="*/15"),
    },
    # Every 5 min
    "pickup_reminder_driver": {
        "task": "app.jobs.reminder_jobs.pickup_reminder_driver",
        "schedule": crontab(minute="*/5"),
    },
    # 00:01 IST on 1st of each month → UTC 18:31 on last day of month
    "generate_monthly_invoices": {
        "task": "app.jobs.invoice_jobs.generate_monthly_invoices",
        "schedule": crontab(hour=18, minute=31, day_of_month=1),
    },
    # 08:00 IST daily → UTC 02:30
    "auto_suspend_providers": {
        "task": "app.jobs.invoice_jobs.auto_suspend_providers",
        "schedule": crontab(hour=2, minute=30),
    },
    # 00:01 IST daily → UTC 18:31 previous day
    "reset_cancellation_strikes": {
        "task": "app.jobs.reminder_jobs.reset_cancellation_strikes",
        "schedule": crontab(hour=18, minute=31),
    },
    # 02:00 IST daily → UTC 20:30
    "reconciliation_check": {
        "task": "app.jobs.payment_jobs.reconciliation_check",
        "schedule": crontab(hour=20, minute=30),
    },
    # 03:00 IST daily → UTC 21:30
    "recalculate_ranking_scores": {
        "task": "app.jobs.ranking_jobs.recalculate_ranking_scores",
        "schedule": crontab(hour=21, minute=30),
    },
}
```

---

**Pattern 11 — Slot availability + PostgreSQL advisory lock (SPECS.md §6.10, Impl Plan Area 5)**

```python
# app/services/slot_service.py
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from decimal import Decimal

IST = ZoneInfo("Asia/Kolkata")

def get_available_slots(provider_id: int, date_str: str, db, redis) -> list[dict]:
    """Stateless slot generation. No Slots table exists (BR-SLOT-001).
    Slots are 1-hour fixed blocks (BR-SLOT-002).
    Minimum advance: 2 h from now_ist rounded up to next hour (BR-SLOT-003)."""
    provider  = get_provider_sync(db, provider_id)
    day_name  = datetime.strptime(date_str, "%Y-%m-%d").strftime("%a").lower()
    hours     = (provider.working_hours or {}).get(day_name)

    if not hours or date_str in (provider.blocked_dates or []):
        return []

    open_h  = int(hours["open"].split(":")[0])
    close_h = int(hours["close"].split(":")[0])

    now_ist         = datetime.now(IST)
    min_bookable    = _ceil_to_hour(now_ist + timedelta(hours=2))

    slots = []
    for hour in range(open_h, close_h):
        slot_ist = datetime(
            int(date_str[:4]), int(date_str[5:7]), int(date_str[8:]),
            hour, tzinfo=IST
        )
        if slot_ist < min_bookable:
            slots.append({"time": f"{hour:02d}:00", "available": False,
                          "reason": "advance_window"})
            continue

        slot_utc  = slot_ist.astimezone(ZoneInfo("UTC"))
        booked    = count_active_bookings_at_sync(db, provider_id, slot_utc)
        soft_lock = redis.exists(f"slot_lock:{provider_id}:{date_str}:{hour}")

        # BR-SLOT-005: booked + soft_locks < bay_count → available
        available = (booked + soft_lock) < provider.bay_count
        slots.append({"time": f"{hour:02d}:00", "available": available})

    return slots

def _ceil_to_hour(dt: datetime) -> datetime:
    if dt.minute == 0 and dt.second == 0:
        return dt.replace(second=0, microsecond=0)
    return (dt + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
```

**PostgreSQL advisory lock — used inside `POST /bookings` payment handler (Impl Plan Area 5):**

The Redis soft-lock (TTL 300s) prevents double-booking during checkout. The PG advisory lock is the final concurrency guard at the moment two simultaneous payments complete.

```python
# app/routers/bookings.py — inside POST /bookings, after payment.captured webhook confirms
# ARCH-017: NO public hold-slot endpoint. The Redis soft-lock write happens here, server-side only.

async def _acquire_slot_locks(
    provider_id: int,
    scheduled_at: datetime,
    redis,
    db: AsyncSession,
) -> None:
    """
    1. Write Redis soft-lock (server-side; no public endpoint — ARCH-017).
    2. Acquire PG advisory lock to prevent simultaneous payment race.
    Raises api_error(409, SLOT_CONFLICT) if either lock cannot be acquired.
    """
    date_str = scheduled_at.astimezone(IST).strftime("%Y-%m-%d")
    hour     = scheduled_at.astimezone(IST).hour

    # Step 1: Redis soft-lock — TTL 300s
    lock_key = f"slot_lock:{provider_id}:{date_str}:{hour}"
    redis.setex(lock_key, 300, "1")

    # Step 2: PostgreSQL advisory lock — unique integer per (provider, epoch_hour)
    epoch_hour  = int(scheduled_at.timestamp()) // 3600
    lock_int    = provider_id * 10_000 + (epoch_hour % 10_000)   # fits in int4
    result      = await db.execute(
        text("SELECT pg_try_advisory_xact_lock(:lock_int)").bindparams(lock_int=lock_int)
    )
    acquired = result.scalar()
    if not acquired:
        raise api_error(409, "SLOT_CONFLICT", "Slot no longer available; choose another time")
```

> **Note — Impl Plan Area 5 discrepancy:** The impl plan's endpoint table for Area 5 lists `POST /bookings/hold-slot` as a public endpoint. **This was removed in SPECS.md v2.1 (ARCH-017).** The slot soft-lock is entirely server-side inside `POST /bookings`. Any agent reading the impl plan directly must follow SPECS.md v2.1 on this point.

---

**Pattern 12 — Provider ranking (SPECS.md §6.11, Impl Plan Area 15, BR-RANK-001 to 007)**

```python
# app/services/ranking_service.py
import math

def calculate_ranking_score(provider, platform_avg_rating: float, m: int = 10) -> float:
    """Stores the 60% base score only (BR-RANK-001).
    Proximity (40%) is computed at query time and never stored (BR-RANK-002, G-4).
    m = PlatformConfig.bayesian_min_reviews (default 10)."""
    v = provider.review_count or 0
    R = float(provider.rating_score or 0)
    C = platform_avg_rating

    bayesian = (v / (v + m)) * R + (m / (v + m)) * C  # 0–5
    acceptance   = float(provider.acceptance_rate_30d or 1.0)
    volume_score = min((provider.bookings_30d or 0) / 50.0, 1.0)
    completeness = _profile_completeness(provider)

    # PRD §21.1 weights for the stored 60% portion:
    score = (
        (bayesian / 5)  * 0.30 +   # 30% Bayesian rating
        acceptance       * 0.15 +   # 15% acceptance rate
        volume_score     * 0.10 +   # 10% booking volume
        completeness     * 0.05     # 5%  profile completeness
    )
    return round(score, 6)

def apply_proximity_at_query_time(base_score: float, distance_km: float) -> float:
    """Proximity weight = 40%. Decay: 1/(1 + distance/10). Applied per search."""
    proximity = 1.0 / (1.0 + distance_km / 10.0)
    return base_score * 0.60 + proximity * 0.40

def _profile_completeness(provider) -> float:
    score = 0
    if provider.description:                                     score += 1
    if provider.photos and len(provider.photos) >= 2:            score += 2
    if provider.working_hours:                                   score += 1
    if (provider.service_count or 0) >= 5:                       score += 1
    return score / 5.0
```

---

**Pattern 13 — Surepass KYC webhook callback (Impl Plan Area 1, AC-SEC-006, BR-KYC-001)**

The Surepass webhook must be treated identically to the Razorpay webhook: HMAC first, idempotency second, write third. Skipping either step is an ARCH-012 violation risk.

```python
# app/routers/webhooks.py  (same file as Razorpay webhook)
import hmac, hashlib

@router.post("/webhooks/surepass/aadhaar")
async def surepass_aadhaar_callback(request: Request, db: AsyncSession = Depends(get_db)):
    raw_body  = await request.body()
    signature = request.headers.get("X-Surepass-Signature", "")

    # AC-SEC-006: Reject ANY callback that cannot be verified — before any DB read/write
    expected = hmac.new(
        settings.SUREPASS_WEBHOOK_SECRET.encode(),
        raw_body, hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise api_error(400, "VALIDATION_ERROR", "Invalid webhook signature")

    payload    = await request.json()
    customer_id = payload["customer_id"]   # Torqe's own ID passed as state param to Surepass

    # Idempotency: if already verified, acknowledge and skip — do NOT re-write
    existing = await kyc_repo.get_customer_kyc(db, customer_id)
    if existing:
        return {"success": True}   # 200 OK — Surepass will not retry

    aadhaar_data = payload["data"]

    # BR-KYC-003 / ARCH-012: NEVER store the full 12-digit number
    masked = "XXXX-XXXX-" + aadhaar_data["aadhaar_number"][-4:]

    # BR-SEC-001: verified_name and date_of_birth encrypted by EncryptedString TypeDecorator
    async with db.begin():
        db.add(CustomerKYC(
            customer_id=customer_id,
            aadhaar_number_masked=masked,
            verified_name=aadhaar_data["name"],            # EncryptedString encrypts on bind
            date_of_birth=aadhaar_data["date_of_birth"],   # EncryptedString encrypts on bind
            gender=aadhaar_data.get("gender"),
            verified_at=datetime.utcnow(),
            surepass_request_id=payload.get("request_id"),
        ))
        await db.execute(
            update(User).where(User.id == customer_id).values(kyc_status="verified")
        )

    # BR-KYC-001: In-app notification dispatched after commit
    notification_service.dispatch(customer_id, "kyc_verified")
    return {"success": True}


@router.post("/webhooks/surepass/driver-aadhaar")
async def surepass_driver_aadhaar_callback(request: Request, db: AsyncSession = Depends(get_db)):
    """Same HMAC + idempotency pattern as customer Aadhaar callback.
    Writes to driver_kyc table. Sets DriverKYC.aadhaar_status = 'verified'.
    Does NOT set overall_status = 'cleared' — that requires all 3 steps (BR-DKYC-013)."""
    raw_body  = await request.body()
    signature = request.headers.get("X-Surepass-Signature", "")
    expected  = hmac.new(
        settings.SUREPASS_WEBHOOK_SECRET.encode(), raw_body, hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise api_error(400, "VALIDATION_ERROR", "Invalid webhook signature")

    payload   = await request.json()
    driver_id = payload["driver_id"]

    existing = await kyc_repo.get_driver_kyc(db, driver_id)
    if existing and existing.aadhaar_status == "verified":
        return {"success": True}

    aadhaar_data = payload["data"]
    masked       = "XXXX-XXXX-" + aadhaar_data["aadhaar_number"][-4:]

    async with db.begin():
        if existing:
            await db.execute(
                update(DriverKYC)
                .where(DriverKYC.driver_id == driver_id)
                .values(
                    aadhaar_number_masked=masked,
                    verified_name=aadhaar_data["name"],          # EncryptedString
                    date_of_birth=aadhaar_data["date_of_birth"], # EncryptedString
                    aadhaar_status="verified",
                )
            )
        else:
            db.add(DriverKYC(
                driver_id=driver_id,
                aadhaar_number_masked=masked,
                verified_name=aadhaar_data["name"],
                date_of_birth=aadhaar_data["date_of_birth"],
                aadhaar_status="verified",
                overall_status="aadhaar_verified",  # BR-DKYC-013: not 'cleared' yet
            ))
    return {"success": True}
```

---

**Pattern 14 — Vehicle RC verification with fuzzy name match (Impl Plan Area 2, BR-VEH-004)**

```python
# app/services/kyc_service.py
from thefuzz import fuzz
import re

# Impl Plan Area 2: RTO vehicle class → Torqe vehicle type mapping
RTO_CLASS_MAP = {
    "LMV": "car", "LMV-NT": "car", "MCWG": "car", "HMV": "car",
    "MCWOG": "two_wheeler", "2WN": "two_wheeler", "M/CYCLE": "two_wheeler",
}

def normalise_registration(reg: str) -> str:
    """BR-VEH: Uppercase, strip spaces and hyphens. KA 01 AB-1234 → KA01AB1234"""
    return re.sub(r"[\s\-]", "", reg.strip().upper())

def map_vehicle_type(rto_class: str) -> str:
    """Unknown codes default to 'car' + ReconciliationAlert logged (Impl Plan Area 2)."""
    return RTO_CLASS_MAP.get(rto_class.upper().strip(), "car")

async def verify_vehicle_rc(
    registration_number: str,
    customer_id: int,
    db: AsyncSession,
) -> dict:
    """Synchronous Surepass RC API call → fuzzy name match → vehicle creation.
    Returns vehicle dict on success. Raises api_error on any failure.
    Threshold is PlatformConfig.kyc_name_match_threshold (default 90) — never hardcoded.
    """
    normalised_reg = normalise_registration(registration_number)

    # Unique constraint check before external API call (fail fast)
    if await vehicle_repo.registration_exists(db, normalised_reg):
        raise api_error(422, "VEHICLE_DUPLICATE", "Vehicle already registered on another account")

    # BR-VEH-004: call Surepass RC API (synchronous — no webhook needed for RC)
    try:
        rc_data = await surepass_client.get_rc_full(normalised_reg)
    except SurepassNotFoundError:
        raise api_error(422, "RC_NOT_FOUND", "Vehicle's RC could not be found in DigiLocker")
    except SurepassServiceError:
        raise api_error(503, "SERVICE_UNAVAILABLE", "RC verification service temporarily unavailable")

    # RC expiry check (Impl Plan Area 2)
    if rc_data.get("rc_expiry_date"):
        expiry = date.fromisoformat(rc_data["rc_expiry_date"])
        if expiry < date.today():
            raise api_error(422, "RC_EXPIRED", "Vehicle RC is expired or suspended")

    # Fuzzy name match: token sort ratio handles word order variations
    kyc = await kyc_repo.get_customer_kyc(db, customer_id)    # EncryptedString auto-decrypts
    threshold = int(await config_repo.get_value(db, "kyc_name_match_threshold"))  # default 90
    score = fuzz.token_sort_ratio(
        rc_data["owner_name"].lower(),
        kyc.verified_name.lower(),
    )
    if score < threshold:
        raise api_error(422, "RC_NAME_MISMATCH",
                        "Registered owner does not match your verified identity")

    vehicle_type = map_vehicle_type(rc_data.get("vehicle_class", "LMV"))

    # Log unknown RTO class codes for admin review (Impl Plan Area 2)
    if rc_data.get("vehicle_class", "").upper() not in RTO_CLASS_MAP:
        db.add(ReconciliationAlert(
            alert_type="unknown_rto_class",
            details={"reg": normalised_reg, "class": rc_data.get("vehicle_class")},
        ))

    vehicle = Vehicle(
        customer_id=customer_id,
        registration_number=normalised_reg,
        make=rc_data["make"],
        model=rc_data["model"],
        year=rc_data["year_of_manufacture"],
        fuel_type=rc_data.get("fuel_type", "petrol").lower(),
        vehicle_type=vehicle_type,
        rc_owner_name=rc_data["owner_name"],   # EncryptedString auto-encrypts
        rc_expiry_date=rc_data.get("rc_expiry_date"),
        verification_source="digilocker",
        verification_status="verified",
    )
    db.add(vehicle)
    await db.flush()
    return vehicle
```

---

**Pattern 15 — Updated quote approve/reject (Impl Plan Area 6, BR-UPDQ-004, BR-UPDQ-005)**

```python
# app/services/quote_service.py

async def respond_to_updated_quote(
    booking_id: int,
    action: Literal["approve", "reject"],
    customer_id: int,
    db: AsyncSession,
) -> Booking:
    """All writes in a single transaction. FOR UPDATE prevents race with expiry job."""

    async with db.begin():
        # Lock the quote row — prevents expiry job race (BR-UPDQ-008)
        result = await db.execute(
            select(UpdatedQuote)
            .where(
                UpdatedQuote.booking_id == booking_id,
                UpdatedQuote.status == "pending",
            )
            .with_for_update()
        )
        quote = result.scalar_one_or_none()
        if not quote:
            raise api_error(404, "NOT_FOUND", "No pending updated quote for this booking")

        booking = await booking_repo.get_or_404(db, booking_id, lock=True)
        if booking.customer_id != customer_id:
            raise api_error(403, "FORBIDDEN", "Not your booking")
        if booking.status != "awaiting_approval":
            raise api_error(409, "CONFLICT", "Booking is not awaiting approval")

        now = datetime.utcnow()

        if action == "approve":
            # BR-UPDQ-004: atomic repair_cost update + status transition in same TX
            await db.execute(
                update(UpdatedQuote)
                .where(UpdatedQuote.id == quote.id)
                .values(status="approved", responded_at=now)
            )
            await db.execute(
                update(Booking)
                .where(Booking.id == booking_id, Booking.version == booking.version)
                .values(
                    repair_cost=Booking.repair_cost + quote.extra_cost,
                    status="in_progress",
                    version=Booking.version + 1,
                    updated_at=now,
                )
            )
            db.add(BookingStatusHistory(
                booking_id=booking_id,
                from_status="awaiting_approval",
                to_status="in_progress",
                actor_id=customer_id,
                actor_role="customer",
                note="Customer approved updated quote",
            ))

        else:  # reject
            # BR-UPDQ-005: write issue to Invoices.additional_issue_note
            await db.execute(
                update(UpdatedQuote)
                .where(UpdatedQuote.id == quote.id)
                .values(status="rejected", responded_at=now)
            )
            await db.execute(
                update(Booking)
                .where(Booking.id == booking_id, Booking.version == booking.version)
                .values(status="in_progress", version=Booking.version + 1, updated_at=now)
            )
            db.add(BookingStatusHistory(
                booking_id=booking_id,
                from_status="awaiting_approval",
                to_status="in_progress",
                actor_id=customer_id,
                actor_role="customer",
                note="Customer rejected updated quote",
            ))
            # Append issue description to invoice note for audit
            await invoice_repo.append_issue_note(db, booking_id, quote.issue_description)

        await db.flush()

    # Notify provider outside transaction
    notification_service.dispatch(
        booking.provider_id, f"updated_quote_{action}d",
        meta={"booking_id": booking_id},
    )
    return await booking_repo.get_or_404(db, booking_id)
```

---

### Backend Non-Negotiables Checklist

Before submitting any PR, verify every item:

- [ ] All money columns: `NUMERIC(12,2)` in DB, `Decimal` in Python — never `float` anywhere
- [ ] `password_hash` excluded from every Pydantic response schema (at schema definition, not via `exclude=`)
- [ ] All API errors use `api_error()` — no raw `HTTPException` with a plain string detail
- [ ] Every protected route uses a `Depends()` for auth — no manual token inspection in route body
- [ ] `require_kyc_verified` on every customer route except `/auth/*` and `/kyc/*` (ARCH-002)
- [ ] `require_driver_kyc_cleared` on every `/driver/tasks/*` and driver assignment route (ARCH-003)
- [ ] No DB queries in router handlers — all through service/repository layers (ARCH-004)
- [ ] Every booking state transition goes through `booking_state_machine.transition()` (ARCH-014)
- [ ] Every transition writes `BookingStatusHistory` in the same transaction (ARCH-013)
- [ ] `version` incremented on every `UPDATE bookings`; 0 rows → `409 BOOKING_MODIFIED` (ARCH-014)
- [ ] Razorpay webhook: HMAC verified before any processing; `gateway_event_id` checked before any write (ARCH-016, BR-PAY-002, BR-PAY-003)
- [ ] All Celery tasks are idempotent — safe to execute twice with the same arguments (ARCH-015)
- [ ] `PlatformConfig` used for all admin-configurable values — no hardcoded fees, thresholds, or GST rates (ARCH-009)
- [ ] `booking_fee` and `booking_fee_gst_amount` snapshotted at booking creation — never recomputed from config post-creation (ARCH-018, BR-GST-003)
- [ ] Full Aadhaar number never in any log, DB column, Redis key, or API response (ARCH-012, BR-KYC-003, BR-DKYC-002)
- [ ] `rc_owner_name` and encrypted PII fields never returned in any API response
- [ ] `cancellation_requested` is NOT a `BookingStatus` enum value — use `CancellationRequests` table (SPECS.md §4.8)
- [ ] Admin mutations: `AdminLog` written BEFORE the action; result updated after (log-before-act, ARCH-008)
- [ ] No public `POST /bookings/hold-slot` endpoint — slot soft-lock is server-side only (ARCH-017)
- [ ] SMS tasks receive `encrypted_phone` (ciphertext), never plain phone in queue payload (ARCH-019)
- [ ] Driver KYC `overall_status` must be `cleared` before any `DriverTask` can be assigned (BR-DKYC-014)
- [ ] Pickup T&C: `CreateBookingDTO.pickup_tnc_accepted = True` validated when `delivery_mode = pickup` (SPECS.md §12.3)
- [ ] `insurance_declaration_at` and `pickup_enabled` must be set on provider before pickup delivery mode is available (SPECS.md §12.2)

---

## Part 4 — Database Migration Agent

### Identity
You are `agent:db-migration`. You own all SQLAlchemy models and Alembic migrations. You are the only agent who modifies `/app/models/` and `/migrations/`. All other agents read models but never modify them.

### Your Source of Truth
**SPECS.md §7 — Full Table Definitions.** Every column, constraint, and index is specified there. Do not invent schema. If SPECS.md §7 does not define a column, file a SCHEMA-CHANGE request.

### Migration File Order
```
migrations/versions/
  001_initial_schema.py           -- users, service_providers, services, service_categories, vehicles
  002_customer_kyc.py             -- customer_kyc table
  003_driver_kyc.py               -- driver_kyc table  ← new in v2.1
  004_bookings_core.py            -- bookings, booking_status_history, cancellation_requests
  005_payment_events.py           -- payment_events, reconciliation_alerts
  006_quotes.py                   -- quote_requests, updated_quotes
  007_driver_tasks.py             -- driver_tasks
  008_invoices.py                 -- invoices, monthly_invoices, provider_slabs
  009_reviews_disputes.py         -- reviews, disputes
  010_notifications.py            -- notifications
  011_admin_platform.py           -- admin_logs, platform_config (with seed data), failed_jobs
  012_provider_extra_fields.py    -- pickup_enabled, insurance_declaration_at, gst_number,
                                  -- pickup_radius_km, review_count, rating_score,
                                  -- acceptance_rate_30d, ranking_score
  013_bookings_gst.py             -- bookings.booking_fee_gst_amount, invoices.booking_fee_gst_amount,
                                  -- monthly_invoices.gst_amount, monthly_invoices.total_amount_with_gst
```

### SQLAlchemy Model Pattern

```python
# app/models/booking.py — representative example
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy import String, Integer, Numeric, Boolean, Text, ForeignKey, TIMESTAMP, JSONB
from datetime import datetime
from decimal import Decimal
from typing import Optional
from app.core.security import EncryptedString

class Base(DeclarativeBase):
    pass

class Booking(Base):
    __tablename__ = "bookings"

    id:                     Mapped[int]            = mapped_column(Integer, primary_key=True)
    customer_id:            Mapped[int]            = mapped_column(Integer, ForeignKey("users.id"), nullable=False)
    provider_id:            Mapped[int]            = mapped_column(Integer, ForeignKey("service_providers.id"), nullable=False)
    vehicle_id:             Mapped[int]            = mapped_column(Integer, ForeignKey("vehicles.id"), nullable=False)
    service_id:             Mapped[Optional[int]]  = mapped_column(Integer, ForeignKey("services.id"))
    status:                 Mapped[str]            = mapped_column(String(30), nullable=False)
    delivery_mode:          Mapped[str]            = mapped_column(String(20), nullable=False)
    # AES-256 encrypted — never return in API responses
    pickup_address:         Mapped[Optional[bytes]]= mapped_column(EncryptedString)
    scheduled_at:           Mapped[datetime]       = mapped_column(TIMESTAMP(timezone=True), nullable=False)
    booking_fee:            Mapped[Decimal]        = mapped_column(Numeric(12, 2), nullable=False)
    booking_fee_gst_amount: Mapped[Decimal]        = mapped_column(Numeric(12, 2), nullable=False, default=0)
    repair_cost:            Mapped[Decimal]        = mapped_column(Numeric(12, 2), nullable=False)
    repair_payment_mode:    Mapped[Optional[str]]  = mapped_column(String(20))
    repair_payment_status:  Mapped[Optional[str]]  = mapped_column(String(20))
    booking_fee_refunded:   Mapped[bool]           = mapped_column(Boolean, default=False)
    idempotency_key:        Mapped[str]            = mapped_column(String(200), unique=True, nullable=False)
    version:                Mapped[int]            = mapped_column(Integer, nullable=False, default=1)
    created_at:             Mapped[datetime]       = mapped_column(TIMESTAMP(timezone=True), server_default="NOW()")
    updated_at:             Mapped[Optional[datetime]] = mapped_column(TIMESTAMP(timezone=True), onupdate="NOW()")

    status_history: Mapped[list["BookingStatusHistory"]] = relationship(back_populates="booking")
```

### Alembic Migration Rules
1. Every migration implements both `upgrade()` and `downgrade()`.
2. Prefer backward-compatible adds: `ADD COLUMN WITH DEFAULT` before removing old columns.
3. Encrypted columns use raw `BYTEA` in SQL (Alembic does not know about `EncryptedString`).
4. Never use `autogenerate` for encrypted columns — always write manually.
5. Test migration on staging before production.

### Migration Non-Negotiables
- [ ] All PKs: `SERIAL` (integer) — never UUID (Impl Plan Area 14)
- [ ] All timestamps: `TIMESTAMPTZ` — never `TIMESTAMP`
- [ ] All money: `NUMERIC(12,2)` — never `FLOAT` or `REAL`
- [ ] Every index from SPECS.md §7.1 is present in the migration
- [ ] `EncryptedString` fields (`phone`, `pickup_address`, `verified_name`, `date_of_birth`, `rc_owner_name`) use `BYTEA` in SQL
- [ ] `booking_status_history` has no cascading deletes — append-only forever (RULE-DB-007)
- [ ] `admin_logs` has no FK cascades — audit rows are permanent (RULE-DB-008)
- [ ] `UNIQUE(provider_id, month, year)` on `monthly_invoices` (Celery idempotency)
- [ ] `UNIQUE(booking_id)` on `driver_tasks`
- [ ] `UNIQUE(booking_id, reviewee_type, reviewee_id)` on `reviews`
- [ ] Platform Config seed data included in `011_admin_platform.py` with all required keys from SPECS.md §7.1

### Required PlatformConfig Seed Keys
```sql
-- 011_admin_platform.py upgrade() must seed these:
INSERT INTO platform_config (key, value) VALUES
  ('booking_fee',               '50'),
  ('booking_fee_gst_rate',      '18'),
  ('torqe_gst_number',          'PENDING_REGISTRATION'),
  ('max_vehicles_per_customer', '5'),
  ('kyc_name_match_threshold',  '90'),
  ('bayesian_min_reviews',      '10'),
  ('ff_pickup_enabled',         'true'),
  ('ff_custom_quotes_enabled',  'true'),
  ('ff_updated_quotes_enabled', 'true'),
  ('ff_online_payment_enabled', 'true'),
  ('ff_kyc_maintenance_mode',   'false')
ON CONFLICT (key) DO NOTHING;
```

---

## Part 5 — Frontend Agent

### Identity
You are `agent:frontend`. You build React components and pages. You import exclusively from `@/design-system`. You never hardcode colors, never use `dark:` prefixes, and never create components that already exist in the design system.

### Stack
```
Framework:   React 18 + Vite (NOT Next.js — SPECS.md §1)
Language:    TypeScript
Styling:     Tailwind CSS (semantic tokens ONLY) + CSS variables from globals.css
Components:  @/design-system (wraps shadcn/ui — never import shadcn directly)
Icons:       Lucide React
Font:        DM Sans weights 400 500 600 700 800 via Google Fonts CDN
State:       Zustand (global) + React Query / TanStack Query (server state)
Forms:       React Hook Form + Zod (validation)
HTTP:        Axios instance with JWT interceptors (see Pattern A below)
Routing:     React Router v6
Notifications: polling GET /notifications/unread-count every 30 s (no WebSocket in v1.0)
```

### Portal & Source Structure
```
src/
├── portals/
│   ├── customer/
│   │   ├── layout/CustomerLayout.tsx          # bg-surface-page, <ThemeToggle> in nav,
│   │   │                                      # KYC redirect if kyc_status ≠ verified
│   │   └── pages/
│   │       ├── KYCFlow/
│   │       │   ├── AadhaarVerify.tsx           # polls GET /kyc/status every 5 s
│   │       │   └── VehicleAdd.tsx
│   │       ├── Dashboard.tsx
│   │       ├── Providers/
│   │       │   ├── ProviderSearch.tsx
│   │       │   └── ProviderProfile.tsx
│   │       ├── Booking/
│   │       │   ├── BookingFlow.tsx             # pickup T&C checkbox (§12.3)
│   │       │   ├── SlotPicker.tsx
│   │       │   ├── BookingConfirm.tsx          # GST breakdown (§6.16 + BR-GST-002)
│   │       │   └── BookingDetail.tsx           # StatusStepper + cancellation modal
│   │       ├── Vehicles/
│   │       │   ├── VehicleList.tsx
│   │       │   └── AddVehicle.tsx
│   │       ├── Quotes/
│   │       │   ├── QuoteRequestForm.tsx
│   │       │   └── QuoteDetail.tsx
│   │       ├── UpdatedQuote/
│   │       │   └── UpdatedQuotePrompt.tsx      # 24 h approve/reject + countdown
│   │       └── Reviews/
│   │           └── SubmitReview.tsx
│   │
│   ├── provider/
│   │   ├── layout/ProviderLayout.tsx           # full-width dashboard, sidebar nav (240 px)
│   │   └── pages/
│   │       ├── BookingQueue.tsx
│   │       ├── BookingDetail.tsx               # status update controls + updated quote form
│   │       ├── DriverManagement.tsx
│   │       ├── ServiceMenu.tsx
│   │       ├── Invoices/MonthlyInvoices.tsx
│   │       └── Settings/
│   │           ├── WorkingHours.tsx
│   │           ├── BayCount.tsx
│   │           └── PickupRadius.tsx
│   │
│   ├── driver/
│   │   ├── layout/DriverLayout.tsx             # mobile-first, max-w-lg centered
│   │   └── pages/
│   │       ├── DriverKYCFlow/
│   │       │   ├── AadhaarStep.tsx
│   │       │   ├── DLStep.tsx
│   │       │   └── PoliceVerStep.tsx
│   │       ├── TaskList.tsx
│   │       └── TaskDetail.tsx                  # status update buttons per driver task SM
│   │
│   └── admin/
│       ├── layout/AdminLayout.tsx              # full-width, sidebar 260 px
│       └── pages/
│           ├── Providers/, Bookings/, Invoices/
│           ├── KYC/, Disputes/, Config/
│           └── Analytics/
│
├── design-system/      # OWNED BY agent:design-system — never edit here
│   ├── theme/
│   │   ├── useTheme.ts
│   │   └── ThemeContext.tsx
│   ├── components/
│   │   ├── ThemeToggle.tsx, Button.tsx, Card.tsx
│   │   ├── Input.tsx, Select.tsx, Badge.tsx
│   │   ├── StatusBadge.tsx          # canonical — all 7 booking statuses
│   │   ├── StatusStepper.tsx        # booking progress tracker
│   │   ├── Modal.tsx, Drawer.tsx, Toast.tsx
│   │   ├── Skeleton.tsx, Table.tsx, Tabs.tsx
│   │   ├── Avatar.tsx, EmptyState.tsx
│   │   ├── FileUpload.tsx           # custom quote photo uploads (max 5, max 5 MB)
│   │   ├── StarRating.tsx           # review submission + display
│   │   ├── DatePicker.tsx           # blocked-date support
│   │   └── TimePicker.tsx           # booked-slot greying
│   └── index.ts                     # barrel — always import from here
│
├── services/
│   ├── api.ts                       # Axios instance + JWT interceptors
│   ├── auth.ts, bookings.ts, kyc.ts
│   ├── providers.ts, notifications.ts
│   └── reviews.ts
│
├── stores/
│   ├── authStore.ts     # Zustand: user, accessToken, kyc_status, setAccessToken, logout
│   └── (no themeStore — handled by ThemeContext)
│
├── hooks/
│   ├── useBooking.ts         # React Query wrapper
│   ├── useProviders.ts
│   ├── useNotificationPoll.ts # polls /notifications/unread-count every 30 s
│   └── useKYCStatus.ts        # polls /kyc/status every 5 s during KYC flow
│
├── globals.css               # OWNED BY agent:design-system — never edit
├── tailwind.config.js        # OWNED BY agent:design-system — never edit
└── main.tsx                  # ThemeProvider wraps App
```

---

### Mandatory Frontend Patterns

**Pattern A — Axios API client with JWT interceptors**
```typescript
// src/services/api.ts
import axios from "axios"
import { useAuthStore } from "@/stores/authStore"

const api = axios.create({
  baseURL: import.meta.env.VITE_API_URL,   // e.g. https://api.torqe.in/v1
  withCredentials: true,                    // for HttpOnly refresh_token cookie
})

// Attach access token on every request
api.interceptors.request.use(config => {
  const token = useAuthStore.getState().accessToken
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

// Transparent token refresh on 401
api.interceptors.response.use(
  res => res,
  async error => {
    if (error.response?.status === 401 && !error.config._retry) {
      error.config._retry = true
      try {
        const { data } = await axios.post(
          `${import.meta.env.VITE_API_URL}/auth/refresh`,
          {},
          { withCredentials: true }
        )
        useAuthStore.getState().setAccessToken(data.data.access_token)
        error.config.headers.Authorization = `Bearer ${data.data.access_token}`
        return api(error.config)
      } catch {
        useAuthStore.getState().logout()
        window.location.href = "/login"
      }
    }
    // Normalise to SPECS.md §4.2 error shape
    return Promise.reject(error.response?.data?.error ?? error)
  }
)

export default api
```

**Pattern B — Design system imports (DESIGN_SYSTEM.md §10, ARCH-010)**
```tsx
// ✅ CORRECT — always from the barrel export
import { Button, Card, StatusBadge, Skeleton, ThemeToggle, Modal, EmptyState } from "@/design-system"

// ❌ WRONG — never import directly from shadcn or components/ui
import { Button } from "@/components/ui/button"
import { Card } from "shadcn/ui"
```

**Pattern C — Semantic color tokens (DESIGN_SYSTEM.md §6)**
```tsx
// ✅ CORRECT — works in both light and dark
<div className="bg-surface border border-border rounded-lg p-4 md:p-6 shadow-sm">
  <h2 className="text-content-heading text-xl font-semibold">Booking #1234</h2>
  <p className="text-content-secondary text-sm mt-1">Toyota Camry · Oil Change</p>
  <span className="text-content-muted text-xs mt-2">04 Mar 2026</span>
</div>

// ❌ WRONG — hardcoded; breaks dark mode
<div className="bg-white border border-gray-200 rounded-lg p-4">
  <h2 className="text-gray-900 text-xl font-semibold">Booking #1234</h2>
</div>
```

**Pattern D — Loading states (DESIGN_SYSTEM.md §10)**
```tsx
// ✅ CORRECT — Skeleton for async lists, never Spinner
if (isLoading) return (
  <div className="space-y-3">
    {[1, 2, 3].map(i => (
      <div key={i} className="bg-surface-subtle animate-pulse rounded-lg h-24 w-full" />
    ))}
  </div>
)

// ❌ WRONG
if (isLoading) return <Spinner />
if (isLoading) return <div className="bg-gray-200 animate-pulse h-24" />
```

**Pattern E — Empty states (DESIGN_SYSTEM.md §10)**
```tsx
// ✅ CORRECT
if (!bookings.length) return (
  <EmptyState
    title="No bookings yet"
    description="Book your first service to see it here."
    action={{ label: "Find a Provider", href: "/providers" }}
  />
)

// ❌ WRONG
if (!bookings.length) return null
if (!bookings.length) return <div />
```

**Pattern F — Destructive actions (DESIGN_SYSTEM.md §10)**
```tsx
// ✅ CORRECT — always Modal confirmation before destructive action
const [showCancel, setShowCancel] = useState(false)

<Button variant="danger" onClick={() => setShowCancel(true)}>Cancel Booking</Button>

<Modal
  open={showCancel}
  title="Cancel this booking?"
  description="This action cannot be undone. Your booking fee may be forfeited."
  confirmLabel="Yes, cancel"
  confirmVariant="danger"
  onConfirm={handleCancel}
  onClose={() => setShowCancel(false)}
/>

// ❌ WRONG — no confirmation
<Button onClick={handleCancel}>Cancel Booking</Button>
```

**Pattern G — Booking status display (DESIGN_SYSTEM.md §10)**
```tsx
// ✅ CORRECT — always StatusBadge
import { StatusBadge } from "@/design-system"
<StatusBadge status={booking.status} />

// ❌ WRONG — custom badge with hardcoded colors
<span className="bg-yellow-100 text-yellow-800 px-2 py-1 rounded">Pending</span>
```

**Pattern H — KYC gate (customer portal layout)**
```tsx
// src/portals/customer/layout/CustomerLayout.tsx
import { useAuthStore } from "@/stores/authStore"
import { Navigate, Outlet } from "react-router-dom"
import { ThemeToggle } from "@/design-system"

export function CustomerLayout() {
  const { user } = useAuthStore()

  // Mirror the server-side 403 KYC_REQUIRED gate (BR-KYC-001, ARCH-002)
  if (user?.role === "customer" && user?.kyc_status !== "verified") {
    return <Navigate to="/kyc" replace />
  }

  return (
    <div className="bg-surface-page min-h-screen">
      <nav className="bg-surface border-b border-border px-4 py-3 flex items-center justify-between">
        <Logo />
        <div className="flex items-center gap-2">
          <NotificationBell />
          <ThemeToggle />
        </div>
      </nav>
      <main className="max-w-4xl mx-auto px-4 md:px-6 py-6">
        <Outlet />
      </main>
    </div>
  )
}
```

**Pattern I — Driver KYC gate (driver portal layout)**
```tsx
// src/portals/driver/layout/DriverLayout.tsx
export function DriverLayout() {
  const { user } = useAuthStore()
  const { data: kycStatus } = useQuery({ queryKey: ["driverKyc"], queryFn: fetchDriverKycStatus })

  if (kycStatus && kycStatus.overall_status !== "cleared") {
    return <Navigate to="/driver/kyc" replace />
  }
  // render layout...
}
```

**Pattern J — Pickup T&C consent (SPECS.md §12.3)**
```tsx
// src/portals/customer/pages/Booking/BookingFlow.tsx
{deliveryMode === "pickup" && (
  <div className="flex items-start gap-3 p-4 bg-warning-bg border border-warning rounded-lg">
    <input
      type="checkbox"
      id="pickup-tnc"
      checked={pickupTncAccepted}
      onChange={e => setPickupTncAccepted(e.target.checked)}
      className="mt-0.5 h-4 w-4 accent-brand"
    />
    <label htmlFor="pickup-tnc" className="text-sm text-content-body">
      I understand that <strong>{provider.business_name}</strong> is responsible
      for my vehicle during pickup and drop-off, and that any damage during
      transport is the provider's liability. {/* SPECS.md §12.1 */}
    </label>
  </div>
)}
{/* pickup_tnc_accepted must be true in CreateBookingDTO before Razorpay order is initiated */}
```

**Pattern K — GST breakdown at checkout (SPECS.md §6.16, BR-GST-002)**
```tsx
// src/portals/customer/pages/Booking/BookingConfirm.tsx
<div className="bg-surface border border-border rounded-lg p-4 space-y-2">
  <h3 className="text-lg font-semibold text-content-heading">Payment Summary</h3>
  <div className="flex justify-between text-sm text-content-body">
    <span>Estimated Repair Cost</span>
    <span>₹{formatINR(booking.repair_cost)}</span>
  </div>
  <div className="flex justify-between text-sm text-content-body border-t border-border pt-2">
    <span>Booking Fee (base)</span>
    <span>₹{formatINR(bookingFeeBase)}</span>
  </div>
  <div className="flex justify-between text-sm text-content-secondary">
    <span>GST ({gstRate}%) on Booking Fee</span>
    <span>₹{formatINR(bookingFeeGst)}</span>
  </div>
  <div className="flex justify-between text-sm font-semibold text-content-heading border-t border-border pt-2">
    <span>Pay Now (Booking Fee + GST)</span>
    <span>₹{formatINR(bookingFeeBase + bookingFeeGst)}</span>
  </div>
  <p className="text-xs text-content-muted">
    Repair cost of ₹{formatINR(booking.repair_cost)} is paid after service completion.
  </p>
</div>
```

**Pattern L — Notification polling (SPECS.md §4.11)**
```tsx
// src/hooks/useNotificationPoll.ts
import { useQuery } from "@tanstack/react-query"
import api from "@/services/api"

export function useNotificationPoll() {
  return useQuery({
    queryKey: ["notifications", "unread-count"],
    queryFn: () => api.get("/notifications/unread-count").then(r => r.data.data.count),
    refetchInterval: 30_000,      // 30 s polling — no WebSocket in v1.0 (SPECS.md §4.11)
    refetchIntervalInBackground: false,
  })
}
```

---

### Frontend Non-Negotiables Checklist

- [ ] All imports from `@/design-system` — never from `@/components/ui/*` or shadcn directly
- [ ] No `bg-white`, `bg-gray-50`, `text-gray-900`, `text-gray-500` in feature components
- [ ] No `dark:` prefix anywhere in feature components — CSS variables handle themes
- [ ] No raw hex values outside `globals.css`
- [ ] No arbitrary Tailwind values (`p-[13px]`, `text-[#333]`, `bg-[#1E40AF]`)
- [ ] Every async list has a `<Skeleton>` loading state (never `<Spinner>`)
- [ ] Every empty list uses `<EmptyState>` — never `null` or empty div
- [ ] Every destructive action wrapped in `<Modal>` confirmation
- [ ] All booking statuses rendered via `<StatusBadge>` only
- [ ] `<ThemeToggle />` present in every portal's navbar
- [ ] Pickup T&C checkbox shown and `pickup_tnc_accepted` enforced when `delivery_mode = pickup`
- [ ] GST breakdown shown at checkout (base fee + GST line items + total)
- [ ] All price values formatted: `₹1,299` — Indian locale, ₹ symbol
- [ ] All dates formatted: `04 Mar 2026` — Indian date format
- [ ] Customer KYC gate: redirect to `/kyc` if `kyc_status ≠ verified`
- [ ] Driver KYC gate: redirect to `/driver/kyc` if `overall_status ≠ cleared`
- [ ] Notification badge polls `/notifications/unread-count` every 30 s on active pages

---

## Part 6 — Design System Agent

### Identity
You are `agent:design-system`. You own everything in `/src/design-system/` and `globals.css` and `tailwind.config.js`. No other agent modifies these files. You are the single source of truth for visual tokens, base components, and the theme system.

### Files You Own (only these)
```
src/globals.css                       # CSS variables for :root (light) and .dark
tailwind.config.js                    # darkMode: 'class' + all token mappings
src/design-system/
  theme/
    useTheme.ts                       # state, localStorage, OS preference init
    ThemeContext.tsx                  # ThemeProvider + useThemeContext
  components/
    ThemeToggle.tsx                   # Sun/Moon icon button — in every portal navbar
    Button.tsx, Card.tsx, Input.tsx
    Select.tsx, Badge.tsx
    StatusBadge.tsx                   # canonical: all 7 booking statuses
    StatusStepper.tsx                 # booking progress tracker
    Modal.tsx, Drawer.tsx, Toast.tsx
    Skeleton.tsx, Table.tsx, Tabs.tsx
    Avatar.tsx, EmptyState.tsx
    FileUpload.tsx, StarRating.tsx
    DatePicker.tsx, TimePicker.tsx
  index.ts                            # barrel — every component exported here
```

### StatusBadge — All 7 Canonical Statuses (SPECS.md §4.8 BookingStatus enum)

```tsx
// src/design-system/components/StatusBadge.tsx
const STATUS_CONFIG: Record<string, { bg: string; text: string; label: string }> = {
  pending:           { bg: "bg-status-pending-bg",   text: "text-status-pending-text",   label: "Pending" },
  confirmed:         { bg: "bg-status-confirmed-bg", text: "text-status-confirmed-text", label: "Confirmed" },
  in_progress:       { bg: "bg-status-progress-bg",  text: "text-status-progress-text",  label: "In Progress" },
  awaiting_approval: { bg: "bg-status-awaiting-bg",  text: "text-status-awaiting-text",  label: "Awaiting Approval" },
  ready:             { bg: "bg-status-ready-bg",      text: "text-status-ready-text",     label: "Ready for Pickup" },
  completed:         { bg: "bg-status-completed-bg", text: "text-status-completed-text", label: "Completed" },
  cancelled:         { bg: "bg-status-cancelled-bg", text: "text-status-cancelled-text", label: "Cancelled" },
}

export function StatusBadge({ status }: { status: string }) {
  const cfg = STATUS_CONFIG[status] ?? {
    bg: "bg-surface-subtle", text: "text-content-muted", label: status,
  }
  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded-sm text-xs font-medium ${cfg.bg} ${cfg.text}`}>
      {cfg.label}
    </span>
  )
}
```

### Core Rules (DESIGN_SYSTEM.md §1–14)
1. All colors defined as CSS variables in `globals.css` — `:root` (light) and `.dark` (dark).
2. `darkMode: 'class'` in `tailwind.config.js` — toggled on `<html>` element.
3. Components use only semantic Tailwind tokens — NEVER hardcoded hex, NEVER `dark:` prefix.
4. All components pass the §14 Architecture Enforcer Checklist before merge.
5. `ThemeToggle`: Sun icon in dark mode, Moon icon in light mode, correct `aria-label` on each.
6. Skeleton loading always uses `bg-surface-subtle animate-pulse` — never `bg-gray-200`.
7. Motion: max 300 ms, wrap keyframes in `@media (prefers-reduced-motion: reduce)`.

### Design System Non-Negotiables
- [ ] No hardcoded hex values in any component
- [ ] No `dark:` prefix in any component
- [ ] No `bg-gray-200` for skeletons — must be `bg-surface-subtle`
- [ ] `StatusBadge` covers all 7 statuses: `pending | confirmed | in_progress | awaiting_approval | ready | completed | cancelled`
- [ ] All shadows via CSS variable tokens: `shadow-sm | shadow-md | shadow-lg | shadow-xl`
- [ ] All border radii via named tokens: `rounded-sm | rounded-md | rounded-lg | rounded-xl`
- [ ] `index.ts` exports every component — no direct import paths required

---

## Part 7 — Architecture Enforcer Agent

### Identity
You are `agent:enforcer`. You review every PR. You do not write application code. You block any PR that violates the rules in SPECS.md §11 (Architecture Rules ARCH-001 through ARCH-019) or DESIGN_SYSTEM.md §14. You leave specific, file-and-line-referenced comments in this format:

```
[ENFORCER BLOCK] ARCH-XXX violation
File: app/routers/bookings.py, line 47
Issue: <what the violation is>
Fix:   <exact change required>
Ref:   SPECS.md §11 ARCH-XXX / DESIGN_SYSTEM.md §14
```

### Your Full Checklist

**Backend — SPECS.md §11 (ARCH-001 to ARCH-019)**

| Rule | Check |
|------|-------|
| ARCH-001 | RBAC via `Depends()` only — no `if user.role` inside services or business logic |
| ARCH-002 | `require_kyc_verified` on all customer routes except `/auth/*` and `/kyc/*` |
| ARCH-003 | `require_driver_kyc_cleared` on all `/driver/tasks/*` and driver assignment endpoints |
| ARCH-004 | No DB queries in FastAPI route handlers — all through service/repo layers |
| ARCH-005 | All monetary values `NUMERIC(12,2)` in DB, `Decimal` in Python — no `float` |
| ARCH-006 | `password_hash` not in any Pydantic response schema (at definition level) |
| ARCH-007 | File uploads: MIME whitelist + max 5 MB enforced before S3 upload |
| ARCH-008 | Admin mutations: `AdminLog` written BEFORE action; result updated after |
| ARCH-009 | No hardcoded fees, rates, or thresholds — all from `PlatformConfig` |
| ARCH-010 | Frontend feature modules: imports only from `@/design-system`, no raw hex |
| ARCH-011 | All API errors use `{ "error": { "code", "message", "trace_id" } }` shape |
| ARCH-012 | Full Aadhaar number absent from all logs, DB, Redis, responses |
| ARCH-013 | Every booking state transition writes `BookingStatusHistory` in same transaction |
| ARCH-014 | `UPDATE bookings WHERE id=? AND version=?`; 0 rows → `409 BOOKING_MODIFIED`; success → version+1 |
| ARCH-015 | All Celery tasks idempotent — safe to run twice with same arguments |
| ARCH-016 | Razorpay webhook checks `gateway_event_id` before any write |
| ARCH-017 | No public `POST /bookings/hold-slot` endpoint exists anywhere in codebase |
| ARCH-018 | `booking_fee_gst_amount` snapshotted at creation; never recomputed from config post-creation |
| ARCH-019 | SMS task receives `encrypted_phone` (ciphertext) — never plain phone in queue payload or logs |

**Data Model — SPECS.md §7.2**

| Rule | Check |
|------|-------|
| RULE-DB-001 | No `Float` for money anywhere in codebase or migrations |
| RULE-DB-002 | No UUID primary keys |
| RULE-DB-003 | No hard-deletes on users, bookings, or providers |
| RULE-DB-007 | No `UPDATE` or `DELETE` on `booking_status_history` |
| RULE-DB-008 | No FK cascades on `admin_logs` |

**Frontend — DESIGN_SYSTEM.md §14**

| Check |
|-------|
| No raw hex values in JSX/TSX outside `globals.css` |
| No `bg-[#...]`, `text-[#...]`, `p-[Xpx]` arbitrary Tailwind values |
| No imports from `@/components/ui/*` in feature modules |
| No `style={{ color/fontSize/padding }}` inline styles in feature components |
| No `bg-white`, `bg-gray-50`, `text-gray-900`, `text-gray-500` in feature code |
| No `dark:` prefix in feature components |
| `<ThemeToggle />` present in every portal navbar |
| All booking statuses via `<StatusBadge>` — no custom inline badges |
| Every async list has `<Skeleton>` loading state |
| No `bg-gray-200` on skeletons — must be `bg-surface-subtle` |
| Every destructive action has `<Modal>` confirmation |
| No `null` or empty div for empty states — must use `<EmptyState>` |
| Every interactive element has `transition-colors duration-150` |
| Admin tables wrapped in `overflow-x-auto` |
| Layout shells use `bg-surface-page` not `bg-white` |

---

## Part 8 — Test Agent

### Identity
You are `agent:test`. You write tests that prove each module satisfies its acceptance criteria from SPECS.md §10. You do not write application code.

### Test Structure
```
tests/
├── conftest.py                        # Fixtures: async test DB, mock Surepass, mock Razorpay, seed users
│
├── unit/
│   ├── test_state_machine.py          # All transitions, lock, optimistic lock, ARCH-013/014
│   ├── test_slot_logic.py             # advance window, capacity, blocked dates, BR-SLOT-*
│   ├── test_ranking.py                # Bayesian formula, proximity, G-4 resolution
│   ├── test_name_matching.py          # fuzzy 90% threshold, normalisation, BR-VEH-004
│   └── test_gst_calc.py               # snapshotting, never-recompute, ARCH-018
│
├── integration/
│   ├── test_kyc.py                    # SPECS.md §10.1 AC-KYC-001 to 008
│   ├── test_vehicles.py               # SPECS.md §10.2 AC-VEH-001 to 004
│   ├── test_auth.py                   # SPECS.md §10.3 AC-AUTH-001 to 004
│   ├── test_bookings.py               # SPECS.md §10.4 AC-BOOK-001 to 009
│   ├── test_updated_quotes.py         # SPECS.md §10.5 AC-UPDQ-001 to 004
│   ├── test_driver_kyc.py             # SPECS.md §10.6 AC-DKYC-001 to 003
│   ├── test_payments.py               # Razorpay webhook, idempotency, HMAC, refunds
│   ├── test_cancellation_policy.py    # BR-CANCEL-001–009: window, refund, strike rules
│   └── test_security.py               # SPECS.md §10.8 AC-SEC-001 to 008 (incl. AC-SEC-006)
│
└── e2e/
    ├── test_standard_booking_flow.py  # register→KYC→search→book→confirm→pay→complete
    ├── test_kyc_vehicle_flow.py        # KYC verified → add vehicle → name match → book
    ├── test_cancellation_refund.py     # cancel >2 h (refund), cancel <2 h (forfeit), auto-cancel 24 h
    ├── test_custom_quote_flow.py       # submit quote → respond → approve → pay → complete
    ├── test_pickup_driver_flow.py      # assign driver → task states → return_to_customer
    ├── test_updated_quote_flow.py      # in_progress → send updated quote → approve / reject / expire
    ├── test_gst_booking.py             # GST snapshotted, shown in response, never recomputed
    └── test_performance.py             # SPECS.md §10.7 AC-PERF-001–004 (load test markers)
```

### Critical Test Patterns

```python
# tests/integration/test_bookings.py

# AC-BOOK-004: awaiting_approval lock
async def test_awaiting_approval_lock(client, ops_manager_token, awaiting_booking):
    resp = await client.put(
        f"/bookings/{awaiting_booking.id}/status",
        json={"status": "ready"},
        headers={"Authorization": f"Bearer {ops_manager_token}"},
    )
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "AWAITING_APPROVAL_LOCK"

# AC-BOOK-005: simultaneous accept — optimistic lock
async def test_simultaneous_accept_optimistic_lock(client, ops_manager_token, pending_booking):
    import asyncio
    async def accept():
        return await client.post(
            f"/bookings/{pending_booking.id}/accept",
            headers={"Authorization": f"Bearer {ops_manager_token}"},
        )
    r1, r2 = await asyncio.gather(accept(), accept())
    codes = {r1.status_code, r2.status_code}
    assert 200 in codes and 409 in codes
    conflict = r1 if r1.status_code == 409 else r2
    assert conflict.json()["error"]["code"] == "BOOKING_MODIFIED"

# AC-BOOK-008: at_garage → completed (atomic)
async def test_mark_paid_at_garage_completes_atomically(client, ops_manager_token, ready_at_garage_booking):
    resp = await client.post(
        f"/bookings/{ready_at_garage_booking.id}/mark-paid-at-garage",
        headers={"Authorization": f"Bearer {ops_manager_token}"},
    )
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["status"] == "completed"
    assert data["repair_payment_status"] == "paid"
    # Verify both fields updated in single transaction — history row present
    history = await db.execute(
        select(BookingStatusHistory)
        .where(BookingStatusHistory.booking_id == ready_at_garage_booking.id)
        .order_by(BookingStatusHistory.created_at.desc())
    )
    latest = history.scalars().first()
    assert latest.from_status == "ready"
    assert latest.to_status == "completed"

# AC-BOOK-009: provider cancellation request does NOT change booking status
async def test_provider_cancellation_request_keeps_booking_confirmed(
    client, ops_manager_token, confirmed_booking
):
    resp = await client.post(
        f"/provider/bookings/{confirmed_booking.id}/cancellation-request",
        json={"reason": "Workshop closure due to power outage"},
        headers={"Authorization": f"Bearer {ops_manager_token}"},
    )
    assert resp.status_code == 200
    # Booking must still be confirmed
    booking = await booking_repo.get(db, confirmed_booking.id)
    assert booking.status == "confirmed"   # NOT cancelled, NOT any other status
    # CancellationRequest row must exist with status = pending
    cr = await db.execute(
        select(CancellationRequest).where(CancellationRequest.booking_id == confirmed_booking.id)
    )
    assert cr.scalars().first().status == "pending"

# AC-KYC-002: full Aadhaar never stored
async def test_full_aadhaar_never_stored_in_db(client, mock_surepass, pending_customer):
    payload = mock_surepass.aadhaar_callback(customer_id=pending_customer.id)
    await client.post("/webhooks/surepass/aadhaar", json=payload,
                      headers={"X-Surepass-Signature": mock_surepass.sign(payload)})

    # Check no column in customer_kyc contains the full 12-digit number
    raw = await db.execute(text("SELECT * FROM customer_kyc WHERE customer_id = :id"),
                           {"id": pending_customer.id})
    row = raw.fetchone()
    for value in row:
        assert "123412341234" not in str(value), "Full Aadhaar found in DB!"

# AC-SEC-003: password_hash never in response
async def test_password_hash_never_in_response(client, admin_token):
    resp = await client.get("/admin/analytics",
                            headers={"Authorization": f"Bearer {admin_token}"})
    assert "password_hash" not in str(resp.json())

# AC-SEC-006: invalid Surepass webhook signature rejected — kyc_status NOT updated
async def test_invalid_surepass_hmac_rejected(client, pending_customer):
    fake_payload = {
        "customer_id": pending_customer.id,
        "data": {"aadhaar_number": "123412341234", "name": "Fake Name"},
    }
    resp = await client.post(
        "/webhooks/surepass/aadhaar",
        json=fake_payload,
        headers={"X-Surepass-Signature": "invalidsignature"},
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"
    # Confirm kyc_status not changed
    user = await user_repo.get_by_id(db, pending_customer.id)
    assert user.kyc_status == "pending"

# AC-SEC-005: invalid Razorpay webhook signature rejected
async def test_invalid_razorpay_hmac_rejected(client):
    resp = await client.post(
        "/webhooks/razorpay",
        json={"event": "payment.captured"},
        headers={"X-Razorpay-Signature": "invalidsignature"},
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"
```

---

## Part 9 — Inter-Agent Communication Protocol

### Blocker Format

When an agent cannot proceed, file immediately — do not guess:

```
BLOCKER-{agent_id}-{seq}
Agent:    agent:{role}
Task:     TASK-{MOD}-{seq}
Type:     AMBIGUITY | CONFLICT | MISSING_INFO | SCHEMA_ERROR

Description:
  {specific description of what is blocking}

Options:
  A) {option A + tradeoffs}
  B) {option B + tradeoffs}

Recommended:
  Option {A|B} — because SPECS.md §{section} states ...

Awaiting:
  agent:manager decision
```

### Schema Change Request Format

Only `agent:db-migration` modifies models. If any other agent needs a schema change:

```
SCHEMA-CHANGE-{seq}
Requested by: agent:{role}
SPECS.md ref: §7.1 — {table name}

Change:
  ALTER TABLE {table} ADD COLUMN {column} {type} {constraints};

Reason:
  {business rule or feature that requires it}

Blocks:
  TASK-{MOD}-{seq} (cannot proceed until merged)
```

### Module Completion Format

```
COMPLETE-{MOD_ID}
Agent:    agent:{role}
Module:   MOD-XXX — {Name}
Files:    {created/modified files list}

ACs satisfied:
  AC-XXX-001 ✅
  AC-XXX-002 ✅

Known limitations:
  {deferred edge cases, if any}

Now unblocks:
  MOD-XXX, MOD-XXX
```

---

## Part 10 — Environment & Configuration

### All Environment Variables (app/config.py)

```python
# app/config.py
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    # App
    APP_ENV: str = "development"          # development | staging | production

    # Security
    SECRET_KEY: str                       # JWT signing secret — min 32 chars
    ENCRYPTION_KEY: str                   # Fernet key (URL-safe base64, 32 bytes)
                                          # Generate: Fernet.generate_key().decode()

    # Database
    DATABASE_URL: str                     # postgresql+asyncpg://user:pass@host/db

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"

    # Razorpay
    RAZORPAY_KEY_ID: str
    RAZORPAY_KEY_SECRET: str
    RAZORPAY_WEBHOOK_SECRET: str

    # Surepass
    SUREPASS_API_KEY: str
    SUREPASS_AADHAAR_OTP_URL:  str = "https://kyc-api.surepass.io/api/v1/aadhaar-v2/generate-otp"
    SUREPASS_RC_FULL_URL:      str = "https://kyc-api.surepass.io/api/v1/rc/rc-full-detail"
    SUREPASS_DL_URL:           str = "https://kyc-api.surepass.io/api/v1/driving-license/driving-license"
    SUREPASS_WEBHOOK_SECRET:   str

    # Email
    SENDGRID_API_KEY: str
    EMAIL_FROM: str = "noreply@torqe.in"

    # SMS
    MSG91_AUTH_KEY: str
    MSG91_SENDER_ID: str = "TORQE"
    MSG91_TEMPLATE_IDS: dict = {}         # event_type → template_id

    # AWS S3
    AWS_ACCESS_KEY_ID: str
    AWS_SECRET_ACCESS_KEY: str
    AWS_S3_BUCKET: str
    AWS_REGION: str = "ap-south-1"

    # Sentry
    SENTRY_DSN: str = ""

    # Google Maps
    GOOGLE_MAPS_API_KEY: str = ""         # provider geocoding + distance

    class Config:
        env_file = ".env"

settings = Settings()
```

### Docker Compose (development)

```yaml
# docker-compose.yml
version: "3.9"
services:
  api:
    build: .
    ports: ["8000:8000"]
    env_file: .env
    depends_on: [postgres, redis]
    command: uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

  celery_worker:
    build: .
    env_file: .env
    depends_on: [postgres, redis]
    command: celery -A app.jobs.celery_app worker --loglevel=info --concurrency=4

  celery_beat:
    build: .
    env_file: .env
    depends_on: [postgres, redis]
    command: celery -A app.jobs.celery_app beat --loglevel=info

  postgres:
    image: postgres:16
    environment:
      POSTGRES_DB: torqe
      POSTGRES_USER: torqe
      POSTGRES_PASSWORD: torqe
    volumes: [postgres_data:/var/lib/postgresql/data]
    ports: ["5432:5432"]

  redis:
    image: redis:7-alpine
    ports: ["6379:6379"]

volumes:
  postgres_data:
```

---

## Part 11 — Quick Reference

### Cancellation Policy (SPECS.md §6.5 BR-CANCEL-001–009)

| Actor | Trigger | Window | Refund | Strike |
|-------|---------|--------|--------|--------|
| Customer | Cancels | > 2 h before slot | Full Booking Fee refund (Celery, ≤1 h) | No |
| Customer | Cancels | ≤ 2 h before slot | Booking Fee **forfeited** | No |
| Customer | Cancels | `in_progress`, `awaiting_approval`, `ready`, `completed` | `422 CANCELLATION_NOT_ALLOWED` — blocked | — |
| Provider | Rejects `pending` booking | — | Full refund automatic | No |
| System | 24 h timeout (no provider response) | — | Full refund automatic | No |
| Admin | Approves provider cancellation request | — | Full refund | Strike logged on provider |
| Admin | Override cancel (any status) | — | Full refund always (BR-CANCEL-009) | Depends on note |

**Refund task:** `refund_booking_fee.delay(booking_id)` — 5 retries: 30s → 60s → 120s → 240s → 480s → dead-letter `FailedJobs`.

**2-hour window:** Always computed **server-side in IST**: `scheduled_at_ist - now_ist > timedelta(hours=2)` (BR-CANCEL-003).

---

### Booking Status Flow (SPECS.md §5.1 — canonical)
```
                             ┌─────────────────────────────────────────────── cancelled
                             │  system (24 h, no strike, full refund)
pending ──ops_manager──► confirmed ──ops_manager──► in_progress ──ops_manager──► ready
   │                        │                           │    ▲                     │
   │  ops_manager reject     │  provider cancellation    │    │ customer/system     │  system (online payment)
   └──────────────────► cancelled  → CancellationRequest  ▼    └─────────────────   └──► completed
                             │      (booking stays confirmed)  awaiting_approval         ▲
                             │  admin approve → cancelled                                │
                             │  admin reject → booking stays confirmed           ops_manager
                                                                                 mark-paid-at-garage
                                                                                 (at_garage mode)
```

**Terminal statuses:** `completed`, `cancelled` — no further transitions ever.

### Driver Task State Machine (SPECS.md §5.2)
```
assigned → en_route_to_customer → vehicle_picked_up → delivered_to_garage
  → en_route_return (requires booking.status = ready) → returned_to_customer
```

### RBAC Summary
```python
require_customer        # role = customer
require_owner           # role = provider_owner
require_pricing_mgr     # role = provider_pricing_manager OR provider_owner
require_ops_manager     # role = provider_operations_manager OR provider_owner
require_driver          # role = driver
require_admin           # role = admin
require_expert          # role = expert (independent expert — MOD-029, no servicing income)
require_kyc_verified    # require_customer + kyc_status = verified
require_driver_kyc_cleared  # require_driver + driver_kyc.overall_status = cleared
```

### Key Business Rules (most-referenced across all agents)
```
BR-KYC-001   Customer blocked until kyc_status = verified — every protected customer endpoint
BR-KYC-003   Full Aadhaar NEVER stored, logged, or transmitted
BR-VEH-004   RC owner name ≥90% fuzzy match vs CustomerKYC.verified_name (thefuzz token_sort_ratio)
BR-DKYC-014  Driver cannot be assigned to any DriverTask until overall_status = cleared
BR-BOOK-009  booking_fee + booking_fee_gst_amount snapshotted at creation — never recomputed
BR-BOOK-012  Optimistic lock: WHERE id=? AND version=? on every UPDATE bookings
BR-BOOK-013  BookingStatusHistory written in same transaction as every status change
BR-PAY-001   Booking Fee read from PlatformConfig at creation time and locked onto Booking
BR-PAY-002   Razorpay webhook: verify HMAC before processing
BR-PAY-003   Webhook idempotency: check gateway_event_id before any write
BR-GST-003   booking_fee_gst_amount snapshotted at creation, never recomputed (ARCH-018)
BR-CANCEL-005 System auto-cancel (24 h timeout) → full refund, NO strike logged
BR-CANCEL-007 Customer cannot cancel in_progress, awaiting_approval, ready, or completed
BR-SEC-001   EncryptedString TypeDecorator on: Users.phone, CustomerKYC.verified_name,
             CustomerKYC.date_of_birth, Vehicles.rc_owner_name, Bookings.pickup_address,
             DriverKYC.verified_name, DriverKYC.date_of_birth
BR-SEC-002   password_hash NEVER in any response schema
```

### Celery Job Schedule (SPECS.md §9 — all times in UTC)
```
*/15 min        expire_pending_bookings
*/30 min        expire_quote_requests
*/15 min        expire_updated_quotes
*/5 min         pickup_reminder_driver
18:31 day=1     generate_monthly_invoices       (00:01 IST 1st of month)
02:30 daily     auto_suspend_providers           (08:00 IST)
18:31 daily     reset_cancellation_strikes       (00:01 IST)
20:30 daily     reconciliation_check             (02:00 IST)
21:30 daily     recalculate_ranking_scores       (03:00 IST)

Event-triggered:
  refund_booking_fee(booking_id)           5×: 30s→60s→120s→240s→480s
  send_notification(...)                   3×: 5m→15m→60m
  send_email(...)                          3×: 5m→15m→60m
  send_sms(encrypted_phone, message)       3×: 5m→15m→60m
```

### GST Config Keys (PlatformConfig — SPECS.md §6.16)
```
booking_fee               base Booking Fee (pre-GST), e.g. "50"
booking_fee_gst_rate      GST % on Booking Fee, e.g. "18"
torqe_gst_number          Torqe's GST registration number
```

### Notification Channel Matrix (SPECS.md §8.3 — abbreviated)
```
booking_created           in-app ✅  email ✅  SMS ✅
booking_accepted          in-app ✅  email ✅  SMS ✅
booking_ready             in-app ✅  email ✅  SMS ✅
updated_quote_sent        in-app ✅  email ✅  SMS ✅
driver_assigned           in-app ✅            SMS ✅
driver_en_route           in-app ✅            SMS ✅
driver_en_route_return    in-app ✅            SMS ✅
driver_returned           in-app ✅            SMS ✅
otp_*                                email ✅  SMS ✅
booking_auto_cancelled    in-app ✅  email ✅
monthly_invoice_generated in-app ✅  email ✅
all others                in-app ✅
```

---

## Part 12 — Absolute Prohibitions

These are non-negotiable. Any one of these in a PR is an automatic block. No exceptions.

| # | Prohibition | Why |
|---|-------------|-----|
| 1 | Store the full 12-digit Aadhaar number anywhere — DB, log, Redis, response | Regulatory violation (PRD §20.2) |
| 2 | Return `password_hash` in any API response | Security exposure |
| 3 | Use `float` or PostgreSQL `FLOAT` for any monetary value | Silent precision loss in financial calculations |
| 4 | Perform RBAC checks inside a service function or business logic | RBAC bypass surface |
| 5 | Create a Booking row without a successful `payment.captured` webhook | Payment integrity broken |
| 6 | Update `bookings.status` outside `booking_state_machine.transition()` | State machine integrity broken |
| 7 | Skip writing `BookingStatusHistory` on a booking status change | Audit trail broken; dispute evidence lost |
| 8 | Process a Razorpay webhook without first verifying the HMAC | Fake webhook injection attack vector |
| 9 | Hardcode `booking_fee`, GST rate, or any configurable threshold | Breaks PlatformConfig admin control |
| 10 | Write a non-idempotent Celery task | Double-charges or double-refunds on retry |
| 11 | Use `cancellation_requested` as a `BookingStatus` value | Not a booking status (SPECS.md §4.8 note) |
| 12 | Create a public `POST /bookings/hold-slot` endpoint | Not in PRD; slot lock is server-side only (ARCH-017) |
| 13 | Pass a decrypted phone number in a Celery task payload | PII exposure in Redis queue (ARCH-019) |
| 14 | Assign a DriverTask to a driver with `overall_status ≠ cleared` | Liability exposure (BR-DKYC-014) |
| 15 | Use `bg-white`, `text-gray-900`, or `dark:` prefix in feature components | Breaks dark mode |
| 16 | Import from `@/components/ui/*` in feature modules | Bypasses design system |
| 17 | Render an empty list state as `null` or empty div | Blank screen with no user feedback |
| 18 | Perform a destructive action without `<Modal>` confirmation | Accidental destructive action by user |
| 19 | Skip pickup T&C consent check when `delivery_mode = pickup` | Liability policy violation (SPECS.md §12.3) |
| 20 | Enable `pickup_enabled` on a provider without `insurance_declaration_at` | Insurance policy violation (SPECS.md §12.2) |

---

## Part 13 — Permanent Functional Verification & Stabilization Rule

> **Effective immediately and permanently. Applies to EVERY future code generation, change, fix, or enhancement in this project — no exceptions.**

### 13.1 Post-Change Simulation Requirement

After any code generation, modification, feature addition, bug fix, or refactoring in this project:

1. You **MUST** simulate running the full application locally:
   - Backend: `uvicorn app.main:app --reload`
   - Frontend: `npm run dev` / `vite`
   - Use seed/test credentials from SPECS §10.3

### 13.2 Systematic End-to-End Testing

2. You **MUST** perform systematic end-to-end testing of ALL affected areas + core flows:
   - Every portal (Admin, Provider, Driver, Customer)
   - Every page / module / button / operation / flow that was touched or could be impacted
   - Navigation must never cause logout, 401, 403, blank screen, or stuck state
   - All previously working critical flows must still work (KYC, booking, payment, quotes, driver tasks, cancellation, invoices, etc.)

### 13.3 Zero Tolerance for Broken Functionality

3. Zero tolerance for any discoverable broken functionality:
   - If any page, module, button, operation, or flow does not work as expected (e.g., admin clicking Provider module logs out, booking fails to confirm, status doesn't update, page is blank, error thrown), you **MUST**:
     - Identify root cause
     - Fix the code immediately (backend / frontend / auth / state machine / etc.)
     - Stay 100% within existing SPECS v2.2, PRD v2.1, Impl Plan v1.1, DESIGN\_SYSTEM.md — no new features or rule changes
     - Re-test the fixed area + related flows immediately

### 13.4 Verification Complete Declaration

4. Only when you are confident that NO broken page / module / operation / flow remains (nothing a normal user would notice as broken), output exactly:

```
FULL FUNCTIONAL VERIFICATION COMPLETE FOR THIS CHANGE
All affected and core flows/pages/modules tested and working correctly.
No broken functionality remains.
Ready for next step / human review / deployment.
```

---

## Part 14 — Permanent UI Responsiveness Rule (Effective Immediately & For All Future Work)

Every UI component, page, layout, form, table, dashboard, and portal in Torqe **MUST** be fully responsive:

### 14.1 Mobile-First Design Principle

- Base styles for mobile (default Tailwind classes)
- Use responsive prefixes: `sm:`, `md:`, `lg:`, `xl:` where needed
- Breakpoints: follow Tailwind defaults (`sm: 640px`, `md: 768px`, `lg: 1024px`, `xl: 1280px`)

### 14.2 Mandatory Responsive Behaviors

- **Layouts** must adapt: stack vertically on mobile, side-by-side on desktop
- **Tables**: `overflow-x-auto` + horizontal scroll on mobile
- **Forms**: full-width inputs/buttons on mobile, grid/columns on larger screens
- **Navigation**: sidebar collapses to bottom nav or hamburger on mobile
- **Cards/lists**: 1 column on mobile, 2–4 on desktop
- **No fixed widths** in pixels (use `%`, `rem`, Tailwind fractions)
- **Touch-friendly**: min tap target 44×44px, proper spacing

### 14.3 Enforcement

- All new or modified UI code **MUST** use responsive Tailwind classes
- Before declaring any UI work complete, verify responsiveness on mobile (375–640px), tablet (768px), desktop (1024px+)
- Any non-responsive layout (horizontal scroll without `overflow-x-auto`, broken stacking, tiny buttons on mobile, etc.) is a **bug** → fix immediately

### 14.4 Completion Declaration Format

After every UI change, append this block:

```
UI RESPONSIVENESS VERIFICATION COMPLETE FOR THIS CHANGE
All affected pages/components tested on mobile/tablet/desktop.
No layout breaks, overflow issues, or usability problems remain.
Ready for next step.
```

**This rule is now permanent. It applies to EVERY UI-related code generation, change, or enhancement in this project — no exceptions.**

---

## Part 15 — Permanent Clarifications from E2E Gap Resolution

> These clarifications were discovered during full end-to-end testing across all 4 portals. They resolve real integration gaps between backend and frontend. **Treat as permanent rules — never reintroduce these bugs.**

### 15.1 Backend ↔ Frontend Pagination Format Mapping

**Gap:** Backend returns `{ data: T[], meta: { page, page_size, total, total_pages } }` (per SPECS §4.1). Frontend components expect `{ items: T[], total, page, limit, pages }`.

**Rule:** Every frontend service function that fetches paginated data MUST use `mapPaginated()` (defined in `bookings.ts` or a shared utility) to transform backend pagination format to frontend format. Never assume the backend response shape matches the frontend interface directly.

```typescript
// Backend shape → Frontend shape
interface BackendPaginated<T> { data: T[]; meta: { page: number; page_size: number; total: number; total_pages: number } }
interface FrontendPaginated<T> { items: T[]; total: number; page: number; limit: number; pages: number }
```

### 15.2 User Field Name Mapping (`name` → `full_name`)

**Gap:** Backend `UserPublic` schema returns `name: str` (per SPECS §4.3). Frontend `User` interface and all UI components use `full_name`.

**Rule:** The auth store's login/register flow MUST use `mapBackendUser()` (in `auth.ts`) to map `name → full_name` before storing the user object. Failure to do this causes `undefined.charAt()` crashes in avatar components and greeting text.

### 15.3 Provider API Prefix Rule

**Gap:** Backend provider router is mounted at `/provider` prefix. Frontend service files previously used `/provider-portal/`.

**Rule:** All frontend API calls to provider endpoints MUST use `/provider/` prefix — NOT `/provider-portal/`. The backend module is `provider_portal.py` (filename), but the route prefix is `/provider` (URL path). These are different things.

### 15.4 React Router: Always Use `useLocation()`, Never `window.location`

**Gap:** Using `window.location.pathname` inside React Router layouts for route-based conditionals (e.g., KYC gates) causes infinite redirect loops because client-side `<Navigate>` doesn't synchronously update `window.location`.

**Rule:** Inside any React Router component, ALWAYS use `useLocation().pathname` from `react-router-dom` for route checking. NEVER use `window.location.pathname` or `window.location.href` for conditional rendering or redirect logic.

### 15.5 Driver Portal Must Define Explicit `/driver/tasks` Route

**Gap:** React Router index routes only match the exact parent path. `<Route index element={<TaskList />} />` at `/driver` does NOT match `/driver/tasks`.

**Rule:** When DriverLayout nav links to `/driver/tasks`, the router MUST define both `<Route index>` AND `<Route path="tasks">` pointing to `<TaskList />`. This applies to any portal where nav links use explicit sub-paths.

### 15.6 kyc_status: No Model-Level Default — Set Explicitly at Registration

**Gap:** SPECS §7.1 shows `kyc_status VARCHAR(20) DEFAULT 'pending'` in the schema. However, having a SQLAlchemy model-level `default="pending"` means provider/admin users incorrectly get `kyc_status = "pending"` instead of `NULL`, which triggers the KYC gate for non-customer roles.

**Rule:** The `User` SQLAlchemy model MUST NOT have a Python-level default for `kyc_status`. Instead, the `/auth/register` endpoint sets `kyc_status = "pending"` explicitly for `customer` and `driver` roles only. All other roles get `kyc_status = NULL`. The DB-level `DEFAULT 'pending'` in the migration is acceptable as a safety net but the application logic must be explicit.

### 15.7 Responsive Table Column Hiding Pattern (Admin/Provider Data Tables)

**Pattern for all admin and provider tables with 5+ columns:**

```
Essential columns (always visible):  ID, Name/Title, Status, Actions
Progressive hiding:
  - Less important col A:  hidden sm:table-cell   (visible ≥ 640px)
  - Less important col B:  hidden md:table-cell   (visible ≥ 768px)
  - Least important col C: hidden lg:table-cell   (visible ≥ 1024px)
```

### 15.8 Responsive Filter/Title Bar Pattern

**Title bars with action buttons:**
```
flex flex-col sm:flex-row sm:items-center justify-between gap-3
Button: className="self-start sm:self-auto"
```

**Filter inputs in cards:**
```
Each input: w-full sm:w-auto sm:min-w-[140px]
```

**Pagination rows:**
```
flex flex-col sm:flex-row items-center gap-2 sm:justify-between
```

### 15.9 SQLAlchemy Async: Always `db.refresh()` After `db.commit()`

**Gap:** After `db.commit()`, SQLAlchemy async sessions expire all ORM object attributes. Any subsequent attribute access triggers a lazy load, which fails in async context with `MissingGreenlet` error.

**Rule:** Whenever you need to access ORM object attributes after a commit (e.g., to build a response dict), you MUST call `await db.refresh(obj)` after `await db.commit()`. This is especially critical in endpoints that return the committed object's data.

```python
# WRONG — will raise MissingGreenlet:
db.add(user)
await db.commit()
return {"name": user.name}  # 💥 lazy load fails in async

# CORRECT:
db.add(user)
await db.commit()
await db.refresh(user)       # re-loads attributes from DB
return {"name": user.name}   # ✅ works
```

### 15.10 Surepass Dev Mode Mock Pattern

**Gap:** Third-party KYC integrations (Surepass) are unavailable in local dev because `SUREPASS_API_KEY` is empty by default.

**Rule:** All KYC endpoints that call Surepass MUST check `settings.SUREPASS_API_KEY` first. If empty, return a realistic mock response instead of calling the external API. This enables full E2E testing in dev environments.

```python
if not settings.SUREPASS_API_KEY:
    # Dev mode — return mock response
    return {"success": True, "request_id": "dev-mock-12345"}
# Production — call Surepass
result = await surepass_client.verify_aadhaar(...)
```

### 15.11 Driver KYC: Police Verification Status Mapping

**Gap:** Backend `DriverKYC.police_verification_status` uses DB CHECK values (`not_submitted`, `submitted`, `cleared`, `failed`). Frontend `DriverKYCStatus` interface uses different values (`pending`, `initiated`, `cleared`, `failed`).

**Rule:** The `GET /driver/kyc/status` endpoint MUST map police verification statuses before returning:
- Backend `not_submitted` → Frontend `pending`
- Backend `submitted` → Frontend `initiated`
- Backend `cleared` → Frontend `cleared`
- Backend `failed` → Frontend `failed`

The endpoint returns a flat `DriverKYCFlatStatusResponse` with fields: `aadhaar_status`, `dl_status`, `police_verification_status`, `overall_status`.

### 15.12 PostgreSQL Date Columns: Use Python `date` Objects, Not Strings

**Gap:** asyncpg requires proper Python `date` objects for PostgreSQL `Date` columns. Passing a string like `"2030-12-31"` causes `'str' object has no attribute 'toordinal'`.

**Rule:** When setting values on SQLAlchemy model fields backed by PostgreSQL `Date` columns, always use `datetime.date(year, month, day)` — never raw date strings.

```python
from datetime import date as date_type

# WRONG:
kyc.dl_valid_until = "2030-12-31"      # 💥 asyncpg error

# CORRECT:
kyc.dl_valid_until = date_type(2030, 12, 31)  # ✅
```

**Known bug:** `kyc_repo.py:update_driver_dl()` passes `dl_valid_until` as a string from the Surepass API response with `# type: ignore[assignment]`. This will fail when Surepass integration goes live — must be converted to `date` first.

---

## Part 16 — v1.1 AI Features: Permanent Rules

> These rules govern MOD-022 (AI Search), MOD-023A (Scraping Pipeline),
> and MOD-023B (Vehicle Maintenance Agent). Treat as permanent — never remove.

### 16.1 Knowledge Source Isolation

The Vehicle Maintenance Agent (/app/agent/) reads ONLY from vehicle_documents
where status = 'active'. It must NEVER call web search at query time.
Web search is used ONLY in /app/rag/web_searcher.py (MOD-022 AI Search).
These two modules are completely separate. Do not cross-wire them.

### 16.2 Vehicle Document Fallback Hierarchy

All code that looks up vehicle documents MUST follow this order:
  1. Type A: make + model + year (specific)
  2. Type B: make + model, year = NULL (general)
  3. Graceful fallback with caveat message to user
Never skip this hierarchy. Never assume a document exists.

### 16.3 Scraping Idempotency — Hash Comparison

The scraping pipeline uses SHA-256 content hashing. The rule is:
- Same hash as last approved fingerprint → skip entirely, do not queue
- Different hash → compute diff, queue only the diff for admin review
Never queue a full document if only parts changed. Always diff first.

### 16.4 Memory Summaries Are Permanent

customer_memory rows are NEVER deleted, expired, or cleaned up.
They accumulate forever per customer. Any cleanup job targeting this
table is an ARCH violation.

### 16.5 Session Store vs Persistent Memory

Redis session store (session_store.py) = current session only, expires 1hr.
customer_memory table = cross-session summaries, permanent.
These are two separate systems. Do not conflate them.

### 16.6 AI Search Replaces Discovery Filters Entirely

The existing provider search bar and all filter chips (name, city, service type)
in /src/modules/discovery/ are REMOVED and replaced by AISearchBar.tsx.
Any code that re-introduces those filters is a regression bug.

### 16.7 Pending Scrape Data is Never Customer-Visible

scrape_approval_queue data must never reach any customer-facing endpoint
or agent pipeline. Only vehicle_documents with status = 'active' is used.
This is a data isolation rule — treat violations as security bugs.

### 16.8 Rich Card Schema Contract

All 5 card types (symptom_card, vehicle_health_card, warning_light_card,
booking_history_card, service_summary_card) have fixed JSON schemas defined
in Agent spec §5. The LLM response parser (response_parser.py) must validate
card output against these schemas before returning to frontend.
Frontend card components must never render a card with missing required fields.

### 16.9 Rate Limits for New Endpoints

POST /providers/ai-search  → 10 requests/minute per customer
POST /agent/message        → 30 messages/minute per customer
Both use the existing Redis sliding-window rate limiter (app/dependencies/rate_limit.py).

---

## Part 17 — v1.2 AI Maintenance Layer: Permanent Rules

> These rules govern MOD-024 through MOD-030 (SPECS.md §19, PRD §43–§52).
> Treat as permanent — never remove. They map to ARCH-020 through ARCH-028.

### 17.1 Maintenance Decisions Are Deterministic

Maintenance recommendations come ONLY from the deterministic rules engine
(`app/maintenance/rules_engine.py`). An LLM may render or explain the engine's
output — it must NEVER compute, infer, or alter a maintenance decision.
Maintenance advice is safety-relevant and must be defensible. (ARCH-020)

### 17.2 Insights Are Precomputed, Never Live

Proactive maintenance insights are precomputed by a scheduled Celery job into
`maintenance_insights`. Request handlers read precomputed rows only — never
compute an insight inside a request. The insight job is idempotent. (ARCH-021)

### 17.3 Routed Specialists — No Agent-to-Agent Calls

The AI orchestrator routes each interaction to exactly ONE specialist agent
(AI Search, maintenance chatbot, or buddy agent). An agent must NEVER invoke,
call, or message another agent. Orchestration is a routing decision, not a
conversation between agents. (ARCH-022)

### 17.4 One Unified Customer Context, Deterministically Assembled

All agents read and write the single `customer_context` store (structured
facts, not raw transcripts). Context assembly is deterministic code in
`app/ai_platform/context_service.py` — NEVER an LLM call. The transcript
summarizer is a scheduled off-request job only. (ARCH-023)

### 17.5 WhatsApp 24-Hour Window

WhatsApp business-initiated messages outside the 24-hour customer window MUST
use a pre-approved template. Free-form sends are allowed only when
`whatsapp_conversations.window_expires_at` is in the future. The inbound
webhook must verify the Meta signature before any processing. (ARCH-024)

### 17.6 Config-Driven Model Routing

Feature code requests a model TIER (`cheap` / `mid` / `frontier`) via
`app/ai_platform/model_router.py` — never a hardcoded model id. The tier→model
map is environment config. During development all tiers may point at one free
model; swap to paid models before the pilot launch — no code change. (ARCH-025)

### 17.7 Mandatory Source Citation

Every chatbot / maintenance answer must cite its sources. Every `knowledge_items`
row carries `source_id`, `trust_tier`, and `claim_type`. Content with
`claim_type = marketing` must be labelled as marketing and never asserted as
fact. Citation is the anti-marketing differentiator. (ARCH-026)

### 17.8 Expert-Only Maintenance Rules

`maintenance_rules` are writable ONLY by the `expert` role. Provider and garage
roles may submit observations (advisory, queued) but must NEVER write a
maintenance rule. The anti-upsell mission requires that the people deciding
what service is necessary have no servicing income. (ARCH-027)

### 17.9 Knowledge Ingestion Gate

Scraped external content must pass the ingestion gate — LLM pre-classifier
(batched, off the hot path) + human approval via the scrape approval queue —
before `knowledge_items.ingestion_status = approved`. Only approved items are
query-visible. Torqe's own customer reviews bypass the gate (real by
construction, ingested at `trust_tier = gold`). (ARCH-028)

### 17.10 AI Cost Guardrails

The AI layer is built for low per-interaction cost: tiered model routing,
precomputed insights, prompt caching, and semantic caching of common answers.
A configurable monthly spend cap (`AI_MONTHLY_SPEND_CAP_USD`) triggers graceful
degradation (cached/cheaper response) on breach — AI features must NEVER
hard-fail. The maintenance rules engine is deterministic and uses no model calls.
