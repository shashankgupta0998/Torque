# SPECS.md v2.2 — Updated & Aligned with PRD v2.1 + Impl Plan v1.1
# Torqe — Vehicle Service Booking Platform
# READ THIS BEFORE WRITING ANY CODE

---

## §1. Project Overview

```
Product:        Torqe — connects verified vehicle owners with verified service providers
Type:           Multi-role web platform (Customer / Provider / Driver / Admin)
Base URL:       https://api.torqe.in/v1
Frontend:       React.js + Tailwind CSS + shadcn/ui (Vite, NOT Next.js)
Backend:        Python + FastAPI (async, SQLAlchemy 2.x)
ORM:            SQLAlchemy 2.x (mapped_column declarative) + Alembic migrations
Database:       PostgreSQL 16
Cache / Broker: Redis (Celery broker + result backend + rate limiting + slot soft-locks)
Background:     Celery + Celery Beat (9 scheduled + 3 triggered jobs)
Auth:           JWT access token 15 min + refresh token 7 days (rotated on use) + bcrypt cost 12
KYC:            Surepass DigiLocker API (Aadhaar verification + RC fetch)
Payments:       Razorpay (Orders API + Webhooks + Refunds API)
File Storage:   AWS S3 (photos, contract PDFs — pre-signed URLs, SSE-S3 encrypted)
Email:          SendGrid or Resend (transactional + notifications)
SMS:            MSG91 or Twilio (critical events only — OTPs, booking confirmed, payment)
Maps:           Google Maps API (provider discovery, pickup address geocoding)
Error Tracking: Sentry (all environments — dev, staging, production)
API Docs:       FastAPI auto-generated Swagger UI + ReDoc at /docs
Hosting:        Vercel (frontend) + Railway or Render (backend + Celery workers)
```

**What Torqe does:**
Vehicle owners complete a mandatory one-time Aadhaar KYC and per-vehicle RC verification, then browse verified garages, book services at fixed prices, optionally request a driver for pickup/drop-off, track bookings in real time, approve or reject any mid-repair cost changes, and pay online or directly at the garage.

**Out of scope for v1.0:**
- Mobile apps (iOS / Android)
- Live GPS tracking of drivers
- In-app chat between customer and provider
- Fleet / commercial vehicle management
- Subscription or membership plans, multi-language, multi-currency

**Non-negotiable constraints:**
- All datetimes stored as `TIMESTAMPTZ` in UTC; displayed in IST (`Asia/Kolkata`, UTC+5:30) to all users
- All currency stored as `NUMERIC(12,2)` — NEVER `Float` in DB or Python
- Full Aadhaar number NEVER stored, logged, or transmitted after the Surepass callback
- RBAC enforced exclusively via FastAPI `Depends()` on every protected route — never inside business logic
- Every booking state transition writes a `BookingStatusHistory` row in the same DB transaction
- Page load < 2 s, booking confirmation < 3 s post-payment, provider search < 1.5 s
- Support 1,000 concurrent users at launch (PRD §8.1)

---

## §2. User Roles

| Role | How Created | Portal Path | `provider_id` set? |
|------|-------------|-------------|-------------------|
| `customer` | Self-register | `/customer/*` | No |
| `provider_owner` | Created by Admin | `/provider/*` | Yes |
| `provider_pricing_manager` | Created by Provider Owner | `/provider/*` | Yes |
| `provider_operations_manager` | Created by Provider Owner | `/provider/*` | Yes |
| `driver` | Created by Ops Manager or Owner | `/driver/*` | Yes |
| `admin` | Seeded manually | `/admin/*` | No |

**Customer KYC gate:** All customer routes except `/auth/*` and `/kyc/*` return `403 KYC_REQUIRED` until `users.kyc_status = verified`. (PRD §6.2.1a, §6.2.1)

**Driver KYC gate:** Driver accounts cannot be assigned tasks until `driver_kyc.overall_status = cleared`. (PRD §6.4.1 + Impl Plan Area 7)

---

## §3. Module Registry

| Module ID | Name | Backend Path | Frontend Path | Depends On | Priority |
|-----------|------|-------------|---------------|------------|----------|
| MOD-000 | Design System | — | /src/design-system | none | P0 |
| MOD-001 | Shared Types + Schemas | /app/schemas/common.py | /src/types/shared | none | P0 |
| MOD-002 | Core DB Models + Migrations | /app/models/ + /migrations/ | — | MOD-001 | P0 |
| MOD-003 | Auth + RBAC + JWT | /app/routers/auth.py + /app/dependencies/auth.py | /src/modules/auth | MOD-001, MOD-002 | P1 |
| MOD-004 | Razorpay Payments + Webhooks | /app/routers/webhooks.py + /app/services/payment_service.py | /src/modules/payments | MOD-001–MOD-003 | P1 |
| MOD-005 | Booking State Machine | /app/services/booking_state_machine.py | — | MOD-001–MOD-003 | P1 |
| MOD-006 | Customer KYC (Aadhaar + RC) | /app/routers/kyc.py + /app/integrations/surepass.py | /src/modules/kyc | MOD-001–MOD-005 | P1 |
| MOD-007 | Customer Profile + Vehicles | /app/routers/customers.py | /src/modules/customer | MOD-001–MOD-006 | P2 |
| MOD-008 | Provider Profile + Setup | /app/routers/provider_portal.py | /src/modules/provider | MOD-001–MOD-003 | P2 |
| MOD-009 | Service Menu | /app/routers/services.py | /src/modules/services | MOD-001–MOD-003, MOD-008 | P2 |
| MOD-010 | Discovery + Search + Ranking | /app/routers/providers.py + /app/services/ranking_service.py | /src/modules/discovery | MOD-001–MOD-003, MOD-008, MOD-009 | P2 |
| MOD-011 | Booking Flow + Slots | /app/routers/bookings.py + /app/services/slot_service.py | /src/modules/booking | MOD-001–MOD-010 | P2 |
| MOD-012 | Custom Quote Requests | /app/routers/quote_requests.py | /src/modules/quotes | MOD-001–MOD-011 | P2 |
| MOD-013 | Driver Portal + Tasks | /app/routers/driver.py | /src/modules/driver | MOD-001–MOD-005, MOD-011 | P2 |
| MOD-014 | Notifications (in-app + email + SMS) | /app/routers/notifications.py + /app/services/notification_service.py | /src/modules/notifications | MOD-001–MOD-013 | P3 |
| MOD-015 | Reviews + Ratings | /app/routers/reviews.py | /src/modules/reviews | MOD-001–MOD-005, MOD-011 | P3 |
| MOD-016 | Invoicing (per-booking + GST) | /app/routers/invoicing.py + /app/services/invoice_service.py | /src/modules/invoicing | MOD-001–MOD-005, MOD-011 | P3 |
| MOD-017 | Monthly Invoices + Slabs | /app/routers/admin.py (invoices) | /src/modules/admin/invoices | MOD-001–MOD-005, MOD-016 | P3 |
| MOD-018 | Background Jobs (Celery) | /app/jobs/ | — | MOD-001–MOD-017 | P3 |
| MOD-019 | Disputes | /app/routers/disputes.py | /src/modules/disputes | MOD-001–MOD-005, MOD-011 | P3 |
| MOD-020 | Admin Portal | /app/routers/admin.py | /src/modules/admin | MOD-001–MOD-019 | P3 |
| MOD-021 | Analytics | /app/routers/analytics.py | /src/modules/analytics | MOD-001–MOD-020 | P3 |
| MOD-022 | AI Search (RAG) | /app/rag/ + /app/routers/providers.py (ai-search) | /src/portals/customer/components/discovery/ | MOD-010, MOD-015, MOD-018 | P4 |
| MOD-023A | Vehicle Doc Scraping Pipeline | /app/scraping/ + /app/routers/admin.py | /src/modules/admin/scrape-queue/ | MOD-018, MOD-020 | P4 |
| MOD-023B | Vehicle Maintenance Agent | /app/agent/ + /app/routers/agent.py | /src/modules/agent/ | MOD-007, MOD-011, MOD-023A | P4 |
| MOD-024 | Vehicle Usage Tracking | /app/services/usage_service.py + /app/routers/customers.py | /src/portals/customer/components/usage/ | MOD-007, MOD-011 | P5 |
| MOD-025 | Maintenance Knowledge Base + Rules Engine | /app/maintenance/ | /src/portals/admin/pages/maintenance/ | MOD-023A, MOD-024, MOD-029 | P5 |
| MOD-026 | Proactive Maintenance Companion | /app/maintenance/insight_service.py + /app/jobs/maintenance_jobs.py | /src/portals/customer/components/maintenance/ | MOD-024, MOD-025 | P5 |
| MOD-027 | WhatsApp Channel Integration | /app/integrations/whatsapp.py + /app/routers/webhooks.py | — | MOD-014 | P5 |
| MOD-028 | Conversational Buddy Check-in Agent | /app/agent/buddy/ | — | MOD-024, MOD-027, MOD-030 | P5 |
| MOD-029 | Expert Role + Knowledge Curation | /app/routers/admin.py (expert) | /src/portals/admin/pages/expert/ | MOD-020, MOD-023A | P5 |
| MOD-030 | AI Platform Layer (orchestrator, context, routing) | /app/ai_platform/ | — | MOD-022, MOD-023B | P5 |

### Build Order — follows Impl Plan v1.0 priority

```
Phase 1 [sequential, must be solid before anything else]:
  MOD-002 (Core DB + Migrations)
    → MOD-003 (Auth + RBAC)
    → MOD-004 (Payments + Razorpay)
    → MOD-005 (Booking State Machine)

Phase 2 [parallel]:
  MOD-000 (Design System), MOD-001 (Shared Types),
  MOD-006 (Customer KYC), MOD-008 (Provider Profile)

Phase 3 [parallel]:
  MOD-007 (Customer + Vehicles), MOD-009 (Services), MOD-010 (Discovery)

Phase 4 [parallel]:
  MOD-011 (Booking + Slots), MOD-012 (Custom Quotes), MOD-013 (Driver Portal)

Phase 5 [parallel]:
  MOD-014 (Notifications), MOD-015 (Reviews), MOD-016 (Invoicing),
  MOD-017 (Monthly Invoices), MOD-018 (Jobs), MOD-019 (Disputes)

Phase 6 [sequential]:
  MOD-020 (Admin Portal) → MOD-021 (Analytics)

Phase 7 — v1.1 AI Features [BUILT — see §17–§18]:
  MOD-022 (AI Search), MOD-023A (Scraping Pipeline), MOD-023B (Maintenance Agent)

Phase 8 — v1.2 AI Maintenance Layer [see §19]:
  MOD-030 (AI Platform Layer)        [foundation — orchestrator, context, model routing]
    → MOD-024 (Vehicle Usage Tracking)
    → MOD-029 (Expert Role + Curation)
    → MOD-025 (Maintenance Knowledge Base + Rules Engine)
    → MOD-026 (Proactive Maintenance Companion)
    → MOD-027 (WhatsApp Channel)
    → MOD-028 (Conversational Buddy Check-in Agent)
```

---

## §4. API Contracts

### §4.1 Global Conventions
```
Base URL:      https://api.torqe.in/v1
Auth header:   Authorization: Bearer <access_token>
Pagination:    ?page=1&page_size=20 (default 20, max 100)
Sorting:       ?sort_by=created_at&order=desc
Dates:         ISO 8601 UTC — 2026-03-05T10:30:00Z
Timestamps:    All stored UTC, displayed IST to users

Success body:  { "data": <payload>, "meta": { "page": 1, "total": 100 } }
Error body:    { "error": { "code": "CONFLICT", "message": "...", "trace_id": "abc123" } }
```

### §4.2 Standard Error Codes
| HTTP | Error Code | When |
|------|-----------|------|
| 400 | `VALIDATION_ERROR` | Invalid or missing input fields |
| 401 | `UNAUTHORIZED` | Missing or malformed token |
| 401 | `TOKEN_EXPIRED` | Access token has expired; use refresh |
| 403 | `FORBIDDEN` | Valid token but insufficient role |
| 403 | `KYC_REQUIRED` | Customer kyc_status ≠ verified |
| 403 | `DRIVER_KYC_UNCLEARED` | Driver overall_status ≠ cleared |
| 403 | `PASSWORD_CHANGE_REQUIRED` | First login with auto-generated password |
| 404 | `NOT_FOUND` | Resource does not exist (or hidden for security) |
| 409 | `CONFLICT` | Slot taken, duplicate Aadhaar, vehicle quote locked |
| 409 | `AWAITING_APPROVAL_LOCK` | Provider cannot change status during awaiting_approval |
| 409 | `BOOKING_MODIFIED` | Optimistic lock: version mismatch |
| 409 | `SLOT_CONFLICT` | Two simultaneous payments for same slot |
| 410 | `GONE` | Resource expired (quote request, updated quote) |
| 422 | `UNPROCESSABLE` | Business rule violation (RC mismatch, RC expired, etc.) |
| 429 | `RATE_LIMITED` | Too many requests |
| 503 | `SERVICE_UNAVAILABLE` | Surepass or Razorpay API unreachable |

### §4.3 Auth Endpoints
| Method | Path | Auth | Request | Response |
|--------|------|------|---------|----------|
| POST | `/auth/register` | No | `RegisterDTO` | `AuthResult` |
| POST | `/auth/login` | No | `LoginDTO` | `AuthResult` |
| POST | `/auth/refresh` | Cookie `refresh_token` | — | `AuthResult` |
| POST | `/auth/logout` | Bearer | — | `{success: true}` |
| POST | `/auth/verify-email` | No | `{email, otp}` | `{success: true}` |
| POST | `/auth/reset-password/request` | No | `{email}` | `{success: true}` |
| POST | `/auth/reset-password/confirm` | No | `{email, otp, new_password}` | `{success: true}` |

```python
class RegisterDTO(BaseModel):
    name: str           # 1–100 chars
    email: EmailStr     # unique, case-insensitive
    phone: str          # AES-256 encrypted on write
    password: str       # min 8 chars, ≥1 number, ≥1 special char

class AuthResult(BaseModel):
    access_token: str   # JWT, 15-min expiry
    token_type: str = "bearer"
    user: UserPublic
    # refresh_token set as HttpOnly cookie, 7-day expiry, rotated on every use

class UserPublic(BaseModel):
    id: int
    name: str
    email: str
    role: str
    status: str
    provider_id: int | None
    kyc_status: str | None    # populated only for role = customer
    created_at: datetime
    # password_hash is NEVER included in any response schema
```

### §4.4 KYC Endpoints (Customer)
| Method | Path | Auth | Request | Response |
|--------|------|------|---------|----------|
| POST | `/kyc/aadhaar/initiate` | Bearer (customer, any kyc_status) | — | `{consent_url, session_id}` |
| GET | `/kyc/status` | Bearer (customer) | — | `{kyc_status, verified_at}` |
| POST | `/webhooks/surepass/aadhaar` | Internal HMAC | Surepass payload | `{success: true}` |
| POST | `/kyc/vehicle/verify` | Bearer (customer, kyc=verified) | `{registration_number}` | `Vehicle` |
| GET | `/admin/customers/{id}/kyc` | Bearer (admin) | — | `KYCDetail` |
| POST | `/admin/customers/{id}/kyc/flag` | Bearer (admin) | `{action: "flag"|"unflag", note}` | `{success: true}` |

**Rate limits (PRD §20.1 + Impl Plan Area 1):**
- `POST /kyc/aadhaar/initiate` → 3 req / user / hour (Surepass charges per API call)
- `POST /kyc/vehicle/verify` → 5 req / user / hour

### §4.5 Driver KYC Endpoints
| Method | Path | Auth | Request | Response |
|--------|------|------|---------|----------|
| POST | `/driver/kyc/aadhaar/initiate` | Bearer (driver, any kyc status) | — | `{consent_url, session_id}` |
| POST | `/webhooks/surepass/driver-aadhaar` | Internal HMAC | Surepass payload | `{success: true}` |
| POST | `/driver/kyc/driving-licence` | Bearer (driver, aadhaar=verified) | `{dl_number}` | `DriverKYC` |
| POST | `/driver/kyc/police-verification` | Bearer (driver) | `{document_url}` | `DriverKYC` |
| GET | `/driver/kyc/status` | Bearer (driver) | — | `{overall_status, steps}` |
| GET | `/admin/drivers/{id}/kyc` | Bearer (admin) | — | `DriverKYCDetail` |
| PUT | `/admin/drivers/{id}/kyc/clear` | Bearer (admin) | `{note}` | `{success: true}` |
| PUT | `/admin/drivers/{id}/kyc/reject` | Bearer (admin) | `{reason}` | `{success: true}` |

### §4.6 Customer Profile + Vehicle Endpoints
| Method | Path | Auth | Request | Response |
|--------|------|------|---------|----------|
| GET | `/customers/me` | Bearer (customer) | — | `CustomerProfile` |
| PUT | `/customers/me` | Bearer (customer) | `UpdateProfileDTO` | `CustomerProfile` |
| GET | `/customers/me/addresses` | Bearer (customer) | — | `Address[]` |
| POST | `/customers/me/addresses` | Bearer (customer) | `AddressDTO` | `Address` |
| DELETE | `/customers/me/addresses/{id}` | Bearer (customer) | — | `{success: true}` |
| GET | `/customers/me/vehicles` | Bearer (customer, kyc=verified) | — | `Vehicle[]` |
| GET | `/customers/me/vehicles/{id}` | Bearer (customer) | — | `Vehicle` |
| DELETE | `/customers/me/vehicles/{id}` | Bearer (customer) | — | `{success: true}` |
| GET | `/customers/me/bookings` | Bearer (customer) | `?status=&page=` | `PaginatedBookings` |

```python
class Vehicle(BaseModel):
    id: int
    customer_id: int
    registration_number: str   # normalised: uppercase, no spaces/hyphens e.g. KA01AB1234
    make: str
    model: str
    year: int
    fuel_type: Literal["petrol", "diesel", "electric", "cng"]
    vehicle_type: Literal["car", "two_wheeler"]
    verification_source: str   # "digilocker"
    verification_status: str   # "verified"
    rc_expiry_date: date | None
    status: Literal["active", "deleted"]
    # rc_owner_name: NEVER returned in any response — AES-256 encrypted at rest
```

### §4.7 Discovery Endpoints
| Method | Path | Auth | Request | Response |
|--------|------|------|---------|----------|
| GET | `/providers` | Public | `SearchProvidersParams` | `PaginatedProviders` |
| GET | `/providers/{id}` | Public | — | `ProviderPublicProfile` |
| GET | `/providers/{id}/services` | Public | — | `ServiceListing[]` |
| GET | `/providers/{id}/slots` | Public | `?date=YYYY-MM-DD` | `TimeSlot[]` |

```python
class SearchProvidersParams(BaseModel):
    city: str | None
    query: str | None
    service_type: str | None
    min_rating: float | None
    vehicle_type: Literal["car", "two_wheeler"] | None
    available_today: bool = False
    available_this_week: bool = False
    lat: float | None        # for haversine proximity sort
    lng: float | None
    page: int = 1
    page_size: int = 20

class TimeSlot(BaseModel):
    time: str                # "09:00", "10:00" etc.
    available: bool
    reason: str | None       # "advance_window" | "fully_booked" | "blocked_date"
```

### §4.8 Booking Endpoints

> **Slot soft-lock is an internal mechanism only.** There is no public `POST /bookings/hold-slot`
> endpoint. When a customer submits `POST /bookings`, the server writes the Redis soft-lock
> (`slot_lock:{provider_id}:{date}:{hour}`, TTL 300 s) and acquires the PostgreSQL advisory lock
> in the same server-side flow before creating the Razorpay order. No separate client call required.

| Method | Path | Auth | Request | Response |
|--------|------|------|---------|----------|
| POST | `/bookings` | Bearer (customer, kyc=verified) | `CreateBookingDTO` | `{razorpay_order_id, booking_draft_id, amount, currency}` |
| POST | `/webhooks/razorpay` | Internal HMAC | Razorpay event payload | `{success: true}` |
| GET | `/customers/me/bookings/{id}` | Bearer (customer) | — | `BookingDetail` |
| POST | `/bookings/{id}/cancel` | Bearer (customer / admin) | `{reason?}` | `Booking` |
| POST | `/bookings/{id}/accept` | Bearer (ops_manager) | — | `Booking` |
| POST | `/bookings/{id}/reject` | Bearer (ops_manager) | `{reason}` | `Booking` |
| PUT | `/bookings/{id}/status` | Bearer (ops_manager) | `{status}` | `Booking` |
| POST | `/bookings/{id}/updated-quote` | Bearer (ops_manager) | `UpdatedQuoteDTO` | `UpdatedQuote` |
| POST | `/bookings/{id}/updated-quote/respond` | Bearer (customer) | `{action: "approve"|"reject"}` | `Booking` |
| GET | `/bookings/{id}/updated-quote/active` | Bearer (customer / ops_manager) | — | `UpdatedQuote` |
| POST | `/bookings/{id}/payment` | Bearer (customer) | — | `{razorpay_order_id, amount}` |
| POST | `/bookings/{id}/mark-paid-at-garage` | Bearer (ops_manager) | — | `Booking` |
| POST | `/bookings/{id}/invoice` | Bearer (owner) | — | `Invoice` |
| POST | `/provider/bookings/{id}/cancellation-request` | Bearer (ops_manager) | `{reason}` | `CancellationRequest` |
| GET | `/admin/bookings/{id}/cancellation-request` | Bearer (admin) | — | `CancellationRequest` |
| PUT | `/admin/bookings/{id}/cancellation-request` | Bearer (admin) | `{action: "approve"|"reject", note}` | `CancellationRequest` |

```python
class CreateBookingDTO(BaseModel):
    provider_id: int
    service_id: int
    vehicle_id: int
    scheduled_at: datetime        # IST — must be ≥ now_ist + 2h, rounded up to next full hour
    delivery_mode: Literal["self_dropoff", "pickup"]
    pickup_address: str | None    # required when delivery_mode=pickup; AES-256 encrypted at rest
    pickup_time: datetime | None  # required when delivery_mode=pickup
    idempotency_key: str          # client-generated: "{customer_id}:{provider_id}:{scheduled_at_epoch}"

class BookingStatus(str, Enum):
    # PRD §7.1 — canonical status values only. No "cancellation_requested" status.
    # Provider post-confirmation cancellation uses a separate CancellationRequests table;
    # the booking stays `confirmed` throughout that process.
    pending            = "pending"
    confirmed          = "confirmed"
    in_progress        = "in_progress"
    awaiting_approval  = "awaiting_approval"
    ready              = "ready"
    completed          = "completed"
    cancelled          = "cancelled"
```

**`at_garage` repair payment → `completed` path:**
When `repair_payment_mode = at_garage`, the booking moves `ready → completed` via
`POST /bookings/{id}/mark-paid-at-garage` (ops_manager auth). This endpoint atomically sets
`repair_payment_status = paid` and transitions `status = completed` in a single transaction.
No Razorpay order is created for at-garage payments.

### §4.9 Quote Request Endpoints
| Method | Path | Auth | Request | Response |
|--------|------|------|---------|----------|
| POST | `/quote-requests` | Bearer (customer, kyc=verified) | `CreateQuoteRequestDTO` | `QuoteRequest` |
| GET | `/quote-requests` | Bearer (customer / provider) | `?status=&page=` | `QuoteRequest[]` |
| GET | `/quote-requests/{id}` | Bearer (customer / ops_manager) | — | `QuoteRequest` |
| POST | `/quote-requests/{id}/respond` | Bearer (ops_manager) | `{quoted_price, quoted_duration_mins}` | `QuoteRequest` |
| POST | `/quote-requests/{id}/approve` | Bearer (customer) | — | `{razorpay_order_id, amount}` |
| POST | `/quote-requests/{id}/decline` | Bearer (customer) | — | `QuoteRequest` |
| DELETE | `/quote-requests/{id}` | Bearer (customer) | — | `{success: true}` |
| POST | `/quote-requests/{id}/s3-upload-url` | Bearer (customer) | `{filename, content_type}` | `{presigned_url, s3_key}` |

### §4.10 Driver Task Endpoints
| Method | Path | Auth | Request | Response |
|--------|------|------|---------|----------|
| GET | `/driver/tasks` | Bearer (driver) | `?date=YYYY-MM-DD` | `DriverTask[]` |
| GET | `/driver/tasks/{id}` | Bearer (driver) | — | `DriverTask` |
| PUT | `/driver/tasks/{id}/status` | Bearer (driver) | `{status}` | `DriverTask` |
| POST | `/provider/bookings/{id}/assign-driver` | Bearer (ops_manager / owner) | `{driver_id}` | `DriverTask` |
| PUT | `/provider/bookings/{id}/reassign-driver` | Bearer (ops_manager / owner) | `{driver_id}` | `DriverTask` |

### §4.11 Notification Endpoints
| Method | Path | Auth | Request | Response |
|--------|------|------|---------|----------|
| GET | `/notifications` | Bearer (any) | `?is_read=false&page=` | `Notification[]` |
| GET | `/notifications/unread-count` | Bearer (any) | — | `{count: 3}` |
| PUT | `/notifications/mark-all-read` | Bearer (any) | — | `{success: true}` |
| PUT | `/notifications/{id}/read` | Bearer (any) | — | `{success: true}` |

**Polling strategy:** Frontend polls `/notifications/unread-count` every 30 s on active pages; no WebSocket required in v1.0.

### §4.12 Review Endpoints
| Method | Path | Auth | Request | Response |
|--------|------|------|---------|----------|
| POST | `/reviews` | Bearer (customer, kyc=verified) | `CreateReviewDTO` | `Review` |
| GET | `/reviews` | Public | `?reviewee_type=provider&reviewee_id=5` | `Review[]` |
| POST | `/reviews/{id}/report` | Bearer (provider / driver) | `{reason}` | `{success: true}` |
| GET | `/admin/reviews` | Bearer (admin) | `?status=flagged` | `Review[]` |
| PUT | `/admin/reviews/{id}` | Bearer (admin) | `{action: "publish"|"remove"}` | `Review` |

### §4.13 Dispute Endpoints
| Method | Path | Auth | Request | Response |
|--------|------|------|---------|----------|
| POST | `/disputes` | Bearer (customer / ops_manager) | `{booking_id, description}` | `Dispute` |
| GET | `/admin/disputes` | Bearer (admin) | `?status=open` | `Dispute[]` |
| GET | `/admin/disputes/{id}` | Bearer (admin) | — | `DisputeDetail` |
| PUT | `/admin/disputes/{id}` | Bearer (admin) | `{status, resolution?}` | `Dispute` |
| POST | `/admin/disputes/{id}/message` | Bearer (admin) | `{recipient_role, message}` | `{success: true}` |

### §4.14 Admin Endpoints
| Method | Path | Auth | Description |
|--------|------|------|-------------|
| POST | `/admin/providers` | Admin | Create provider account + email credentials |
| GET | `/admin/providers` | Admin | List providers — filterable by city, status, invoice_status |
| PUT | `/admin/providers/{id}` | Admin | Edit provider profile or status |
| POST | `/admin/providers/{id}/slabs` | Admin | Replace slab structure (full replace, not append) |
| GET | `/admin/bookings` | Admin | All bookings platform-wide with filters |
| PUT | `/admin/bookings/{id}/status` | Admin | Override any non-terminal status (note mandatory) |
| GET | `/admin/invoices` | Admin | Monthly invoices — filterable |
| PUT | `/admin/invoices/{id}/settle` | Admin | Mark settled, reinstate provider |
| PUT | `/admin/invoices/{id}/extend-grace` | Admin | Extend due date with mandatory note |
| GET | `/admin/config` | Admin | List all PlatformConfig entries |
| PUT | `/admin/config` | Admin | Upsert config value by key (logged to AdminLogs) |
| GET | `/admin/analytics` | Admin | Dashboard metrics |
| GET | `/admin/logs` | Admin | Audit trail — filterable by entity_type / entity_id |
| GET | `/admin/reconciliation` | Admin | Open reconciliation alerts |
| PUT | `/admin/reconciliation/{id}/resolve` | Admin | Mark alert resolved with note |

---

## §5. Booking State Machine

### §5.1 Canonical Status Transition Table (PRD §7.1)

> `cancellation_requested` is NOT a booking status. Post-confirmation provider cancellations are
> tracked via a separate `cancellation_requests` table. The booking remains `confirmed`
> throughout that admin review process.

| From Status | To Status | Actor | Precondition | Side Effects |
|---|---|---|---|---|
| *(none)* | `pending` | System | `payment.captured` webhook received, idempotency key unused | Booking record created, slot hard-locked (Redis TTL cleared, PG advisory lock released). BookingStatusHistory written. Notify: customer (confirmed), provider (new booking) |
| `pending` | `confirmed` | ops_manager | Provider active, booking in pending | Slot confirmed. BookingStatusHistory written. Notify: customer (booking accepted) |
| `pending` | `cancelled` | ops_manager | Booking in pending | Booking Fee refund Celery task dispatched, slot released. BookingStatusHistory written. Notify: customer (booking rejected) |
| `pending` | `cancelled` | System (24 h timeout) | 24 h elapsed, no provider action | Full Booking Fee refund dispatched, slot released. Strike NOT logged. Notify: customer (auto-cancelled) |
| `confirmed` | `in_progress` | ops_manager | Booking confirmed | BookingStatusHistory written. Notify: customer (repair started) |
| `in_progress` | `awaiting_approval` | ops_manager | Booking in_progress, no pending UpdatedQuote | UpdatedQuote record created, 24 h expiry set, provider status-update lock active. BookingStatusHistory written. Notify: customer (updated quote received — in-app + email + SMS) |
| `awaiting_approval` | `in_progress` | customer (approve) | UpdatedQuote pending and not expired | UpdatedQuote → `approved`, `repair_cost += extra_cost` (atomic transaction), version++. BookingStatusHistory written. Notify: provider (customer approved) |
| `awaiting_approval` | `in_progress` | customer (reject) | UpdatedQuote pending and not expired | UpdatedQuote → `rejected`, invoice note written, version++. BookingStatusHistory written. Notify: provider (customer rejected) |
| `awaiting_approval` | `in_progress` | System (24 h timeout) | 24 h elapsed, no customer response | UpdatedQuote → `expired`, invoice note written, version++. BookingStatusHistory written. Notify: customer + provider (quote expired) |
| `in_progress` | `ready` | ops_manager | Booking in_progress (not awaiting_approval) | Per-booking Invoice generated, repair payment order created (if online mode). Slot remains locked. BookingStatusHistory written. Notify: customer (vehicle ready — in-app + email + SMS), driver (return trip ready, if pickup booking) |
| `ready` | `completed` | System | `repair_payment_status = paid` (online) OR ops_manager calls `mark-paid-at-garage` (at_garage) | BookingStatusHistory written. Notify: customer (booking completed) |
| `confirmed` | *booking stays* `confirmed` | ops_manager | Booking confirmed | `CancellationRequest` record created (status = pending). Booking status does NOT change. Notify: admin (cancellation request received) |
| *`confirmed` + CancellationRequest approved* | `cancelled` | admin | CancellationRequest exists and is pending | Booking Fee refunded, cancellation strike logged, slot released. BookingStatusHistory written. Notify: customer + provider (admin decision) |
| *`confirmed` + CancellationRequest rejected* | *booking stays* `confirmed` | admin | CancellationRequest exists and is pending | CancellationRequest → `rejected`. Booking continues normally. Notify: provider (request rejected) |
| Any non-terminal | `cancelled` | admin (override) | Note mandatory | Full Booking Fee refund if applicable. AdminLog written (log-before-act). BookingStatusHistory written. Notify: customer + provider |

**Terminal statuses:** `completed` and `cancelled`. No further transitions are allowed from either.

**`awaiting_approval` lock (PRD §7.1):** While `booking.status = awaiting_approval`, the Operations Manager UI disables all status-change controls. Any API call to change status returns `409 AWAITING_APPROVAL_LOCK`. Admin override is permitted but must carry a mandatory note and is logged to AdminLogs.

**Optimistic locking:** Every `UPDATE bookings SET ... WHERE id = ? AND version = ?`. Zero rows updated → `409 BOOKING_MODIFIED`. On success the service layer sets `version = version + 1`.

### §5.2 Driver Task State Machine (PRD §7.2)

> Applies only to bookings where `delivery_mode = pickup`. One `DriverTask` row per booking (UNIQUE constraint).

| From | To | Actor | Precondition |
|------|----|-------|--------------|
| *(none)* | `assigned` | ops_manager | `delivery_mode = pickup`; driver KYC `overall_status = cleared` |
| `assigned` | `en_route_to_customer` | driver | — |
| `en_route_to_customer` | `vehicle_picked_up` | driver | — |
| `vehicle_picked_up` | `delivered_to_garage` | driver | — |
| `delivered_to_garage` | `en_route_return` | driver | `booking.status = ready` (PRD §7.2) |
| `en_route_return` | `returned_to_customer` | driver | — |

Every driver task status update triggers a customer in-app notification.

---

## §6. Business Rules

### §6.1 Authentication (PRD §6.1)
- BR-AUTH-001: Email unique system-wide, case-insensitive. (PRD §6.1)
- BR-AUTH-002: Password requirements: min 8 chars, ≥1 number, ≥1 special character. (PRD §6.1)
- BR-AUTH-003: Passwords stored as bcrypt hash, cost factor 12. (PRD §8.2)
- BR-AUTH-004: 5 consecutive failed login attempts → account locked for exactly 15 minutes. Lockout counter stored in Redis for performance (PRD §6.1, §20.1).
- BR-AUTH-005: JWT access token: 15-min expiry. Refresh token: 7-day expiry, rotated on every use, invalidated on logout. (PRD §6.1)
- BR-AUTH-006: All active refresh tokens invalidated on password change. (PRD §6.1)
- BR-AUTH-007: Auto-generated passwords (provider staff, drivers) → `403 PASSWORD_CHANGE_REQUIRED` on first authenticated request, before any other action. (PRD §6.1)
- BR-AUTH-008: Customers self-register. All other roles created by the role directly above them (see §2). (PRD §4.1–4.4)
- BR-AUTH-009: Email OTP verification required before customer's first feature access. OTP valid 10 minutes, single-use. (PRD §6.2.1)
- BR-AUTH-010: Password reset OTP: valid 10 minutes, single-use, delivered to registered email address. (PRD §6.1)

### §6.2 Customer KYC — Aadhaar (PRD §6.2.1a, §3.9, §OD-7, §OD-9, §OD-10)
- BR-KYC-001: Customer cannot access ANY feature — including browsing providers — until `kyc_status = verified`. Every protected customer endpoint enforced by `require_kyc_verified()` dependency. (PRD §6.2.1a)
- BR-KYC-002: Aadhaar KYC is mandatory immediately after first login — customer is redirected to KYC screen and cannot navigate away. (PRD §6.2.1a, §OD-7)
- BR-KYC-003: Full 12-digit Aadhaar number MUST NEVER appear in any DB column, log line, API response body, or error message at any point in the flow. (PRD §20.2)
- BR-KYC-004: Only masked Aadhaar (e.g. `"XXXX-XXXX-1234"`) is stored in `CustomerKYC`. (PRD §20.2)
- BR-KYC-005: One Aadhaar per platform account — attempting to use an already-verified Aadhaar on a second account results in `kyc_status = failed` for the second account. (PRD §OD-9, §25.1)
- BR-KYC-006: `CustomerKYC.verified_name` is locked after KYC verification — the customer cannot edit it under any circumstances. (PRD §6.2.1a)
- BR-KYC-007: `verified_name` and `date_of_birth` stored AES-256 encrypted in the DB via `EncryptedString` TypeDecorator. (PRD §20.2, Impl Plan Area 1)
- BR-KYC-008: Rate limit on `POST /kyc/aadhaar/initiate`: 3 requests per user per hour (Surepass charges per API call). (Impl Plan Area 1)
- BR-KYC-009: If Surepass API does not respond within 10 s → return `503 SERVICE_UNAVAILABLE`; `kyc_status` stays `pending`; customer retries. (Impl Plan Area 1)
- BR-KYC-010: Admin can flag KYC for fraud investigation → customer access blocked within one access token TTL (max 15 min). (PRD §23, Impl Plan Area 1)
- BR-KYC-011: Duplicate Surepass callback received → check `CustomerKYC` existence first; if already verified, return `200` and skip all writes (idempotent). (Impl Plan Area 1)

### §6.3 Vehicle RC Verification (PRD §6.2.2, §OD-8, §OD-10)
- BR-VEH-001: Customer must have `kyc_status = verified` before adding any vehicle. (PRD §6.2.2)
- BR-VEH-002: Vehicle is added by registration number only — all vehicle fields (make, model, year, fuel type, vehicle type) are auto-populated from the DigiLocker RC response. Manual entry is not allowed at the API level. (PRD §6.2.2)
- BR-VEH-003: Registration number normalised before Surepass API call and DB storage: strip all whitespace and hyphens, convert to uppercase. Example: `"ka01 ab-1234"` → `"KA01AB1234"`. (Impl Plan Area 2)
- BR-VEH-004: RC registered owner name must match `CustomerKYC.verified_name` with ≥ 90% token sort ratio (via `thefuzz` / `python-Levenshtein`). (PRD §6.2.2, Impl Plan Area 2)
- BR-VEH-005: Match threshold stored in `PlatformConfig` as `kyc_name_match_threshold` (default `90`) — tunable without a code deploy. (Impl Plan Area 2)
- BR-VEH-006: Below threshold or RC not found in DigiLocker → `422 RC_NAME_MISMATCH` or `422 RC_NOT_FOUND`; no vehicle created. Hard block — no bypass. (PRD §6.2.2, §OD-8)
- BR-VEH-007: RC expiry date in the past → `422 RC_EXPIRED`; no vehicle created. (Impl Plan Area 2)
- BR-VEH-008: `registration_number` unique platform-wide — same vehicle cannot appear on two customer accounts. (PRD §25.1)
- BR-VEH-009: Max vehicles per account = `PlatformConfig.max_vehicles_per_customer` (default `5`). (PRD §6.2.2)
- BR-VEH-010: Cannot soft-delete a vehicle that has an active booking. Returns `409 BOOKING_ACTIVE`. (PRD §6.2.2)
- BR-VEH-011: `Vehicles.rc_owner_name` stored AES-256 encrypted and NEVER returned in any API response. (PRD §20.2, Impl Plan Area 2)
- BR-VEH-012: Unknown RTO vehicle class codes are mapped to `"car"` as a safe default; an alert is logged to `ReconciliationAlerts` for admin review. (Impl Plan Area 2)

### §6.4 Bookings (PRD §7.1, §12)
- BR-BOOK-001: A booking record is only created after the Razorpay `payment.captured` webhook is received and verified. Payment failure → no booking, no charge retained. (PRD §8.4, §11.1)
- BR-BOOK-002: Minimum advance booking: 2 hours from current IST time, rounded up to the next full hour. Enforced server-side. (PRD §12.1, §12.2)
- BR-BOOK-003: Slot soft-lock: Redis key `slot_lock:{provider_id}:{date}:{hour}`, TTL 300 s, written server-side at the start of `POST /bookings`. No public hold-slot endpoint. (PRD §12.4, Impl Plan Area 5)
- BR-BOOK-004: Slot hard-lock via PostgreSQL advisory lock inside the Razorpay order creation transaction. Two simultaneous successful payments for the same slot → second receives `409 SLOT_CONFLICT`. (Impl Plan Area 5)
- BR-BOOK-005: A provider can only reject a booking while it is in `pending` status. Post-confirmation cancellation requires submission of a `CancellationRequest` and admin approval. (PRD §7.1, §13)
- BR-BOOK-006: Provider post-confirmation cancellation approved by admin → strike counted against provider. 3 admin-approved strikes in 30 days → `ServiceProviders.flagged_for_review = true`. (PRD §13)
- BR-BOOK-007: System auto-cancel (24 h timeout on `pending`) → full Booking Fee refund, strike NOT logged against provider. (PRD §12.5)
- BR-BOOK-008: `repair_cost` set at booking creation time: `service.price` for standard bookings; `quoted_price` for custom quote bookings. (Impl Plan Gap G-7)
- BR-BOOK-009: `booking_fee` snapshotted from `PlatformConfig.booking_fee` at booking creation and stored on the `Bookings` record. Never recomputed from PlatformConfig after creation. (PRD §11.1, Impl Plan Gap G-12)
- BR-BOOK-010: Provider CANNOT update booking status while `booking.status = awaiting_approval`. Returns `409 AWAITING_APPROVAL_LOCK`. (PRD §7.1, §10.2)
- BR-BOOK-011: Optimistic locking on all booking updates: `WHERE id = ? AND version = ?`. Zero rows → `409 BOOKING_MODIFIED`. (PRD §26.2, Impl Plan Area 4)
- BR-BOOK-012: Every booking state transition writes an immutable `BookingStatusHistory` row in the same DB transaction. (PRD §27)
- BR-BOOK-013: `Bookings.pickup_address` stored AES-256 encrypted. (PRD §20.2)
- BR-BOOK-014: Provider cannot be suspended from *completing* already-confirmed bookings. Suspension only blocks new bookings. (Impl Plan Gap G-8)

### §6.5 Cancellation + Refunds (PRD §13)
- BR-CANCEL-001: Customer cancels > 2 hours before scheduled appointment → full Booking Fee refund dispatched via Celery within 1 hour. (PRD §13)
- BR-CANCEL-002: Customer cancels ≤ 2 hours before scheduled appointment → Booking Fee forfeited (retained by Torqe). (PRD §13, §OD-3)
- BR-CANCEL-003: The 2-hour threshold is always computed server-side in IST: `scheduled_at_ist - now_ist > 2h`. (PRD §13)
- BR-CANCEL-004: Provider rejects pending booking → full Booking Fee refund dispatched automatically. (PRD §13)
- BR-CANCEL-005: System auto-cancel on 24 h timeout → full refund, no strike. (PRD §12.5)
- BR-CANCEL-006: Admin-approved provider cancellation → full refund, strike logged. (PRD §13)
- BR-CANCEL-007: Customer cannot cancel a booking in `in_progress`, `awaiting_approval`, `ready`, or `completed` status. Returns `422 CANCELLATION_NOT_ALLOWED`. (PRD §13)
- BR-CANCEL-008: Refund Celery task: 5 retries with exponential backoff (30 s, 60 s, 120 s, 240 s, 480 s). After all retries exhausted → dead-letter to `FailedJobs` and admin alert. (Impl Plan Area 3, Area 10)
- BR-CANCEL-009: Admin override cancellation always triggers a full Booking Fee refund regardless of the 2-hour rule. (Impl Plan Area 4)

### §6.6 Updated Quotes — Mid-Repair (PRD §3.8, §7.1, §10.2, §OD-6)
- BR-UPDQ-001: Provider can send an updated quote only while `booking.status = in_progress`. (PRD §7.1)
- BR-UPDQ-002: Only one active updated quote per booking at a time (`status = pending`). A second attempt while one is pending returns `409 AWAITING_APPROVAL_LOCK`. (PRD §10.2)
- BR-UPDQ-003: Customer has exactly 24 hours from `sent_at` to approve or reject. (PRD §3.8)
- BR-UPDQ-004: On approval → `repair_cost += extra_cost` and `booking.status = in_progress` in a single atomic transaction. (PRD §7.1)
- BR-UPDQ-005: On rejection or 24 h expiry → original scope only, `booking.status = in_progress`, issue_description written to `Invoices.additional_issue_note`. (PRD §7.1, §10.2)
- BR-UPDQ-006: No limit on the total number of updated quotes per booking (OD-6 resolved). Provider may send another after each resolution. (PRD §OD-6)
- BR-UPDQ-007: `expire_updated_quotes` Celery job runs every 15 min. Idempotent: checks `status = pending` before writing. (Impl Plan Area 6)
- BR-UPDQ-008: `UpdatedQuotes.expires_at = sent_at + 24h`. If customer approves in the final second before the expiry job fires, the job's `UPDATE WHERE status='pending'` affects 0 rows — idempotent and correct. (Impl Plan Area 6)

### §6.7 Custom Quote Requests (PRD §3.7, §6.2.5, §10.1)
- BR-CREQ-001: One active quote request per vehicle at a time (vehicle lock: any row with `status IN ('pending', 'quote_sent')` for the same `vehicle_id`). (PRD §10.1)
- BR-CREQ-002: `problem_description` max 1,000 characters. Up to 5 photo attachments uploaded directly to S3 via pre-signed URL. (Impl Plan Area 9)
- BR-CREQ-003: Quote request expires 48 hours after creation. Provider receives a 24-hour reminder notification. (PRD §10.1, Impl Plan Area 9)
- BR-CREQ-004: Once the provider responds with `quoted_price`, the price cannot be revised. (PRD §10.1)
- BR-CREQ-005: Customer approving a quote triggers a Razorpay Booking Fee order — same flow as a standard booking. (PRD §10.1, §11.1)
- BR-CREQ-006: Customer approval + subsequent payment failure → quote status stays `quote_sent`; customer may retry payment. (PRD §10.1)
- BR-CREQ-007: Provider submitting response after 48 h expiry → `410 GONE`. (Impl Plan Area 9)

### §6.8 Reviews + Ratings (PRD §3.5, §16)
- BR-REV-001: Review submission only allowed after `booking.status = completed`. (PRD §16)
- BR-REV-002: One review per booking per `reviewee_type`. Enforced by UNIQUE constraint on `(booking_id, reviewee_type, reviewee_id)`. (PRD §25.1)
- BR-REV-003: Reviews cannot be edited after submission. (PRD §16)
- BR-REV-004: Rating: integer 1–5 (required). Comment: optional text, max 500 characters. (PRD §16)
- BR-REV-005: If `review.created_at - booking.completed_at < 30 s` → review auto-flagged as suspected spam. Reference time: `booking.completed_at`. (PRD §16.2, Impl Plan Gap G-10)
- BR-REV-006: Review bombing: > 5 reviews in 24 hours from different accounts flagged for moderation. (PRD §21.3)
- BR-REV-007: Only `published` reviews contribute to the provider's `rating_score` and `review_count`. `flagged` and `removed` reviews are excluded. (PRD §16)

### §6.9 Payments + Invoicing (PRD §11, §6.5.5)
- BR-PAY-001: Booking Fee amount read from `PlatformConfig.booking_fee` at booking creation and locked onto the Booking record. (PRD §11.1)
- BR-PAY-002: All Razorpay webhook requests: verify HMAC-SHA256 signature using `X-Razorpay-Signature` header before any processing. Return `400` on failure. (PRD §11.4, Impl Plan Area 3)
- BR-PAY-003: Webhook idempotency: check `PaymentEvents.gateway_event_id` before processing. If found, return `200 OK` and skip. (PRD §11.2, §11.4)
- BR-PAY-004: Webhook processing error → return `500` so Razorpay retries. Idempotency check prevents double-processing on retry. (PRD §11.4)
- BR-PAY-005: `repair_payment_mode` (`online` or `at_garage`) is captured at checkout and drives the `ready → completed` path. (PRD §11.1)
- BR-PAY-006: Per-booking invoice generated when ops_manager transitions booking to `ready`. (PRD §7.1)
- BR-PAY-007: Monthly provider invoices generated by Celery at 00:01 IST on the 1st of each month (billing covers the previous month). UNIQUE constraint on `(provider_id, month, year)` makes the job idempotent. (PRD §6.5.2, §11, Impl Plan Area 8)
- BR-PAY-008: Monthly invoice due 7 days after generation. `auto_suspend_providers` Celery job runs daily 08:00 IST; suspends providers where invoice is overdue by more than 7 days. (PRD §41.4)
- BR-PAY-009: Admin marking an invoice settled also immediately reinstates the provider. Grace period extension also reinstates immediately. (Impl Plan Area 8)
- BR-PAY-010: Provider receives 100% of the repair cost directly from the customer. Torqe's revenue comes only from Booking Fee + Monthly Platform Fee. (PRD §41.3)
- BR-PAY-011: Daily reconciliation job at 02:00 IST compares Razorpay settlement report against `PaymentEvents`. Mismatches logged to `ReconciliationAlerts`. (PRD §11.5)

### §6.10 Slots + Capacity (PRD §12)
- BR-SLOT-001: Slots are computed on-the-fly from working hours and existing bookings. There is no `Slots` table. (PRD §12.1, Impl Plan Area 5)
- BR-SLOT-002: Slot granularity: fixed 1-hour blocks. (PRD §12.1, §OD-1)
- BR-SLOT-003: Minimum advance booking: 2 hours from current IST time, rounded up to the next full hour. (PRD §12.2)
- BR-SLOT-004: `bay_count` is set and updated by the Provider Owner from the settings panel. Admin cannot modify it. (PRD §12.1)
- BR-SLOT-005: Slot available if `active_bookings_at_hour + redis_soft_locks_at_hour < bay_count`. (Impl Plan Area 5)
- BR-SLOT-006: Blocked dates and provider closed days yield zero slots in the API response. (PRD §12.1)

### §6.11 Search Ranking (PRD §21)
- BR-RANK-001: `ServiceProviders.ranking_score` stores only the 60 % base score: Bayesian rating (30 %) + acceptance rate (15 %) + booking volume (10 %) + profile completeness (5 %). (PRD §21.1)
- BR-RANK-002: Proximity (40 %) computed at query time via haversine — NOT stored in `ranking_score`, because it is per-customer. (PRD §21.1)
- BR-RANK-003: Final sort: `ranking_score × proximity_weight DESC`. (PRD §21.1)
- BR-RANK-004: Bayesian rating: `(v / (v + m)) × R + (m / (v + m)) × C` where `m = PlatformConfig.bayesian_min_reviews` (default `10`) and `C` = platform average (computed nightly). (PRD §21.1)
- BR-RANK-005: Ranking score recalculated nightly at 03:00 IST. (PRD §21.3, §21.4)
- BR-RANK-006: System auto-cancellations (24 h timeout) do NOT count against the provider's acceptance rate. (PRD §21.3, §22)
- BR-RANK-007: Tie-break: `review_count DESC`, then `created_at ASC` (oldest = more established). (PRD §21.2)

### §6.12 PII + Security (PRD §20.2, §8.2)
- BR-SEC-001: AES-256 encrypted at application layer via `EncryptedString` SQLAlchemy TypeDecorator (see §7): `Users.phone`, `Bookings.pickup_address`, `CustomerKYC.verified_name`, `CustomerKYC.date_of_birth`, `Vehicles.rc_owner_name`, `DriverKYC.verified_name`, `DriverKYC.date_of_birth`. (PRD §20.2)
- BR-SEC-002: `password_hash` NEVER returned in any Pydantic response schema. Enforced at schema definition level, not conditionally. (PRD §8.2, Impl Plan §RBAC)
- BR-SEC-003: Soft-deleted user accounts retained 90 days then hard-deleted; booking records anonymised. (PRD §20.3)
- BR-SEC-004: Contract PDFs stored in S3 with server-side encryption (SSE-S3). (PRD §20.2)
- BR-SEC-005: All admin override actions logged to `AdminLogs` with `admin_id`, `action`, `entity_type`, `entity_id`, `note` (mandatory), `result`. Log written BEFORE the action (log-before-act). (PRD §20.4, Impl Plan Area 18)
- BR-SEC-006: Brute-force lockout counter stored in Redis, not the DB. (PRD §20.1)
- BR-SEC-007: All rate limits enforced via Redis. (PRD §20.1)

### §6.13 Rate Limits (PRD §20.1 — exact values)

| Endpoint | Limit | Window | Notes |
|----------|-------|--------|-------|
| `POST /auth/login` | 5 req | per IP per minute | Brute-force protection |
| `POST /auth/register` | 3 req | per IP per minute | Spam prevention |
| `POST /auth/reset-password/request` | 3 req | per email per hour | Prevent email flooding |
| `POST /kyc/aadhaar/initiate` | 3 req | per user per hour | Surepass charges per call |
| `POST /kyc/vehicle/verify` | 5 req | per user per hour | Surepass charges per call |
| `POST /bookings` | 10 req | per user per minute | (PRD §20.1) |
| `GET /providers` (search) | 60 req | per user per minute | (PRD §20.1) |
| `POST /webhooks/razorpay` | 100 req | per minute (IP whitelist) | (PRD §20.1) |

All breaches return `429 RATE_LIMITED`. Brute-force: 5 failed logins → 15-minute lockout.

### §6.14 Feature Flags (PlatformConfig keys)
| Key | Default | Controls |
|-----|---------|----------|
| `ff_pickup_enabled` | `true` | Enable / disable pickup option globally |
| `ff_custom_quotes_enabled` | `true` | Enable / disable custom quote flow |
| `ff_updated_quotes_enabled` | `true` | Enable / disable mid-repair updated quotes |
| `ff_online_payment_enabled` | `true` | If `false`, only at-garage payment accepted |
| `ff_kyc_maintenance_mode` | `false` | Show KYC maintenance message (Surepass downtime) |

All flags readable via `GET /admin/config` and writable via `PUT /admin/config`.

### §6.15 Driver KYC & Verification

All three steps below are mandatory before a driver may be assigned to any `DriverTask`. Admin is responsible for reviewing and clearing each driver. (Impl Plan Area 7, PRD §4.3, §6.4.1)

**Step 1 — Aadhaar Verification (via Surepass DigiLocker, same flow as customer)**
- BR-DKYC-001: Driver must complete Aadhaar KYC before completing any other KYC step.
- BR-DKYC-002: Full Aadhaar number NEVER stored, logged, or transmitted (same rule as customer KYC).
- BR-DKYC-003: `DriverKYC.verified_name` and `date_of_birth` stored AES-256 encrypted.
- BR-DKYC-004: One Aadhaar per platform user — a driver cannot reuse an Aadhaar already linked to a customer account (and vice versa). Enforced via `UNIQUE(aadhaar_number_masked, platform_type)` index on a unified KYC ledger or by cross-checking before write.
- BR-DKYC-005: Rate limit on `POST /driver/kyc/aadhaar/initiate`: 3 req / user / hour.

**Step 2 — Driving Licence (DL) Verification**
- BR-DKYC-006: DL number verified via Surepass DL API (or manual upload if Surepass DL API unavailable).
- BR-DKYC-007: DL `valid_until` must not be expired at the time of verification. Returns `422 DL_EXPIRED` if expired.
- BR-DKYC-008: `dl_vehicle_classes` from the DL response stored in `DriverKYC.dl_vehicle_classes` (JSONB). Must include at least one four-wheeler class (e.g. `LMV`) for the driver to be assigned car-related pickups.
- BR-DKYC-009: `DriverKYC.dl_number` stored as plain text (not PII-sensitive).

**Step 3 — Police Verification**
- BR-DKYC-010: Driver uploads a police clearance certificate document (PDF or image, max 5 MB) to S3.
- BR-DKYC-011: `police_verification_status` starts as `submitted` on upload, transitions to `cleared` or `failed` only when an admin explicitly reviews and acts.
- BR-DKYC-012: Admin clears police verification via `PUT /admin/drivers/{id}/kyc/clear`.

**Overall Status Blocking:**
- BR-DKYC-013: `DriverKYC.overall_status` = `cleared` only when all three steps are individually verified / cleared. Values: `pending | aadhaar_verified | dl_verified | submitted | cleared | rejected`.
- BR-DKYC-014: A driver whose `overall_status ≠ cleared` cannot be assigned to any `DriverTask`. The assignment endpoint returns `403 DRIVER_KYC_UNCLEARED`.
- BR-DKYC-015: Admin can reject a driver (any stage) via `PUT /admin/drivers/{id}/kyc/reject` with a mandatory `reason`. This sets `overall_status = rejected` and blocks all driver functionality.

### §6.16 GST & Tax Compliance

Torqe operates under Indian GST regulation. Tax collection and invoicing must comply with applicable GST rules. (PRD §6.5.5, §41)

**Booking Fee GST (Torqe collects)**
- BR-GST-001: Torqe is the GST-registered entity collecting the Booking Fee. The Booking Fee is subject to GST at the rate stored in `PlatformConfig.booking_fee_gst_rate` (default: `18` for 18 %).
- BR-GST-002: Booking Fee shown to customer at checkout: base amount + GST amount = total. Example: ₹50 base + ₹9 GST (18 %) = ₹59 total charged via Razorpay.
- BR-GST-003: `booking_fee_gst_amount` snapshotted on the `Bookings` record at creation from `booking_fee × gst_rate / 100`. Never recomputed post-creation.
- BR-GST-004: Torqe's GST invoice for the Booking Fee is generated as part of the per-booking `Invoice` record. `Invoices.booking_fee_gst_amount` is a non-null field.
- BR-GST-005: `PlatformConfig` keys for tax: `booking_fee_gst_rate` (default `18`), `torqe_gst_number` (Torqe's GST registration number — displayed on all Booking Fee invoices).

**Repair Cost GST (Provider collects)**
- BR-GST-006: Repair cost GST is the provider's own responsibility. Torqe's per-booking `Invoice` shows the total repair amount the customer paid; it does NOT calculate or collect GST on behalf of the provider.
- BR-GST-007: Provider's own GST registration number, if applicable, is stored in `ServiceProviders.gst_number` and displayed on the repair cost section of the invoice for the customer's records.
- BR-GST-008: `ServiceProviders.gst_number` is optional — not all garages will be GST-registered.

**Monthly Platform Fee GST**
- BR-GST-009: The Monthly Platform Fee invoice that Torqe raises against a provider is also subject to GST at `PlatformConfig.booking_fee_gst_rate`.
- BR-GST-010: `MonthlyInvoices.gst_amount` = `invoice_amount × gst_rate / 100`. Snapshotted at generation.
- BR-GST-011: `MonthlyInvoices.total_amount_with_gst` = `invoice_amount + gst_amount`. The amount actually due from the provider.

---

## §7. Data Models

> **Backend:** SQLAlchemy 2.x declarative models in `/app/models/`
> **All PKs:** `SERIAL` (integer) — NOT UUID; simpler for advisory locks and JOINs (Impl Plan Area 14)
> **All timestamps:** `DateTime(timezone=True)` → `TIMESTAMPTZ` stored UTC
> **Money:** `NUMERIC(12,2)` everywhere — NEVER `Float`
> **JSONB for:** `working_hours`, `blocked_dates`, `attachment_urls`, `raw_payload`, `slab_applied`, `dl_vehicle_classes`

### §7.0 AES-256 EncryptedString TypeDecorator

```python
# app/core/security.py
from sqlalchemy import TypeDecorator, LargeBinary
from cryptography.fernet import Fernet

class EncryptedString(TypeDecorator):
    """Transparent AES-256 (Fernet) encryption at the application layer.
    Stored as BYTEA in PostgreSQL. Decrypted automatically on load.
    Usage: column: Mapped[bytes] = mapped_column(EncryptedString)
    """
    impl = LargeBinary
    cache_ok = True

    def __init__(self):
        self._fernet = Fernet(settings.ENCRYPTION_KEY)  # 32-byte URL-safe base64 key
        super().__init__()

    def process_bind_param(self, value: str | None, dialect) -> bytes | None:
        if value is None:
            return None
        return self._fernet.encrypt(value.encode("utf-8"))

    def process_result_value(self, value: bytes | None, dialect) -> str | None:
        if value is None:
            return None
        return self._fernet.decrypt(value).decode("utf-8")
```

Fields using `EncryptedString`: `Users.phone`, `Bookings.pickup_address`, `CustomerKYC.verified_name`, `CustomerKYC.date_of_birth`, `Vehicles.rc_owner_name`, `DriverKYC.verified_name`, `DriverKYC.date_of_birth`.

### §7.1 Full Table Definitions

```sql
-- ─────────────────────────────────────────────────
-- USERS
-- ─────────────────────────────────────────────────
CREATE TABLE users (
  id                SERIAL PRIMARY KEY,
  name              VARCHAR(255)  NOT NULL,
  email             VARCHAR(255)  NOT NULL,
  phone             BYTEA         NOT NULL,          -- EncryptedString (AES-256)
  password_hash     VARCHAR(255)  NOT NULL,          -- bcrypt cost 12 — NEVER in responses
  role              VARCHAR(50)   NOT NULL
                    CHECK (role IN ('customer','provider_owner','provider_pricing_manager',
                                    'provider_operations_manager','driver','admin')),
  provider_id       INT           REFERENCES service_providers(id) ON DELETE RESTRICT,
  kyc_status        VARCHAR(20)   DEFAULT 'pending'
                    CHECK (kyc_status IN ('pending','verified','failed','flagged')),
                    -- NULL for non-customer roles; populated for role='customer' and role='driver'
  is_email_verified BOOLEAN       DEFAULT FALSE,
  status            VARCHAR(20)   DEFAULT 'active'
                    CHECK (status IN ('active','inactive')),
  deleted_at        TIMESTAMPTZ   NULL,              -- soft delete
  created_at        TIMESTAMPTZ   NOT NULL DEFAULT NOW(),
  updated_at        TIMESTAMPTZ
);
CREATE UNIQUE INDEX idx_users_email  ON users(LOWER(email));
CREATE        INDEX idx_users_role   ON users(role);
-- password_hash is excluded from ALL Pydantic response schemas via explicit exclusion


-- ─────────────────────────────────────────────────
-- CUSTOMER KYC
-- ─────────────────────────────────────────────────
CREATE TABLE customer_kyc (
  id                      SERIAL       PRIMARY KEY,
  customer_id             INT          NOT NULL UNIQUE REFERENCES users(id) ON DELETE RESTRICT,
  aadhaar_number_masked   VARCHAR(20)  NOT NULL,       -- "XXXX-XXXX-1234"; full Aadhaar never stored
  verified_name           BYTEA        NOT NULL,       -- EncryptedString (AES-256)
  date_of_birth           BYTEA        NOT NULL,       -- EncryptedString (AES-256)
  gender                  VARCHAR(10),
  verified_at             TIMESTAMPTZ  NOT NULL,
  surepass_request_id     VARCHAR(100),               -- support / audit reference
  created_at              TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX idx_customer_kyc_customer  ON customer_kyc(customer_id);
CREATE        INDEX idx_customer_kyc_masked    ON customer_kyc(aadhaar_number_masked);
-- PRD §25.1: prevent duplicate Aadhaar across accounts
CREATE UNIQUE INDEX idx_customer_kyc_aadhaar   ON customer_kyc(aadhaar_number_masked);


-- ─────────────────────────────────────────────────
-- DRIVER KYC
-- ─────────────────────────────────────────────────
CREATE TABLE driver_kyc (
  id                              SERIAL      PRIMARY KEY,
  driver_id                       INT         NOT NULL UNIQUE REFERENCES users(id) ON DELETE RESTRICT,
  -- Step 1: Aadhaar
  aadhaar_number_masked           VARCHAR(20),          -- "XXXX-XXXX-1234"; never store full number
  verified_name                   BYTEA,                -- EncryptedString (AES-256)
  date_of_birth                   BYTEA,                -- EncryptedString (AES-256)
  gender                          VARCHAR(10),
  aadhaar_verified_at             TIMESTAMPTZ,
  aadhaar_surepass_request_id     VARCHAR(100),
  -- Step 2: Driving Licence
  dl_number                       VARCHAR(50),
  dl_valid_until                  DATE,
  dl_vehicle_classes              JSONB,                -- e.g. ["LMV", "MCWG"]
  dl_verified_at                  TIMESTAMPTZ,
  -- Step 3: Police Verification
  police_verification_status      VARCHAR(20)  DEFAULT 'not_submitted'
                                  CHECK (police_verification_status IN
                                    ('not_submitted','submitted','cleared','failed')),
  police_verification_document_url VARCHAR(500),        -- S3 URL
  police_cleared_at               TIMESTAMPTZ,
  police_cleared_by               INT          REFERENCES users(id),  -- admin who cleared
  -- Overall
  overall_status                  VARCHAR(30)  NOT NULL DEFAULT 'pending'
                                  CHECK (overall_status IN
                                    ('pending','aadhaar_verified','dl_verified',
                                     'submitted','cleared','rejected')),
  rejection_reason                TEXT,
  created_at                      TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
  updated_at                      TIMESTAMPTZ
);
CREATE UNIQUE INDEX idx_driver_kyc_driver   ON driver_kyc(driver_id);
CREATE        INDEX idx_driver_kyc_status   ON driver_kyc(overall_status);


-- ─────────────────────────────────────────────────
-- VEHICLES
-- ─────────────────────────────────────────────────
CREATE TABLE vehicles (
  id                    SERIAL      PRIMARY KEY,
  customer_id           INT         NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
  registration_number   VARCHAR(20) NOT NULL,           -- normalised: uppercase, no spaces/hyphens
  make                  VARCHAR(100) NOT NULL,
  model                 VARCHAR(100) NOT NULL,
  year                  INT         NOT NULL,
  fuel_type             VARCHAR(20) CHECK (fuel_type IN ('petrol','diesel','electric','cng')),
  vehicle_type          VARCHAR(20) CHECK (vehicle_type IN ('car','two_wheeler')),
  rc_owner_name         BYTEA       NOT NULL,           -- EncryptedString (AES-256); never in responses
  verification_source   VARCHAR(20) DEFAULT 'digilocker',
  verification_status   VARCHAR(20) DEFAULT 'verified',
  rc_expiry_date        DATE,
  status                VARCHAR(20) DEFAULT 'active'
                        CHECK (status IN ('active','deleted')),
  created_at            TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX idx_vehicles_reg_number        ON vehicles(registration_number);  -- PRD §25.1
CREATE        INDEX idx_vehicles_customer_status   ON vehicles(customer_id, status);


-- ─────────────────────────────────────────────────
-- SERVICE PROVIDERS
-- ─────────────────────────────────────────────────
CREATE TABLE service_providers (
  id                          SERIAL          PRIMARY KEY,
  user_id                     INT             NOT NULL REFERENCES users(id),  -- Owner
  business_name               VARCHAR(255)    NOT NULL,
  address                     VARCHAR(500)    NOT NULL,
  city                        VARCHAR(100)    NOT NULL,
  lat                         NUMERIC(9,6),
  lng                         NUMERIC(9,6),
  description                 TEXT,
  photos                      JSONB           DEFAULT '[]',    -- up to 10 S3 URLs
  working_hours               JSONB,          -- {mon:{open:"09:00",close:"18:00"}, sun:null, ...}
  blocked_dates               JSONB           DEFAULT '[]',    -- ["2026-12-25", ...]
  contract_document_url       VARCHAR(500),                    -- S3 URL
  gst_number                  VARCHAR(20),                     -- provider's own GST (optional)
  bay_count                   INT             NOT NULL DEFAULT 1,
  pickup_radius_km            INT             DEFAULT 10,      -- max pickup distance in km
  -- Denormalised ranking signals (updated nightly by Celery)
  ranking_score               FLOAT           DEFAULT 0.0,     -- 60% base score only (PRD §21.1)
  rating_score                NUMERIC(3,2)    DEFAULT 0.00,    -- Bayesian avg rating
  review_count                INT             DEFAULT 0,
  acceptance_rate_30d         FLOAT           DEFAULT 1.0,
  cancellation_strikes_30d    INT             DEFAULT 0,
  flagged_for_review          BOOLEAN         DEFAULT FALSE,
  -- Billing
  invoice_status              VARCHAR(20)     DEFAULT 'active'
                              CHECK (invoice_status IN ('active','suspended')),
  status                      VARCHAR(20)     DEFAULT 'active'
                              CHECK (status IN ('active','inactive')),
  created_at                  TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
  updated_at                  TIMESTAMPTZ
);
CREATE INDEX idx_providers_search    ON service_providers(city, status, invoice_status);
CREATE INDEX idx_providers_ranking   ON service_providers(ranking_score DESC)
  WHERE status = 'active' AND invoice_status = 'active';


-- ─────────────────────────────────────────────────
-- PROVIDER SLABS
-- ─────────────────────────────────────────────────
CREATE TABLE provider_slabs (
  id              SERIAL          PRIMARY KEY,
  provider_id     INT             NOT NULL REFERENCES service_providers(id),
  bookings_from   INT             NOT NULL,
  bookings_to     INT,                                         -- NULL = open-ended upper limit
  fee_amount      NUMERIC(12,2)   NOT NULL,
  created_at      TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
  updated_at      TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_provider_slabs_provider ON provider_slabs(provider_id);


-- ─────────────────────────────────────────────────
-- SERVICE CATEGORIES
-- ─────────────────────────────────────────────────
CREATE TABLE service_categories (
  id          SERIAL      PRIMARY KEY,
  name        VARCHAR(100) NOT NULL,
  status      VARCHAR(20) DEFAULT 'active' CHECK (status IN ('active','inactive')),
  created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);


-- ─────────────────────────────────────────────────
-- SERVICES
-- ─────────────────────────────────────────────────
CREATE TABLE services (
  id                      SERIAL          PRIMARY KEY,
  provider_id             INT             NOT NULL REFERENCES service_providers(id),
  category_id             INT             REFERENCES service_categories(id),
  name                    VARCHAR(255)    NOT NULL,
  description             TEXT,
  price                   NUMERIC(12,2)   NOT NULL,            -- INR; NEVER Float
  estimated_duration_mins INT             NOT NULL,
  vehicle_types           VARCHAR(20)     CHECK (vehicle_types IN ('car','two_wheeler','both')),
  status                  VARCHAR(20)     DEFAULT 'active' CHECK (status IN ('active','inactive')),
  created_at              TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_services_provider ON services(provider_id, status);


-- ─────────────────────────────────────────────────
-- BOOKINGS
-- ─────────────────────────────────────────────────
CREATE TABLE bookings (
  id                              SERIAL          PRIMARY KEY,
  customer_id                     INT             NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
  provider_id                     INT             NOT NULL REFERENCES service_providers(id) ON DELETE RESTRICT,
  vehicle_id                      INT             NOT NULL REFERENCES vehicles(id) ON DELETE RESTRICT,
  service_id                      INT             REFERENCES services(id),          -- NULL for custom bookings
  booking_type                    VARCHAR(20)     CHECK (booking_type IN ('standard','custom')),
  -- Status — 7 values only; no "cancellation_requested" (PRD §7.1)
  status                          VARCHAR(30)     NOT NULL
                                  CHECK (status IN ('pending','confirmed','in_progress',
                                                    'awaiting_approval','ready',
                                                    'completed','cancelled')),
  delivery_mode                   VARCHAR(20)     CHECK (delivery_mode IN ('self_dropoff','pickup')),
  pickup_address                  BYTEA,                                             -- EncryptedString; required if pickup
  pickup_time                     TIMESTAMPTZ,
  scheduled_at                    TIMESTAMPTZ     NOT NULL,
  -- Financials — all snapshotted at creation
  booking_fee                     NUMERIC(12,2)   NOT NULL,
  booking_fee_gst_amount          NUMERIC(12,2)   NOT NULL DEFAULT 0,               -- BR-GST-003
  repair_cost                     NUMERIC(12,2)   NOT NULL,
  repair_payment_mode             VARCHAR(20)     CHECK (repair_payment_mode IN ('online','at_garage')),
  repair_payment_status           VARCHAR(20)     DEFAULT 'pending'
                                  CHECK (repair_payment_status IN ('pending','paid')),
  booking_fee_refunded            BOOLEAN         DEFAULT FALSE,
  booking_fee_razorpay_order_id   VARCHAR(100),
  repair_cost_razorpay_order_id   VARCHAR(100),
  -- Concurrency + idempotency
  idempotency_key                 VARCHAR(200)    NOT NULL,                          -- PRD §25.1
  version                         INT             NOT NULL DEFAULT 1,                -- optimistic locking
  cancellation_reason             TEXT,
  cancelled_at                    TIMESTAMPTZ,
  created_at                      TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
  updated_at                      TIMESTAMPTZ
);
CREATE UNIQUE INDEX idx_bookings_idempotency          ON bookings(idempotency_key);
CREATE        INDEX idx_bookings_provider_status      ON bookings(provider_id, status, scheduled_at);
CREATE        INDEX idx_bookings_customer_status      ON bookings(customer_id, status);
CREATE        INDEX idx_bookings_scheduled_status     ON bookings(scheduled_at, status);
CREATE        INDEX idx_bookings_slot_lookup          ON bookings(provider_id, scheduled_at, status)
  WHERE status NOT IN ('cancelled');  -- slot availability query


-- ─────────────────────────────────────────────────
-- BOOKING STATUS HISTORY  (append-only — never UPDATE or DELETE)
-- ─────────────────────────────────────────────────
CREATE TABLE booking_status_history (
  id          SERIAL      PRIMARY KEY,
  booking_id  INT         NOT NULL REFERENCES bookings(id) ON DELETE RESTRICT,
  from_status VARCHAR(30),                -- NULL for the first "pending" entry
  to_status   VARCHAR(30) NOT NULL,
  actor_id    INT         REFERENCES users(id) ON DELETE SET NULL,
  actor_role  VARCHAR(50),
  note        TEXT,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- Source of truth for status timestamps in admin drill-down (PRD §6.5.3) and dispute evidence
CREATE INDEX idx_booking_status_history_booking ON booking_status_history(booking_id, created_at);


-- ─────────────────────────────────────────────────
-- CANCELLATION REQUESTS  (PRD §13 — separate from booking status)
-- ─────────────────────────────────────────────────
CREATE TABLE cancellation_requests (
  id            SERIAL      PRIMARY KEY,
  booking_id    INT         NOT NULL UNIQUE REFERENCES bookings(id) ON DELETE RESTRICT,
  provider_id   INT         NOT NULL REFERENCES service_providers(id),
  reason        TEXT        NOT NULL,
  status        VARCHAR(20) DEFAULT 'pending'
                CHECK (status IN ('pending','approved','rejected')),
  admin_note    TEXT,
  reviewed_by   INT         REFERENCES users(id) ON DELETE SET NULL,
  reviewed_at   TIMESTAMPTZ,
  created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- PRD §25.3
CREATE        INDEX idx_cancellation_requests_booking  ON cancellation_requests(booking_id);
CREATE        INDEX idx_cancellation_requests_provider ON cancellation_requests(provider_id, status);


-- ─────────────────────────────────────────────────
-- PAYMENT EVENTS  (Razorpay webhook idempotency store — PRD §11.2)
-- ─────────────────────────────────────────────────
CREATE TABLE payment_events (
  id                SERIAL          PRIMARY KEY,
  gateway_event_id  VARCHAR(100)    NOT NULL,         -- Razorpay payment_id; globally unique
  event_type        VARCHAR(50)     NOT NULL,         -- "payment.captured" | "payment.failed" | "refund.processed"
  booking_id        INT             REFERENCES bookings(id) ON DELETE SET NULL,
  amount            NUMERIC(12,2)   NOT NULL,
  status            VARCHAR(30)     NOT NULL,
  processed_at      TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
  raw_payload       JSONB           NOT NULL
);
CREATE UNIQUE INDEX idx_payment_events_gateway  ON payment_events(gateway_event_id);  -- PRD §25.1
CREATE        INDEX idx_payment_events_booking  ON payment_events(booking_id);


-- ─────────────────────────────────────────────────
-- RECONCILIATION ALERTS  (PRD §11.5, Impl Plan Area 3)
-- ─────────────────────────────────────────────────
CREATE TABLE reconciliation_alerts (
  id           SERIAL      PRIMARY KEY,
  alert_type   VARCHAR(50) NOT NULL,
  booking_id   INT         REFERENCES bookings(id) ON DELETE SET NULL,
  gateway_ref  VARCHAR(100),
  description  TEXT        NOT NULL,
  status       VARCHAR(20) DEFAULT 'open'
               CHECK (status IN ('open','resolved')),
  resolved_at  TIMESTAMPTZ,
  created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_reconciliation_alerts_status ON reconciliation_alerts(status, created_at);


-- ─────────────────────────────────────────────────
-- UPDATED QUOTES  (mid-repair)
-- ─────────────────────────────────────────────────
CREATE TABLE updated_quotes (
  id                SERIAL          PRIMARY KEY,
  booking_id        INT             NOT NULL REFERENCES bookings(id) ON DELETE RESTRICT,
  provider_id       INT             NOT NULL REFERENCES service_providers(id),
  issue_description TEXT            NOT NULL,
  extra_cost        NUMERIC(12,2)   NOT NULL CHECK (extra_cost > 0),
  status            VARCHAR(20)     DEFAULT 'pending'
                    CHECK (status IN ('pending','approved','rejected','expired')),
  sent_at           TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
  expires_at        TIMESTAMPTZ     NOT NULL,  -- = sent_at + 24h
  responded_at      TIMESTAMPTZ,
  created_at        TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_updated_quotes_booking_status ON updated_quotes(booking_id, status);
CREATE INDEX idx_updated_quotes_expiry         ON updated_quotes(expires_at, status)
  WHERE status = 'pending';  -- expiry job query


-- ─────────────────────────────────────────────────
-- QUOTE REQUESTS  (custom)
-- ─────────────────────────────────────────────────
CREATE TABLE quote_requests (
  id                    SERIAL          PRIMARY KEY,
  customer_id           INT             NOT NULL REFERENCES users(id),
  provider_id           INT             NOT NULL REFERENCES service_providers(id),
  vehicle_id            INT             NOT NULL REFERENCES vehicles(id),
  problem_description   TEXT            NOT NULL CHECK (length(problem_description) <= 1000),
  attachment_urls       JSONB           DEFAULT '[]',  -- up to 5 S3 URLs
  preferred_date        DATE            NOT NULL,
  preferred_time        TIME            NOT NULL,
  delivery_mode         VARCHAR(20)     CHECK (delivery_mode IN ('self_dropoff','pickup')),
  status                VARCHAR(20)     DEFAULT 'pending'
                        CHECK (status IN ('pending','quote_sent','approved','declined','expired')),
  quoted_price          NUMERIC(12,2),
  quoted_duration_mins  INT,
  quote_sent_at         TIMESTAMPTZ,
  expires_at            TIMESTAMPTZ     NOT NULL,  -- = created_at + 48h
  responded_at          TIMESTAMPTZ,
  created_at            TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_quote_requests_vehicle_status ON quote_requests(vehicle_id, status);
CREATE INDEX idx_quote_requests_provider       ON quote_requests(provider_id, status);
CREATE INDEX idx_quote_requests_expiry         ON quote_requests(expires_at, status)
  WHERE status IN ('pending','quote_sent');


-- ─────────────────────────────────────────────────
-- DRIVER TASKS
-- ─────────────────────────────────────────────────
CREATE TABLE driver_tasks (
  id            SERIAL      PRIMARY KEY,
  booking_id    INT         NOT NULL UNIQUE REFERENCES bookings(id) ON DELETE RESTRICT,  -- PRD §25.1
  driver_id     INT         NOT NULL REFERENCES users(id),
  status        VARCHAR(40) NOT NULL DEFAULT 'assigned'
                CHECK (status IN ('assigned','en_route_to_customer','vehicle_picked_up',
                                  'delivered_to_garage','en_route_return','returned_to_customer')),
  assigned_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  completed_at  TIMESTAMPTZ
);
CREATE UNIQUE INDEX idx_driver_tasks_booking        ON driver_tasks(booking_id);
CREATE        INDEX idx_driver_tasks_driver_status  ON driver_tasks(driver_id, status);


-- ─────────────────────────────────────────────────
-- MONTHLY INVOICES  (Torqe → Provider)
-- ─────────────────────────────────────────────────
CREATE TABLE monthly_invoices (
  id                    SERIAL          PRIMARY KEY,
  provider_id           INT             NOT NULL REFERENCES service_providers(id),
  month                 INT             NOT NULL CHECK (month BETWEEN 1 AND 12),
  year                  INT             NOT NULL,
  total_bookings        INT             NOT NULL DEFAULT 0,
  slab_applied          JSONB,                             -- snapshot of slab at generation time
  invoice_amount        NUMERIC(12,2)   NOT NULL DEFAULT 0,
  gst_amount            NUMERIC(12,2)   NOT NULL DEFAULT 0,  -- BR-GST-010
  total_amount_with_gst NUMERIC(12,2)   NOT NULL DEFAULT 0,  -- BR-GST-011
  due_date              DATE            NOT NULL,
  grace_extended_until  DATE,
  status                VARCHAR(20)     DEFAULT 'pending'
                        CHECK (status IN ('pending','settled','overdue','suspended')),
  settled_at            TIMESTAMPTZ,
  created_at            TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
  UNIQUE (provider_id, month, year)  -- Celery job idempotency (PRD §25.1)
);
CREATE INDEX idx_monthly_invoices_status_due ON monthly_invoices(status, due_date);


-- ─────────────────────────────────────────────────
-- INVOICES  (per-booking)
-- ─────────────────────────────────────────────────
CREATE TABLE invoices (
  id                      SERIAL          PRIMARY KEY,
  booking_id              INT             NOT NULL UNIQUE REFERENCES bookings(id) ON DELETE RESTRICT,
  repair_cost             NUMERIC(12,2)   NOT NULL,
  booking_fee             NUMERIC(12,2)   NOT NULL,
  booking_fee_gst_amount  NUMERIC(12,2)   NOT NULL DEFAULT 0,  -- BR-GST-004
  total_amount            NUMERIC(12,2)   NOT NULL,
  additional_issue_note   TEXT,         -- populated when updated quote was rejected or expired
  payment_mode            VARCHAR(20)     CHECK (payment_mode IN ('online','at_garage')),
  issued_at               TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
  paid_at                 TIMESTAMPTZ,
  UNIQUE (booking_id)  -- PRD §25.1
);


-- ─────────────────────────────────────────────────
-- REVIEWS
-- ─────────────────────────────────────────────────
CREATE TABLE reviews (
  id              SERIAL      PRIMARY KEY,
  booking_id      INT         NOT NULL REFERENCES bookings(id),
  customer_id     INT         NOT NULL REFERENCES users(id),
  reviewee_type   VARCHAR(20) CHECK (reviewee_type IN ('provider','driver')),
  reviewee_id     INT         NOT NULL,  -- ServiceProvider.id or driver User.id
  rating          INT         NOT NULL CHECK (rating BETWEEN 1 AND 5),
  comment         TEXT,                 -- max 500 chars; enforced at API level
  status          VARCHAR(20) DEFAULT 'published'
                  CHECK (status IN ('published','flagged','removed')),
  created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  UNIQUE (booking_id, reviewee_type, reviewee_id)  -- PRD §25.1
);
CREATE INDEX idx_reviews_reviewee ON reviews(reviewee_type, reviewee_id, status);


-- ─────────────────────────────────────────────────
-- DISPUTES
-- ─────────────────────────────────────────────────
CREATE TABLE disputes (
  id                  SERIAL      PRIMARY KEY,
  booking_id          INT         NOT NULL REFERENCES bookings(id),
  raised_by_user_id   INT         NOT NULL REFERENCES users(id),
  raised_by_role      VARCHAR(50) NOT NULL,
  description         TEXT        NOT NULL,
  status              VARCHAR(30) DEFAULT 'open'
                      CHECK (status IN ('open','under_review','resolved')),
  resolution          TEXT,
  resolved_by         INT         REFERENCES users(id) ON DELETE SET NULL,
  created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  resolved_at         TIMESTAMPTZ
);
CREATE INDEX idx_disputes_booking ON disputes(booking_id);
CREATE INDEX idx_disputes_status  ON disputes(status, created_at);


-- ─────────────────────────────────────────────────
-- NOTIFICATIONS
-- ─────────────────────────────────────────────────
CREATE TABLE notifications (
  id          SERIAL        PRIMARY KEY,
  user_id     INT           NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  event_type  VARCHAR(100)  NOT NULL,
  title       VARCHAR(255)  NOT NULL,
  body        TEXT          NOT NULL,
  booking_id  INT           REFERENCES bookings(id) ON DELETE SET NULL,
  is_read     BOOLEAN       DEFAULT FALSE,
  read_at     TIMESTAMPTZ,
  created_at  TIMESTAMPTZ   NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_notifications_user_unread  ON notifications(user_id, is_read) WHERE is_read = FALSE;
CREATE INDEX idx_notifications_user_created ON notifications(user_id, created_at DESC);
-- Prevent duplicate notifications on Celery retry
CREATE UNIQUE INDEX idx_notifications_dedup ON notifications(user_id, event_type, booking_id)
  WHERE booking_id IS NOT NULL;


-- ─────────────────────────────────────────────────
-- ADMIN LOGS  (append-only; NO cascades; 2-year retention — PRD §20.3)
-- ─────────────────────────────────────────────────
CREATE TABLE admin_logs (
  id          SERIAL      PRIMARY KEY,
  admin_id    INT         NOT NULL REFERENCES users(id),
  action      VARCHAR(100) NOT NULL,
  entity_type VARCHAR(50)  NOT NULL,
  entity_id   INT         NOT NULL,
  note        TEXT,                    -- mandatory for all override actions
  result      VARCHAR(20) DEFAULT 'success' CHECK (result IN ('success','failed')),
  created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
  -- No FK cascades — audit logs are permanent
);
CREATE INDEX idx_admin_logs_entity  ON admin_logs(entity_type, entity_id);
CREATE INDEX idx_admin_logs_admin   ON admin_logs(admin_id, created_at DESC);
CREATE INDEX idx_admin_logs_created ON admin_logs(created_at DESC);


-- ─────────────────────────────────────────────────
-- PLATFORM CONFIG
-- ─────────────────────────────────────────────────
CREATE TABLE platform_config (
  id          SERIAL        PRIMARY KEY,
  key         VARCHAR(100)  NOT NULL,
  value       TEXT          NOT NULL,  -- stored as string; cast on read
  updated_by  INT           REFERENCES users(id) ON DELETE SET NULL,
  updated_at  TIMESTAMPTZ,
  UNIQUE (key)  -- PRD §25.1
);
/*
Required seed keys:
  booking_fee                   (e.g. "50")        -- base, pre-GST
  booking_fee_gst_rate          (e.g. "18")        -- GST % for Booking Fee
  torqe_gst_number              (e.g. "29AAACT...")
  max_vehicles_per_customer     (e.g. "5")
  kyc_name_match_threshold      (e.g. "90")        -- fuzzy match threshold %
  bayesian_min_reviews          (e.g. "10")
  ff_pickup_enabled             (e.g. "true")
  ff_custom_quotes_enabled      (e.g. "true")
  ff_updated_quotes_enabled     (e.g. "true")
  ff_online_payment_enabled     (e.g. "true")
  ff_kyc_maintenance_mode       (e.g. "false")
*/


-- ─────────────────────────────────────────────────
-- FAILED JOBS  (Celery dead-letter store — Impl Plan Area 12)
-- ─────────────────────────────────────────────────
CREATE TABLE failed_jobs (
  id          SERIAL      PRIMARY KEY,
  job_name    VARCHAR(100) NOT NULL,
  payload     JSONB        NOT NULL,
  error       TEXT         NOT NULL,
  retry_count INT          DEFAULT 0,
  created_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_failed_jobs_created ON failed_jobs(created_at DESC);
```

### §7.2 Critical Data Rules

- RULE-DB-001: NEVER use `Float` for money. Use `NUMERIC(12,2)` in PostgreSQL and `Decimal` in Python.
- RULE-DB-002: All PKs are `SERIAL` (integer) — never UUID. (Impl Plan Area 14)
- RULE-DB-003: Soft delete only — set `status = inactive` or `deleted_at`. Never hard-delete users, bookings, or providers outside the 90-day purge job.
- RULE-DB-004: All timestamps stored UTC; converted to IST for every user-facing display.
- RULE-DB-005: `password_hash` excluded from all Pydantic response models at the schema definition level — never conditionally.
- RULE-DB-006: All AES-256 fields use `EncryptedString` TypeDecorator (see §7.0) — transparent to business logic.
- RULE-DB-007: `booking_status_history` is append-only. No `UPDATE` or `DELETE` on this table, ever.
- RULE-DB-008: `admin_logs` has no FK cascades — audit rows are permanent regardless of entity deletion.

---

## §8. Notifications

### §8.1 Channels

| Channel | Provider | When Used |
|---------|----------|-----------|
| In-app | Internal DB (`notifications` table) | All events |
| Email | SendGrid or Resend | Key lifecycle events (booking confirmed, invoice, updated quote, review prompt) |
| SMS | MSG91 (primary) or Twilio (fallback) | Critical events only — OTPs, payment confirmed, booking confirmed, driver task update |

**SMS is reserved for high-urgency, time-sensitive events only.** Sending all notifications via SMS would violate DND regulations and degrade the user experience. Limit to the events in §8.3.

### §8.2 Dispatch Pattern

```python
# app/services/notification_service.py
async def dispatch(event_type: str, booking_id: int, recipients: list[dict]) -> None:
    """Called after every booking state change. Decoupled via Celery."""
    for recipient in recipients:
        template = NOTIFICATION_TEMPLATES[event_type]
        title    = template["title"].format(**recipient["vars"])
        body     = template["body"].format(**recipient["vars"])

        # 1. In-app: DB write (with dedup check on unique index)
        await notification_repo.create_if_not_exists(
            user_id=recipient["user_id"],
            event_type=event_type,
            title=title, body=body,
            booking_id=booking_id,
        )

        # 2. Email: Celery task if event requires it
        if event_type in EMAIL_EVENTS:
            send_email.delay(to=recipient["email"], subject=title,
                             body=render_template(event_type, recipient["vars"]))

        # 3. SMS: Celery task if event requires it
        if event_type in SMS_EVENTS:
            send_sms.delay(to=recipient["phone_decrypted"], message=render_sms(event_type, recipient["vars"]))
```

> `send_sms` decrypts `Users.phone` via `EncryptedString` at task time. Phone numbers are NEVER stored in plaintext in any queue payload.

### §8.3 Event Matrix

| Event | Customer | Provider | Driver | In-App | Email | SMS |
|-------|----------|----------|--------|--------|-------|-----|
| `booking_created` (payment captured) | ✅ | ✅ | — | ✅ | ✅ | ✅ |
| `booking_accepted` | ✅ | — | — | ✅ | ✅ | ✅ |
| `booking_rejected` | ✅ | — | — | ✅ | ✅ | ✅ |
| `booking_auto_cancelled` (24 h timeout) | ✅ | — | — | ✅ | ✅ | — |
| `booking_in_progress` | ✅ | — | — | ✅ | — | — |
| `updated_quote_sent` | ✅ | — | — | ✅ | ✅ | ✅ |
| `updated_quote_approved` | — | ✅ | — | ✅ | ✅ | — |
| `updated_quote_rejected` | — | ✅ | — | ✅ | ✅ | — |
| `updated_quote_expired` | ✅ | ✅ | — | ✅ | ✅ | — |
| `booking_ready` (vehicle ready) | ✅ | — | — | ✅ | ✅ | ✅ |
| `booking_completed` | ✅ | — | — | ✅ | ✅ | — |
| `driver_assigned` | ✅ | — | ✅ | ✅ | — | ✅ |
| `driver_en_route` | ✅ | — | — | ✅ | — | ✅ |
| `driver_vehicle_picked_up` | ✅ | — | — | ✅ | — | — |
| `driver_delivered_to_garage` | ✅ | — | — | ✅ | — | — |
| `driver_en_route_return` | ✅ | — | — | ✅ | — | ✅ |
| `driver_returned_to_customer` | ✅ | — | — | ✅ | — | ✅ |
| `driver_pickup_reminder` (30 min) | — | — | ✅ | ✅ | — | ✅ |
| `cancellation_request_submitted` | — | — | — | — | — | — | admin only (in-app) |
| `cancellation_request_approved` | ✅ | ✅ | — | ✅ | ✅ | — |
| `monthly_invoice_generated` | — | ✅ | — | ✅ | ✅ | — |
| `invoice_overdue_warning` | — | ✅ | — | ✅ | ✅ | — |
| `quote_request_received` | — | ✅ | — | ✅ | ✅ | — |
| `quote_request_expired` | ✅ | ✅ | — | ✅ | — | — |
| `otp_email_verification` | ✅ | — | — | — | ✅ | ✅ |
| `otp_password_reset` | ✅ | ✅ | ✅ | — | ✅ | ✅ |

**SMS `send_sms` Celery task retries:** 3 × (5 min, 15 min, 60 min). After all retries exhausted → log to `FailedJobs`, in-app notification already delivered.

---

## §9. Background Jobs (Celery Beat)

> All jobs are idempotent. All failures → `FailedJobs` table + admin in-app alert.
> Redis serves as both the Celery broker and the result backend.
> All scheduled times expressed in UTC (IST = UTC + 5:30).

| Job | Schedule (UTC) | IST Equivalent | Description |
|-----|---------------|----------------|-------------|
| `expire_pending_bookings` | every 15 min | every 15 min | Auto-cancel pending bookings > 24 h old; full refund Celery task dispatched; strike NOT logged |
| `expire_quote_requests` | every 30 min | every 30 min | Expire quote_requests where `expires_at < now` and `status IN ('pending','quote_sent')` |
| `expire_updated_quotes` | every 15 min | every 15 min | Auto-reject updated_quotes where `expires_at < now` and `status = 'pending'`; return booking to `in_progress`; write invoice note |
| `generate_monthly_invoices` | cron(18:31, day=1) | 00:01 IST, 1st of month | Generate `MonthlyInvoice` for all active providers for previous month; UNIQUE constraint ensures idempotency |
| `auto_suspend_providers` | cron(02:30 daily) | 08:00 IST | Suspend providers whose invoice `status = 'overdue'` and `due_date < today - 7 days` |
| `reset_cancellation_strikes` | cron(18:31 daily) | 00:01 IST daily | Recalculate `cancellation_strikes_30d` rolling window for all providers |
| `pickup_reminder_driver` | every 5 min | every 5 min | Send in-app + SMS reminder to drivers with tasks in `assigned` status where `pickup_time` is within 30 min |
| `reconciliation_check` | cron(20:30 daily) | 02:00 IST | Compare Razorpay settlement report vs `PaymentEvents`; log mismatches to `ReconciliationAlerts` |
| `recalculate_ranking_scores` | cron(21:30 daily) | 03:00 IST | Recalculate 60 % base `ranking_score`, `rating_score`, `review_count`, `acceptance_rate_30d` for all active providers |
| `index_reviews_for_rag` | cron(20:30 daily) | 02:00 IST | (MOD-022) Embed un-indexed reviews into `rag_chunks` table via OpenAI `text-embedding-3-small`; skipped when `OPENAI_API_KEY` is empty |

**Triggered jobs (event-driven, not scheduled):**
- `refund_booking_fee(booking_id)` — fired on any cancellation that qualifies for a refund; 5 × exponential backoff (30 s → 60 s → 120 s → 240 s → 480 s); dead-letter to `FailedJobs` after all retries
- `send_notification(user_id, event_type, booking_id, vars)` — fired after every state change; decoupled from the main request thread
- `send_email(to, subject, body)` — fired for email-eligible notification events; 3 × retry (5 min, 15 min, 60 min)
- `send_sms(to_encrypted_phone, message)` — fired for SMS-eligible events; 3 × retry (5 min, 15 min, 60 min)
- `reindex_provider_reviews(provider_id)` — (MOD-022) fired after new review submission; re-embeds all reviews for that provider into `rag_chunks`

---

## §10. Acceptance Criteria

### §10.1 Customer KYC
```
AC-KYC-001: GIVEN a customer who has verified their email but not completed Aadhaar KYC
            WHEN they call GET /providers
            THEN response is 403 KYC_REQUIRED

AC-KYC-002: GIVEN a valid Surepass callback with Aadhaar data
            WHEN POST /webhooks/surepass/aadhaar is called
            THEN users.kyc_status = 'verified', a CustomerKYC row is created,
                 and no column in the DB contains the full 12-digit Aadhaar number

AC-KYC-003: GIVEN aadhaar_number_masked already exists in customer_kyc for another account
            WHEN Surepass callback arrives for a second account with the same Aadhaar
            THEN users.kyc_status = 'failed' for the second account,
                 the customer receives an in-app + email notification,
                 and no CustomerKYC row is created for the second account

AC-KYC-004: GIVEN a verified customer who submits registration number "ka01 ab-1234"
            WHEN POST /kyc/vehicle/verify is called
            THEN the registration number is normalised to "KA01AB1234"
                 before the Surepass RC API call and before DB storage

AC-KYC-005: GIVEN an RC where owner name similarity to Aadhaar verified_name = 85 %
            WHEN POST /kyc/vehicle/verify
            THEN 422 RC_NAME_MISMATCH is returned, no Vehicle row is created

AC-KYC-006: GIVEN an RC with rc_expiry_date = 2025-01-01 (past date)
            WHEN POST /kyc/vehicle/verify
            THEN 422 RC_EXPIRED is returned, no Vehicle row is created

AC-KYC-007: GIVEN POST /kyc/aadhaar/initiate is called 3 times within one hour
            WHEN a 4th call is made within the same hour
            THEN 429 RATE_LIMITED is returned

AC-KYC-008: GIVEN the Surepass callback contains duplicate booking data
            WHEN POST /webhooks/surepass/aadhaar fires a second time for the same customer
            THEN 200 is returned, no second CustomerKYC row is created (idempotent)
```

### §10.2 Vehicle Management
```
AC-VEH-001: GIVEN a verified customer who already has 5 vehicles (PlatformConfig max)
            WHEN POST /kyc/vehicle/verify
            THEN 422 UNPROCESSABLE with message about max vehicles limit

AC-VEH-002: GIVEN a vehicle with registration number already on another customer's account
            WHEN POST /kyc/vehicle/verify with that registration number
            THEN 409 CONFLICT VEHICLE_DUPLICATE, no new Vehicle row created

AC-VEH-003: GIVEN a vehicle with an active booking (status = confirmed or in_progress)
            WHEN DELETE /customers/me/vehicles/{id}
            THEN 409 BOOKING_ACTIVE, vehicle not deleted

AC-VEH-004: GIVEN a successfully verified vehicle
            WHEN GET /customers/me/vehicles/{id}
            THEN rc_owner_name is NOT present in the response body
```

### §10.3 Auth
```
AC-AUTH-001: GIVEN valid credentials
             WHEN POST /auth/login
             THEN 200 + access_token (JWT 15-min) + HttpOnly refresh_token cookie (7-day)

AC-AUTH-002: GIVEN wrong password submitted for the 5th consecutive time
             WHEN POST /auth/login
             THEN 423 LOCKED with remaining lockout duration; account locked for exactly 15 minutes

AC-AUTH-003: GIVEN a driver account with auto-generated password on first login
             WHEN any protected endpoint is called
             THEN 403 PASSWORD_CHANGE_REQUIRED before any other action

AC-AUTH-004: GIVEN a valid refresh token
             WHEN POST /auth/refresh
             THEN new access_token is returned AND the old refresh token is invalidated
                  (a second POST /auth/refresh with the old token returns 401)
```

### §10.4 Booking + State Machine
```
AC-BOOK-001: GIVEN Razorpay payment.captured webhook arrives with valid HMAC
             WHEN POST /webhooks/razorpay is called
             THEN booking.status = 'pending', a BookingStatusHistory row is written,
                  the idempotency_key is consumed, and customer + provider are notified

AC-BOOK-002: GIVEN Razorpay payment fails
             WHEN POST /bookings is attempted
             THEN no Booking row is created, no charge is retained, 400 is returned

AC-BOOK-003: GIVEN two customers simultaneously attempt to pay for the same slot
             WHEN both POST /bookings with PG advisory lock contention
             THEN the first succeeds with 201 and the second receives 409 SLOT_CONFLICT

AC-BOOK-004: GIVEN booking.status = awaiting_approval
             WHEN ops_manager calls PUT /bookings/{id}/status
             THEN 409 AWAITING_APPROVAL_LOCK

AC-BOOK-005: GIVEN two ops_managers simultaneously click "Accept" on the same booking
             WHEN both POST /bookings/{id}/accept
             THEN first succeeds; second receives 409 BOOKING_MODIFIED (optimistic lock version mismatch)

AC-BOOK-006: GIVEN a customer cancels a booking 3 hours before scheduled_at
             WHEN POST /bookings/{id}/cancel
             THEN booking.status = 'cancelled', booking_fee_refunded = true,
                  refund Celery task is dispatched, BookingStatusHistory row written

AC-BOOK-007: GIVEN a customer cancels a booking 1 hour before scheduled_at
             WHEN POST /bookings/{id}/cancel
             THEN booking.status = 'cancelled', booking_fee_refunded = false (forfeited),
                  no refund task dispatched, BookingStatusHistory row written

AC-BOOK-008: GIVEN an ops_manager calls POST /bookings/{id}/mark-paid-at-garage
             WHEN booking.delivery_mode = 'at_garage' and status = 'ready'
             THEN repair_payment_status = 'paid', booking.status = 'completed',
                  both changes applied in one atomic transaction, BookingStatusHistory written

AC-BOOK-009: GIVEN a provider submits POST /provider/bookings/{id}/cancellation-request
             WHEN booking.status = 'confirmed'
             THEN a CancellationRequest row is created with status = 'pending',
                  booking.status remains 'confirmed', and admin is notified
```

### §10.5 Updated Quotes
```
AC-UPDQ-001: GIVEN ops_manager sends an updated quote
             WHEN POST /bookings/{id}/updated-quote
             THEN booking.status = 'awaiting_approval',
                  an UpdatedQuote row is created with expires_at = sent_at + 24h,
                  customer receives in-app + email + SMS notification

AC-UPDQ-002: GIVEN an updated quote in status = pending and 24 hours pass
             WHEN expire_updated_quotes Celery job runs
             THEN updated_quote.status = 'expired', booking.status = 'in_progress',
                  Invoices.additional_issue_note is populated,
                  both customer and provider are notified

AC-UPDQ-003: GIVEN customer approves an updated quote
             WHEN POST /bookings/{id}/updated-quote/respond {action: "approve"}
             THEN booking.repair_cost += extra_cost (atomic),
                  booking.status = 'in_progress', booking.version incremented,
                  updated_quote.status = 'approved', BookingStatusHistory written,
                  provider notified

AC-UPDQ-004: GIVEN booking.status = awaiting_approval (first quote pending)
             WHEN ops_manager calls POST /bookings/{id}/updated-quote again
             THEN 409 AWAITING_APPROVAL_LOCK is returned; no second UpdatedQuote created
```

### §10.6 Driver KYC
```
AC-DKYC-001: GIVEN a driver whose overall_status = 'pending' (not yet cleared)
             WHEN ops_manager calls POST /provider/bookings/{id}/assign-driver
             THEN 403 DRIVER_KYC_UNCLEARED, no DriverTask row created

AC-DKYC-002: GIVEN a driver who has completed Aadhaar and DL but has not submitted police verification
             WHEN GET /driver/kyc/status
             THEN overall_status = 'dl_verified', police_verification_status = 'not_submitted'

AC-DKYC-003: GIVEN a driver attempts PUT /driver/tasks/{id}/status (updating task)
             WHEN overall_status ≠ cleared
             THEN 403 DRIVER_KYC_UNCLEARED
```

### §10.7 Performance
```
AC-PERF-001: Page load < 2 s on standard broadband (Largest Contentful Paint) (PRD §8.1)
AC-PERF-002: GET /providers (search) p95 response time < 1.5 s (PRD §8.1)
AC-PERF-003: Booking confirmation < 3 s after Razorpay payment.captured webhook (PRD §8.1)
AC-PERF-004: System handles 1,000 concurrent users without degraded response times (PRD §8.1)
```

### §10.8 Security
```
AC-SEC-001: A request with customer role token → GET /admin/analytics → 403 FORBIDDEN
AC-SEC-002: A request with provider role token → GET /admin/analytics → 403 FORBIDDEN
AC-SEC-003: password_hash field is never present in any API response payload under any role
AC-SEC-004: A SQL injection string in ?city= search param → sanitised, no DB error exposed
AC-SEC-005: Razorpay webhook with an invalid X-Razorpay-Signature → 400, no processing
AC-SEC-006: Surepass webhook with invalid HMAC → 400, kyc_status not updated
AC-SEC-007: Full Aadhaar number not present in any DB column, application log, or API response
AC-SEC-008: rc_owner_name not present in any Vehicle API response body
```

---

## §11. Architecture Rules

> The Architecture Enforcer Agent checks every PR against all rules below.
> Citations reference PRD sections and Impl Plan areas.

- ARCH-001: RBAC via FastAPI `Depends()` on every protected route — never inside business logic or service layer. (PRD §8.2, Impl Plan Area 11)
- ARCH-002: Customer KYC gate via `require_kyc_verified()` dependency injected on all customer routes except `/auth/*` and `/kyc/*`. (PRD §6.2.1a, Impl Plan Area 1)
- ARCH-003: Driver KYC gate via `require_driver_kyc_cleared()` dependency injected on all `/driver/tasks/*` routes and driver assignment endpoints. (§6.15)
- ARCH-004: No DB queries in FastAPI route handlers — all DB access through the service / repository layer. (Impl Plan Area 11)
- ARCH-005: All monetary values `NUMERIC(12,2)` in the DB and `Decimal` in Python — never `float`. (PRD §25, Impl Plan preamble)
- ARCH-006: `password_hash` excluded from all Pydantic response models at schema definition — never conditionally or via `exclude`. (PRD §8.2)
- ARCH-007: All file uploads: MIME type whitelist + max 5 MB per file validated before S3 upload. (PRD §8.2)
- ARCH-008: All admin mutating endpoints: `AdminLog` written BEFORE the action (log-before-act). If the action fails, the log entry stays with `result = 'failed'`. (Impl Plan Area 18)
- ARCH-009: `PlatformConfig` table is the sole source of all admin-configurable values. No hardcoded booking fees, match thresholds, GST rates, or limits. (PRD §6.5.5)
- ARCH-010: Frontend components import from `@/design-system` only. No raw Tailwind hex values or `bg-[#...]` arbitrary classes in feature modules.
- ARCH-011: All API errors use the standard format: `{ "error": { "code": "...", "message": "...", "trace_id": "..." } }`. (PRD §24.1, Impl Plan preamble)
- ARCH-012: Full Aadhaar number MUST NEVER appear in any log line, DB column, Redis key, error message, or API response body. (PRD §20.2)
- ARCH-013: Every booking state transition writes a `BookingStatusHistory` row in the same database transaction as the `UPDATE bookings`. (PRD §27)
- ARCH-014: Optimistic lock check on every `UPDATE bookings`: `WHERE id = ? AND version = ?`. Zero rows updated → `409 BOOKING_MODIFIED`. On success, `version = version + 1`. (PRD §26.2, Impl Plan Area 4)
- ARCH-015: All Celery tasks must be fully idempotent — safe to execute twice with the same arguments. Use DB unique constraints and `PaymentEvents.gateway_event_id` checks to enforce this. (Impl Plan Area 12)
- ARCH-016: Razorpay webhook handler must check `PaymentEvents.gateway_event_id` before any write. Duplicate webhook → `200 OK`, no processing. (PRD §11.2, §11.4)
- ARCH-017: Slot soft-lock is entirely server-side (Redis write inside `POST /bookings` handler). There is NO public `POST /bookings/hold-slot` endpoint. (Impl Plan Area 5)
- ARCH-018: GST amounts for Booking Fee snapshotted onto `Bookings.booking_fee_gst_amount` and `Invoices.booking_fee_gst_amount` at creation. Never recomputed from `PlatformConfig` after that point. (§6.16)
- ARCH-019: Phone numbers decrypted from `EncryptedString` only at the point of SMS dispatch (inside the `send_sms` Celery task). Never stored in plain text in any queue payload or log. (§6.15, §8.2)

### §11.1 v1.2 AI Maintenance Layer Rules

> Added in SPECS v2.2. The Architecture Enforcer Agent checks every v1.2 PR against these.

- ARCH-020: Maintenance recommendations are produced ONLY by the deterministic maintenance rules engine (`app/maintenance/rules_engine.py`). LLMs may render or explain the engine's output — they MUST NEVER compute, infer, or alter a maintenance decision. (PRD §46.2, §19.3)
- ARCH-021: Proactive maintenance insights are precomputed by a scheduled Celery job into `maintenance_insights`. Request handlers read precomputed rows only — they MUST NEVER compute an insight live inside a request. (PRD §46.3, §19.4)
- ARCH-022: The AI orchestrator routes each interaction to exactly ONE specialist agent. An agent MUST NEVER invoke, call, or message another agent. Orchestration is a routing decision, never an agent-to-agent conversation. (PRD §51.1, §19.8)
- ARCH-023: All agents read and write the single `customer_context` store. Context assembly is deterministic code (`app/ai_platform/context_service.py`) — NEVER an LLM call. The LLM summarizer runs only as a scheduled off-request job. (PRD §51.2, §19.8)
- ARCH-024: WhatsApp business-initiated messages sent outside the 24-hour customer window MUST use a pre-approved template. Free-form messages are permitted only inside an open window. `whatsapp_conversations.window_expires_at` is checked before every outbound free-form send. (PRD §49, §19.5)
- ARCH-025: LLM model selection goes through the model-routing config layer (`app/ai_platform/model_router.py`). No hardcoded model identifiers in feature code — the tier→model mapping is config-driven and environment-swappable. (PRD §51.3, §19.8)
- ARCH-026: Every chatbot/maintenance answer MUST cite its sources. Every `knowledge_items` row carries `source_id`, `trust_tier`, and `claim_type`. Content with `claim_type = marketing` MUST be labelled as marketing and never asserted as fact. (PRD §45, §19.3)
- ARCH-027: `maintenance_rules` rows are writable ONLY by the `expert` role. Provider and garage roles MAY submit observations but MUST NOT write maintenance rules. (PRD §50.1, §19.7)
- ARCH-028: Scraped external content MUST pass the ingestion gate (LLM pre-classifier + human approval via the scrape approval queue) before `knowledge_items.ingestion_status` becomes `approved`. Only approved items are query-visible. Torqe's own customer reviews bypass the gate — they are real by construction. (PRD §50.3, §19.7)

---

## §12. Liability & Insurance Policy

> This section captures product decisions that have direct engineering implications.
> Acceptance criteria and DB fields relevant to these policies are noted below.

### §12.1 Pickup / Drop-Off Damage Liability

**Policy (PRD §3.3 extended):**
- Torqe acts as a technology intermediary. It does NOT own or operate vehicles, and does NOT employ drivers directly (drivers are employed or contracted by the Service Provider).
- In the event of damage or loss to a customer vehicle during the pickup / drop-off transport leg:
  - The **Service Provider** bears primary liability for their driver's actions during the pickup/drop-off leg.
  - The customer must raise a Dispute (`POST /disputes`) within 24 hours of `driver_task.status = returned_to_customer`.
  - Torqe provides Admin tooling to manage and resolve the dispute; it does not automatically compensate the customer.

**Engineering implications:**
- `DriverKYC.overall_status` must be `cleared` before any driver can be assigned to a task (enforced by ARCH-003 and BR-DKYC-014).
- Dispute evidence will rely on `BookingStatusHistory` timestamps and driver task status history.
- No automatic liability payment is triggered; all resolution is manual via the Admin portal.

### §12.2 Required Provider Insurance

**Policy:**
- As part of onboarding, every Service Provider must declare that they hold a valid garage / workshop insurance policy covering:
  - Customer vehicles while on their premises.
  - Driver third-party liability for the pickup / drop-off leg (if they offer the pickup option).
- This declaration is captured at provider creation via the Admin portal.

**Engineering implications:**
- `ServiceProviders.insurance_declaration_at` (nullable `TIMESTAMPTZ`) — populated by Admin when provider confirms their insurance during onboarding.
- `ServiceProviders.pickup_enabled` (`BOOLEAN DEFAULT FALSE`) — Admin enables pickup capability only after insurance declaration. Setting this to `true` is required for `ff_pickup_enabled` to have any effect for that provider.
- `ServiceProviders.pickup_radius_km` (`INT DEFAULT 10`) — the maximum pickup distance in km; set by the Provider Owner from their settings.

```sql
-- Additional columns on service_providers:
ALTER TABLE service_providers
  ADD COLUMN IF NOT EXISTS insurance_declaration_at TIMESTAMPTZ,   -- NULL = not yet declared
  ADD COLUMN IF NOT EXISTS pickup_enabled           BOOLEAN DEFAULT FALSE;
  -- pickup_radius_km already included in §7.1
```

### §12.3 Customer Consent at Booking

- When `delivery_mode = pickup`, the checkout screen must display and require explicit customer acceptance of the pickup T&C (including the damage liability clause from §12.1).
- Frontend: A non-dismissible checkbox with label "I understand that [Service Provider name] is responsible for my vehicle during pickup and drop-off" must be checked before the Razorpay order is initiated.
- Backend: `CreateBookingDTO.pickup_tnc_accepted: bool` — validated as `True` at the API level when `delivery_mode = pickup`. `422 VALIDATION_ERROR` if not accepted.

---

## §13. Changelog

**Version 2.2 — 2026-05-17**

| # | Change | Reason |
|---|--------|--------|
| 1 | Added §19 — v1.2 Module Specifications (AI Maintenance Layer): MOD-024 through MOD-030, with data tables, business rules, endpoints, and acceptance criteria | Aligns SPECS with PRD v2.1 §43–§52; the v1.2 AI vision had no binding technical contract |
| 2 | Added MOD-024–MOD-030 rows to §3 Module Registry; added Phase 7 (v1.1, built) and Phase 8 (v1.2) to the build order | Registry and build order did not reflect the AI layer |
| 3 | Added §11.1 with ARCH-020 through ARCH-028 — rules engine authority, precomputed insights, single-specialist routing, deterministic context assembly, WhatsApp 24h window, config-driven model routing, mandatory citation, expert-only rule writes, ingestion gate | New architectural invariants for the AI maintenance layer |
| 4 | Added new data tables (§19.1): `vehicle_usage`, `odometer_readings`, `maintenance_schedules`, `maintenance_rules`, `maintenance_insights`, `knowledge_sources`, `knowledge_items`, `customer_context`, `whatsapp_conversations`, `whatsapp_messages`, `expert_curation_log` | Required by MOD-024–MOD-030 |
| 5 | Amended §2 User Roles — added the `expert` role (independent automotive expert; owns maintenance rules; no servicing income) | Required by MOD-029 and PRD §50 |
| 6 | Recorded the maintenance-decision principle: the rules engine is deterministic and authoritative; LLMs explain but never decide (ARCH-020) | Safety-relevant advice must be defensible and verifiable, not model-generated |

**Version 2.1 — 2026-03-05**

| # | Change | Reason |
|---|--------|--------|
| 1 | Added §6.15 Driver KYC & Verification with `driver_kyc` table, 15 business rules (BR-DKYC-001–015), new API endpoints, and `403 DRIVER_KYC_UNCLEARED` error code | Required gap — drivers were unblocked from task assignment in v2.0 |
| 2 | Added §6.16 GST & Tax Compliance with 11 business rules (BR-GST-001–011); added `booking_fee_gst_amount` to `Bookings` and `Invoices`; added `gst_amount` + `total_amount_with_gst` to `MonthlyInvoices`; added `gst_number` to `ServiceProviders`; added GST-related `PlatformConfig` seed keys | Missing from v2.0; required for Indian regulatory compliance |
| 3 | Removed invented `POST /bookings/hold-slot` public endpoint from §4.8; documented slot soft-lock as a server-side internal mechanism only (ARCH-017 added) | Endpoint was not in PRD or Impl Plan; the Redis soft-lock is always server-side |
| 4 | Fixed `BookingStatus` enum in §4.8 and §5.1: removed `cancellation_requested` — it is NOT a booking status. Booking stays `confirmed`; the `cancellation_requests` table is used instead | Inconsistency with PRD §7.1 and §13; PRD clearly states booking status does not change |
| 5 | Fully aligned §5.1 State Machine table with PRD §7.1; all rows now include exact actor, precondition, and side effects including `at_garage` path to `completed` | State machine in v2.0 had incomplete rows and a non-canonical status value |
| 6 | Clarified `at_garage` repair payment → `completed` path in §4.8 and §5.1 | Impl Plan Gap G-2 resolution; path was ambiguous in v2.0 |
| 7 | Updated §6.13 Rate Limits table to exactly match PRD §20.1 values (no fabricated entries) | v2.0 had rate limits that were not present in PRD §20.1 |
| 8 | Added §8 Notifications with full three-channel matrix (in-app, email, SMS via MSG91/Twilio), event matrix table, and `send_sms` Celery task pattern | SMS channel was missing entirely from v2.0 |
| 9 | Added §12 Liability & Insurance Policy with pickup T&C consent field in `CreateBookingDTO`, `insurance_declaration_at` and `pickup_enabled` columns on `service_providers` | New section; required for pickup/drop-off product decisions |
| 10 | Added missing tables to §7.1: `booking_status_history`, `cancellation_requests`, `failed_jobs`, `reconciliation_alerts`, `driver_kyc` with full SQL DDL | Tables were referenced in business rules but DDL was absent or incomplete |
| 11 | Added missing fields: `ServiceProviders.pickup_radius_km`, `review_count`, `rating_score`, `acceptance_rate_30d` (denormalised); `Bookings.version`; `Bookings.booking_fee_gst_amount`; `driver_kyc` table | Required by Impl Plan Area 14, Area 15, and §6.16 GST |
| 12 | Added §7.0 `EncryptedString` SQLAlchemy TypeDecorator with full implementation pattern | Referenced in business rules and data models but implementation was not defined |
| 13 | Added ARCH-016 through ARCH-019 (Razorpay idempotency, slot soft-lock server-side only, GST snapshotting, SMS phone handling) | Gaps in ARCH rules identified during review |
| 14 | Added PRD section references to all Business Rule entries in §6.1–6.14 | Traceability improvement; makes it easier to verify each rule against source |
| 15 | Expanded Acceptance Criteria from 4 sections to 8 (§10.1–10.8); added 20 new ACs covering KYC, Vehicle, Updated Quote, Driver KYC, and `at_garage` flows | Coverage gaps in v2.0 — critical flows lacked test targets |
| 16 | Added `ServiceProviders.insurance_declaration_at` and `ServiceProviders.pickup_enabled` columns | Required by §12.2 Liability policy |
| 17 | Renamed §9 (Acceptance Criteria) to §10; renamed §8 (Background Jobs) remains §9; inserted new §8 Notifications and §12 Liability | Section numbering reorganised to accommodate new sections without renumbering modules |

---

## §14. Permanent Functional Verification & Stabilization Rule

> **Effective immediately and permanently. Applies to EVERY future code generation, change, fix, or enhancement in this project — no exceptions.**

### §14.1 Post-Change Simulation Requirement

After any code generation, modification, feature addition, bug fix, or refactoring in this project:

1. You **MUST** simulate running the full application locally:
   - Backend: `uvicorn app.main:app --reload`
   - Frontend: `npm run dev` / `vite`
   - Use seed/test credentials from SPECS §10.3

### §14.2 Systematic End-to-End Testing

2. You **MUST** perform systematic end-to-end testing of ALL affected areas + core flows:
   - Every portal (Admin, Provider, Driver, Customer)
   - Every page / module / button / operation / flow that was touched or could be impacted
   - Navigation must never cause logout, 401, 403, blank screen, or stuck state
   - All previously working critical flows must still work (KYC, booking, payment, quotes, driver tasks, cancellation, invoices, etc.)

### §14.3 Zero Tolerance for Broken Functionality

3. Zero tolerance for any discoverable broken functionality:
   - If any page, module, button, operation, or flow does not work as expected (e.g., admin clicking Provider module logs out, booking fails to confirm, status doesn't update, page is blank, error thrown), you **MUST**:
     - Identify root cause
     - Fix the code immediately (backend / frontend / auth / state machine / etc.)
     - Stay 100% within existing SPECS v2.1, PRD v2.0, Impl Plan v1.0, DESIGN\_SYSTEM.md — no new features or rule changes
     - Re-test the fixed area + related flows immediately

### §14.4 Verification Complete Declaration

4. Only when you are confident that NO broken page / module / operation / flow remains (nothing a normal user would notice as broken), output exactly:

```
FULL FUNCTIONAL VERIFICATION COMPLETE FOR THIS CHANGE
All affected and core flows/pages/modules tested and working correctly.
No broken functionality remains.
Ready for next step / human review / deployment.
```

---

## §15 — Permanent UI Responsiveness Rule (Effective Immediately & For All Future Work)

Every UI component, page, layout, form, table, dashboard, and portal in Torqe **MUST** be fully responsive:

### §15.1 Mobile-First Design Principle

- Base styles for mobile (default Tailwind classes)
- Use responsive prefixes: `sm:`, `md:`, `lg:`, `xl:` where needed
- Breakpoints: follow Tailwind defaults (`sm: 640px`, `md: 768px`, `lg: 1024px`, `xl: 1280px`)

### §15.2 Mandatory Responsive Behaviors

- **Layouts** must adapt: stack vertically on mobile, side-by-side on desktop
- **Tables**: `overflow-x-auto` + horizontal scroll on mobile
- **Forms**: full-width inputs/buttons on mobile, grid/columns on larger screens
- **Navigation**: sidebar collapses to bottom nav or hamburger on mobile
- **Cards/lists**: 1 column on mobile, 2–4 on desktop
- **No fixed widths** in pixels (use `%`, `rem`, Tailwind fractions)
- **Touch-friendly**: min tap target 44×44px, proper spacing

### §15.3 Enforcement

- All new or modified UI code **MUST** use responsive Tailwind classes
- Before declaring any UI work complete, verify responsiveness on mobile (375–640px), tablet (768px), desktop (1024px+)
- Any non-responsive layout (horizontal scroll without `overflow-x-auto`, broken stacking, tiny buttons on mobile, etc.) is a **bug** → fix immediately

### §15.4 Completion Declaration Format

After every UI change, append this block:

```
UI RESPONSIVENESS VERIFICATION COMPLETE FOR THIS CHANGE
All affected pages/components tested on mobile/tablet/desktop.
No layout breaks, overflow issues, or usability problems remain.
Ready for next step.
```

**This rule is now permanent. It applies to EVERY UI-related code generation, change, or enhancement in this project — no exceptions.**

---

## §16 — Permanent Clarifications from E2E Gap Resolution

> These clarifications were discovered during full end-to-end testing across all 4 portals and resolve real ambiguities/contradictions in the spec. **Treat as permanent amendments.**

### §16.1 kyc_status Column: No Model Default — Set Explicitly at Registration

**Clarification to §7.1 (`users` table):** Although the DDL shows `kyc_status VARCHAR(20) DEFAULT 'pending'`, the SQLAlchemy model MUST NOT have a Python-level default for this column. The `/auth/register` endpoint sets `kyc_status = 'pending'` explicitly for `customer` and `driver` roles only. Provider owners, pricing managers, operations managers, and admins get `kyc_status = NULL`. This prevents the KYC gate from blocking non-customer roles.

### §16.2 Backend Pagination Response → Frontend Mapping

**Clarification to §4.1 (Success body):** The backend returns `{ "data": [...], "meta": { "page": N, "page_size": N, "total": N, "total_pages": N } }`. Frontend code must transform this to `{ items: [...], total: N, page: N, limit: N, pages: N }` using a `mapPaginated()` utility before consuming in React Query or UI components. The field name mapping is: `data → items`, `meta.page → page`, `meta.page_size → limit`, `meta.total → total`, `meta.total_pages → pages`.

### §16.3 User Field Mapping (`name` → `full_name`)

**Clarification to §4.3 (UserPublic schema):** The backend `UserPublic` returns `name: str`. The frontend `User` type uses `full_name: string`. The auth store must map `name → full_name` at login/register time via `mapBackendUser()`. This mapping is required to prevent UI crashes in avatar, greeting, and profile components.

### §16.4 Provider API Prefix

**Clarification to §3 (Module Registry):** The provider portal backend file is `provider_portal.py`, but the router prefix is `/provider` (not `/provider-portal`). All frontend service calls must use `/provider/...` paths.

### §16.5 Responsive Table Patterns (Addition to §15)

For admin and provider data tables with 5+ columns, apply progressive column hiding to maintain mobile usability:

- **Always visible columns:** ID, Name/Title, Status, Actions
- **Hidden on mobile, visible from sm (640px):** First less-important column → `hidden sm:table-cell`
- **Hidden until md (768px):** Second less-important column → `hidden md:table-cell`
- **Hidden until lg (1024px):** Least-important column → `hidden lg:table-cell`

For filter bars: inputs use `w-full sm:w-auto sm:min-w-[140px]` to stack full-width on mobile, inline on tablet+.

For title bars with action buttons: use `flex flex-col sm:flex-row sm:items-center justify-between gap-3` to stack on mobile, inline on tablet+.

---

## §17 — MOD-022: AI-Powered Search (RAG Pipeline)

### §17.1 Overview

MOD-022 adds natural language AI search to the customer Provider Discovery page. Customers type a symptom or service description (e.g., "my car is making a grinding noise when I brake") and the system:

1. Parses the query into structured intent (symptom, urgency, service category hints)
2. Optionally searches the web for vehicle-specific causes (vague/symptom-based queries)
3. Retrieves semantically relevant reviews from a pgvector-indexed `rag_chunks` table
4. Ranks providers using a weighted scoring model
5. Synthesizes per-provider AI summaries and reasoning via LLM
6. Returns ranked results with optional "Why these results?" accordion

**Endpoint:** `POST /providers/ai-search`
**Auth:** Customer-only (JWT required)
**Rate limit:** 10 req / user / minute

### §17.2 API Contract

```
POST /providers/ai-search
Content-Type: application/json
Authorization: Bearer <token>

Request:
{
  "query": string (2–500 chars, required),
  "vehicle_id": int | null,
  "vehicle_hint": string | null (max 200 chars),
  "city": string (required)
}

Response:
{
  "providers": [
    {
      "id": int,
      "name": string,
      "rating": float,
      "distance_km": float | null,
      "services": string[],
      "ai_summary": string | null,
      "has_ai_summary": boolean
    }
  ],
  "reasoning": string | null,
  "show_reasoning": boolean,
  "fallback_used": boolean,
  "search_session_id": int | null
}
```

### §17.3 Vehicle Disambiguation Flow

| Customer vehicles | Behavior |
|---|---|
| 0 vehicles | Show `VehicleHintInput` — free text "Honda City 2021" or skip |
| 1 vehicle | Auto-select, skip picker |
| 2+ vehicles | Show `VehiclePickerModal` — select which vehicle |

### §17.4 Backend Pipeline (app/rag/)

| Module | File | Responsibility |
|---|---|---|
| Intent Parser | `intent_parser.py` | LLM-based query → `ParsedIntent` (symptom, is_vague, service hints, urgency) |
| Web Searcher | `web_searcher.py` | Serper.dev API for vehicle symptom causes; Redis-cached 24h |
| Review Retriever | `review_retriever.py` | pgvector cosine similarity on `rag_chunks`; OpenAI embeddings |
| Context Builder | `context_builder.py` | Merges intent + web + history + reviews into LLM prompt |
| Provider Ranker | `provider_ranker.py` | Weighted scoring: review_relevance(35%) + bayesian_rating(25%) + service_match(20%) + proximity(15%) + history(5%) |
| Search Service | `search_service.py` | Main orchestrator — runs all steps, calls LLM synthesis, saves session |

### §17.5 Data Tables

**`rag_chunks`** — Stores embedded review text for semantic search:
- `id`, `source_type` ('review'), `source_id` (FK reviews.id), `provider_id` (FK service_providers.id)
- `content` (text), `embedding` (vector(1536) or JSONB fallback), `metadata` (JSONB)
- Indexed: ivfflat cosine similarity, provider_id, source_type+source_id

**`search_sessions`** — Analytics for every AI search:
- `id`, `customer_id`, `raw_query`, `vehicle_id`, `vehicle_hint`
- `inferred_causes`, `inferred_categories`, `provider_ids_returned`, `reasoning_text`
- `created_at`

### §17.6 Dev Mode

All pipeline modules detect dev mode when their respective API keys are empty:
- `ANTHROPIC_API_KEY` empty → `intent_parser` uses keyword matching; `search_service` uses template reasoning
- `OPENAI_API_KEY` empty → `review_retriever` returns keyword-matched mock reviews; `rag_jobs` skips embedding
- `WEB_SEARCH_API_KEY` empty → `web_searcher` returns mock causes based on query keywords

### §17.7 Frontend Components

| Component | File | Purpose |
|---|---|---|
| `AISearchBar` | `discovery/AISearchBar.tsx` | Replaces old search + filter chips; Sparkles icon input |
| `VehiclePickerModal` | `discovery/VehiclePickerModal.tsx` | Modal for multi-vehicle customers |
| `VehicleHintInput` | `discovery/VehicleHintInput.tsx` | Free text vehicle input (no-vehicle customers) |
| `AnalysingLoader` | `discovery/AnalysingLoader.tsx` | 3 skeleton cards + cycling status messages |
| `WhyTheseResults` | `discovery/WhyTheseResults.tsx` | Collapsible reasoning accordion |
| `AIProviderCard` | `discovery/AIProviderCard.tsx` | Provider card with AI summary |
| `AddVehicleNudge` | `discovery/AddVehicleNudge.tsx` | Dismissible banner for no-vehicle customers |

### §17.8 Configuration (env vars)

```
ANTHROPIC_API_KEY=        # Claude LLM for intent parsing + synthesis
OPENAI_API_KEY=           # text-embedding-3-small for review embeddings
WEB_SEARCH_API_KEY=       # Serper.dev for web search
RAG_LLM_MODEL=claude-sonnet-4-20250514
RAG_EMBEDDING_MODEL=text-embedding-3-small
RAG_EMBEDDING_DIMENSIONS=1536
RAG_SIMILARITY_THRESHOLD=0.78
RAG_TOP_K_CHUNKS=10
RAG_SEARCH_CACHE_TTL=86400
```

---

## §18 — v1.1 Module Specifications

### §18.1 MOD-022 — AI Search

**Purpose:** Replaces the existing provider search bar and all filter chips in the
customer portal discovery page with a single AI-powered natural language input.

**Spec document:** torqe-ai-search-spec.md (authoritative — read it fully)

**Key rules:**
- Customer portal only (/customer/*)
- Existing name + city + service type filters removed entirely
- All filtering handled by AI pipeline
- Queries vehicle_documents for context (Type A → Type B hierarchy)
- Uses pgvector (rag_chunks table) for semantic review matching
- Web search used for vague query diagnosis — cached 24h in Redis per (make, model, year, symptom)
- Writes every search to search_sessions for analytics
- 4 customer flows: multi-vehicle, single vehicle, no vehicle, new customer
- Fallback: if zero providers pass filters, return top-rated nearby + fallback_used=true

**New files:**
```
app/rag/intent_parser.py
app/rag/web_searcher.py
app/rag/review_retriever.py
app/rag/context_builder.py
app/rag/provider_ranker.py
app/rag/search_service.py
app/jobs/rag_jobs.py (index_reviews_for_rag)
frontend/src/portals/customer/components/discovery/AISearchBar.tsx
frontend/src/portals/customer/components/discovery/VehiclePickerModal.tsx
frontend/src/portals/customer/components/discovery/VehicleHintInput.tsx
frontend/src/portals/customer/components/discovery/AnalysingLoader.tsx
frontend/src/portals/customer/components/discovery/WhyTheseResults.tsx
frontend/src/portals/customer/components/discovery/AddVehicleNudge.tsx
```

**New endpoint:**
POST /providers/ai-search — customer (kyc_verified), 10/min rate limit

**New DB tables:** rag_chunks, search_sessions (requires pgvector extension)

**Ranking formula (provider_ranker.py):**
- 35% semantic review relevance (pgvector cosine similarity)
- 25% existing Bayesian rating score
- 20% has inferred service category
- 15% proximity
- 5% customer has previously booked this provider

**AC reference:** torqe-ai-search-spec.md §13 (AC-AISEARCH-001 through AC-AISEARCH-015)

---

### §18.2 MOD-023A — Vehicle Document Scraping Pipeline

**Purpose:** Weekly automated scraping of vehicle data from 4 sources with
SHA-256 deduplication, diff-based admin approval queue, and merge into
vehicle_documents table.

**Spec document:** torqe-support-chatbot-spec.md (authoritative — read it fully)

**Key rules:**
- Celery Beat schedule: Monday 12:00 AM IST (Sunday 18:30 UTC)
- No manual trigger endpoint — schedule only
- SHA-256 hash fingerprint per source URL — same hash = skip entirely
- Only the diff is queued for admin review (never the full document)
- Admin reviews grouped by vehicle (make + model + year)
- Admin can edit inline before approving
- Approved data → merged into vehicle_documents atomically
- Rejected data → discarded permanently (fingerprint retained)
- After scrape: in-app notification to all admins if queue has new items
- While pending: chatbot/agent uses last approved vehicle_documents data

**Sources scraped:**
- Manufacturer India websites (Honda, Maruti, Hyundai, etc.)
- Carwale.com
- Zigwheels.com
- Team-BHP wiki

**Document types:**
- Type A: specific (make + model + year) — priority
- Type B: general (make + model, year = NULL) — fallback

**New files:**
```
app/scraping/base_scraper.py
app/scraping/scraper_registry.py
app/scraping/diff_engine.py
app/scraping/approval_queue.py
app/scraping/document_merger.py
app/scraping/scrapers/manufacturer.py
app/scraping/scrapers/carwale.py
app/scraping/scrapers/zigwheels.py
app/scraping/scrapers/teambhp.py
app/repositories/vehicle_doc_repo.py
app/repositories/scrape_repo.py
app/jobs/rag_jobs.py (scrape_vehicle_documents)
frontend/src/portals/admin/pages/ScrapeQueueList.tsx
frontend/src/portals/admin/pages/VehicleReviewPanel.tsx
frontend/src/portals/admin/components/DiffFieldView.tsx
```

**New DB tables:** vehicle_documents, scrape_sources, scrape_fingerprints,
scrape_approval_queue

---

### §18.3 MOD-023B — Vehicle Maintenance Agent

**Purpose:** Conversational AI agent (not a Q&A bot) in the customer portal
that acts as a personal vehicle maintenance expert. Covers 6 topic areas.
Has cross-session memory via summarisation. Supports 5 rich card types.

**Spec document:** torqe-vehicle-maintenance-agent-spec.md (authoritative)

**Key rules:**
- Customer portal only — floating widget on all customer pages
- Vehicle maintenance topics ONLY — all other topics explicitly rejected
- Knowledge source: vehicle_documents ONLY — no web search at query time
- Discusses any vehicle mentioned (verified or unverified)
- Fallback hierarchy: Type A → Type B → graceful message (never silent failure)
- Cross-session memory: all past sessions summarised, never deleted
- Session memory: last 20 messages in active context
- Session expires: 1 hour inactivity
- Rich cards: 5 types with fixed JSON schemas (see Agent spec §5)
- Purely advisory — never initiates actions or bookings

**6 topic areas:**
1. Symptom diagnosis (noise, vibration, warning lights)
2. Service interval reminders
3. Service explanations (what, why, cost, duration)
4. Warning light identification
5. Service history tracking (from Torqe bookings)
6. Next service estimation (history + interval calculation)

**New files:**
```
app/agent/vehicle_doc_resolver.py
app/agent/booking_history_fetcher.py
app/agent/memory_manager.py
app/agent/context_builder.py
app/agent/response_parser.py
app/agent/session_store.py
app/agent/agent_service.py
app/jobs/agent_jobs.py (summarise_session)
app/routers/agent.py
frontend/src/portals/customer/components/agent/AgentWidget.tsx
frontend/src/portals/customer/components/agent/AgentPanel.tsx
frontend/src/portals/customer/components/agent/MessageBubble.tsx
frontend/src/portals/customer/components/agent/QuickReplyBar.tsx
frontend/src/portals/customer/components/agent/VehiclePickerInline.tsx
frontend/src/portals/customer/components/agent/TypingIndicator.tsx
frontend/src/portals/customer/components/agent/cards/SymptomCard.tsx
frontend/src/portals/customer/components/agent/cards/VehicleHealthCard.tsx
frontend/src/portals/customer/components/agent/cards/WarningLightCard.tsx
frontend/src/portals/customer/components/agent/cards/BookingHistoryCard.tsx
frontend/src/portals/customer/components/agent/cards/ServiceSummaryCard.tsx
```

**New DB tables:** chat_sessions, customer_memory

**New endpoints:**
- POST /agent/message (customer kyc_verified, 30/min)
- GET  /agent/session/{id} (customer, own only)
- POST /agent/session/{id}/end (customer, own only)
- GET  /admin/customers/{id}/memory (admin only)

---

## §19 — v1.2 Module Specifications (AI Maintenance Layer)

> Product intent: PRD v2.1 §43–§52. This section is the binding technical contract.
> Core principle: **maintenance decisions are deterministic; LLMs explain, never decide.**
> Where this section conflicts with a v1.1 module doc, this section wins for v1.2 work.

### §19.0 Overview & Build Order

v1.2 adds 7 modules (MOD-024 – MOD-030) building a proactive vehicle-maintenance layer on top of the v1.1 AI features. Build order (Phase 8):

```
MOD-030 (AI Platform Layer)   [foundation — orchestrator, unified context, model routing]
  → MOD-024 (Vehicle Usage Tracking)
  → MOD-029 (Expert Role + Knowledge Curation)
  → MOD-025 (Maintenance Knowledge Base + Rules Engine)
  → MOD-026 (Proactive Maintenance Companion)
  → MOD-027 (WhatsApp Channel Integration)
  → MOD-028 (Conversational Buddy Check-in Agent)
```

**Amends §2 User Roles:** adds the `expert` role — an independent automotive expert who owns the maintenance rules. The `expert` role has NO financial stake in servicing volume and is NOT a provider sub-role. It operates through a dedicated section of the Admin portal (no separate portal).

### §19.1 New Data Tables

Brief definitions (full Alembic DDL written by `agent:db-migration`). All money columns `NUMERIC(12,2)`; all timestamps `TIMESTAMPTZ`; integer PKs.

| Table | Purpose & key columns |
|---|---|
| `vehicle_usage` | One row per vehicle. `vehicle_id` (FK, unique), `terrain_profile` (`city`\|`highway`\|`mixed`\|`rough`), `monthly_km_band` (`lt_500`\|`500_1500`\|`1500_3000`\|`gt_3000`), `trip_pattern` (nullable), `use_type` (nullable), `profile_source` (`registration`\|`buddy_agent`), `profile_updated_at`. |
| `odometer_readings` | Append-only. `vehicle_id` (FK), `reading_km`, `recorded_at`, `source` (`service_visit`\|`self_report`\|`buddy_agent`), `booking_id` (nullable FK). Calibrates self-reported distance. |
| `maintenance_schedules` | Manufacturer baseline. `vehicle_type`, `make`, `model`, `year` (nullable → Type B general), `task_code`, `task_label`, `normal_interval_km`, `normal_interval_months`, `severe_interval_km`, `severe_interval_months`, `typical_cost_min`, `typical_cost_max`, `source_id` (FK `knowledge_sources`). |
| `maintenance_rules` | Expert overrides on top of schedules. `schedule_id` (nullable), vehicle scope, `task_code`, adjusted intervals, `condition` (text — e.g. "unless >X km or rough terrain"), `rationale`, `expert_id` (FK), `status` (`draft`\|`active`\|`retired`), `version`, `created_at`. Append-only history; never hard-deleted. |
| `maintenance_insights` | Precomputed per-vehicle output. `vehicle_id` (FK), `task_code`, `status` (`due`\|`due_soon`\|`not_due`\|`not_needed`), `recommendation_text`, `reason_text`, `estimated_due_km`, `estimated_due_date`, `computed_at`. `not_needed` carries the anti-upsell message. Regenerated by a scheduled job. |
| `knowledge_sources` | Source registry. `name`, `source_type` (`manufacturer`\|`owner_community`\|`torqe_data`\|`editorial`), `trust_tier` (`gold`\|`high`\|`baseline`\|`low`). |
| `knowledge_items` | Trust-tagged chatbot content. `source_id` (FK), `content`, `claim_type` (`spec`\|`reliability`\|`cost`\|`subjective`\|`marketing`), `trust_tier` (denormalised), vehicle scope, `embedding` (vector), `ingestion_status` (`pending`\|`approved`\|`rejected`), `classifier_flags` (JSONB), `approved_by` (expert_id), `approved_at`. |
| `customer_context` | Single unified structured context per customer. `customer_id` (PK/FK), `facts` (JSONB — vehicles summary, usage, preferences, recent-interaction summary, open threads), `updated_at`. Distinct from `customer_memory` (raw session summaries); `customer_context` is the distilled, agent-facing view. |
| `whatsapp_conversations` | `customer_id` (FK), `wa_phone` (`EncryptedString`), `window_expires_at` (24h window), `last_inbound_at`, `state` (`idle`\|`awaiting_reply`\|`in_buddy_flow`), `buddy_checklist` (JSONB — fields still needed). |
| `whatsapp_messages` | Append-only log. `conversation_id` (FK), `direction` (`inbound`\|`outbound`), `wa_message_id`, `message_type` (`template`\|`freeform`), `template_name` (nullable), `body`, `status`, `created_at`. |
| `expert_curation_log` | Audit. `expert_id` (FK), `action` (`rule_create`\|`rule_edit`\|`rule_retire`\|`knowledge_approve`\|`knowledge_reject`), `entity_type`, `entity_id`, `note`, `created_at`. Append-only (RULE-DB-007 style). |

---

### §19.2 MOD-024 — Vehicle Usage Tracking

**Purpose:** Capture how each vehicle is actually used, so maintenance recommendations reflect real usage, not just elapsed time.

**Key rules:**
- A minimal driving profile (terrain + monthly km band) is collected during the `VehicleAdd` flow at vehicle registration.
- An odometer reading is captured at every booking — recorded by the provider when the vehicle arrives. Stored in `odometer_readings` with `source = service_visit`.
- The richer profile (`trip_pattern`, `use_type`) is gathered later by the buddy agent (MOD-028), not at registration.
- Self-reported `monthly_km_band` is calibrated against real odometer deltas: if two `service_visit` readings imply a different rate, the stored estimate is corrected and the change is surfaced gently to the customer.
- `vehicle_usage` is one row per vehicle, upserted; `odometer_readings` is append-only.

**New endpoints:**
- `POST /customers/me/vehicles/{id}/usage` — customer (kyc_verified) — set/update driving profile
- `GET  /customers/me/vehicles/{id}/usage` — customer — read current profile + latest odometer
- `POST /provider/bookings/{id}/odometer` — ops manager / owner — record odometer at intake

**Business Rules:**
- BR-USAGE-001: Driving profile at registration captures `terrain_profile` + `monthly_km_band` only (minimal).
- BR-USAGE-002: Every booking intake records one `odometer_readings` row; the booking cannot move to `in_progress` without it.
- BR-USAGE-003: When ≥2 `service_visit` readings exist, the effective monthly distance is the measured delta, overriding the self-reported band.
- BR-USAGE-004: `terrain_profile ∈ {city, rough}` OR a short-trip pattern classifies the vehicle onto the manufacturer **severe** schedule; otherwise **normal**.

**Acceptance Criteria:**
- AC-USAGE-001: Adding a vehicle without a driving profile is rejected at the API with `422 VALIDATION_ERROR`.
- AC-USAGE-002: Recording an odometer reading lower than the previous reading is rejected with `422 UNPROCESSABLE`.
- AC-USAGE-003: After a second service-visit reading, `GET .../usage` reflects the calibrated monthly distance.

---

### §19.3 MOD-025 — Maintenance Knowledge Base + Rules Engine

**Purpose:** The deterministic core. Decide, per vehicle and task, whether maintenance is `due`, `due_soon`, `not_due`, or `not_needed` — including the anti-upsell "you don't need this" outcome.

**Key rules:**
- The rules engine (`app/maintenance/rules_engine.py`) is **pure deterministic code** — no LLM calls (ARCH-020).
- Decision inputs: `maintenance_schedules` (baseline) + applicable `maintenance_rules` (expert overrides) + `vehicle_usage` + `odometer_readings`.
- Resolution order per task: active `maintenance_rules` for the vehicle scope → `maintenance_schedules` Type A (make+model+year) → Type B (year NULL) → graceful "no data" outcome.
- `not_needed` is produced when the manufacturer interval has elapsed but the expert rule + usage data indicate the task is not yet required (e.g. "oil: 6mo baseline, but `not_needed` until 8mo unless km/terrain threshold crossed"). The `reason_text` states why.
- Torqe's aggregated booking history feeds the cost ranges and informs expert rule-making — it never silently overrides a rule.
- `knowledge_sources` and `knowledge_items` back the chatbot's tiered-trust answers (ARCH-026).

**New endpoints:**
- `GET  /vehicles/{id}/maintenance/schedule` — customer — resolved schedule for their vehicle
- `GET  /expert/maintenance/rules` — expert — list/search rules
- `POST /expert/maintenance/rules` — expert — create a rule (see MOD-029)
- `PATCH /expert/maintenance/rules/{id}` — expert — edit/retire a rule

**Business Rules:**
- BR-MAINT-001: The rules engine MUST NOT call an LLM. Maintenance status is computed deterministically (ARCH-020).
- BR-MAINT-002: Rule resolution follows `maintenance_rules` → schedule Type A → schedule Type B → graceful fallback. Never skip a tier.
- BR-MAINT-003: A `not_needed` result MUST carry a non-empty `reason_text` and the condition under which it would become `due`.
- BR-MAINT-004: `severe` vs `normal` schedule selection is driven by `vehicle_usage` per BR-USAGE-004.
- BR-MAINT-005: All configurable thresholds (km tolerances, due-soon window) live in `PlatformConfig` — never hardcoded (ARCH-009).

**Acceptance Criteria:**
- AC-MAINT-001: A vehicle past the manufacturer interval but inside an expert `not_needed` condition returns `status = not_needed` with a populated reason.
- AC-MAINT-002: Identical inputs always yield an identical decision (determinism).
- AC-MAINT-003: A vehicle with no Type A or Type B schedule returns a graceful "insufficient data" outcome — never an error, never a guess.
- AC-MAINT-004: A `rough`-terrain vehicle is evaluated against the severe schedule.

---

### §19.4 MOD-026 — Proactive Maintenance Companion

**Purpose:** Surface each vehicle's maintenance picture to the customer proactively — the "relationship manager" experience.

**Key rules:**
- Insights are **precomputed** by `app/jobs/maintenance_jobs.py` into `maintenance_insights` on a schedule (default weekly + on each new odometer reading). Request handlers read precomputed rows only (ARCH-021).
- The job calls the MOD-025 rules engine per vehicle/task; an LLM (cheap tier) renders `recommendation_text` and `reason_text` from the engine's structured output — the LLM does not decide.
- The companion presents both "due/upcoming" and "not needed — save your money" items; the anti-upsell items are first-class, not hidden.
- Customer-facing surface: a maintenance panel in the customer portal; key insights also delivered via notification (email; WhatsApp post-MOD-027).

**New endpoints:**
- `GET /customers/me/vehicles/{id}/maintenance/insights` — customer — precomputed insights
- `GET /customers/me/maintenance/summary` — customer — across all owned vehicles

**Business Rules:**
- BR-PROAC-001: Insights are read from `maintenance_insights`; no insight is computed inside a request handler (ARCH-021).
- BR-PROAC-002: The insight-generation job is idempotent — re-running it for a vehicle replaces that vehicle's rows without duplication (ARCH-015).
- BR-PROAC-003: Every `not_needed` insight is shown to the customer with equal prominence to `due` insights.
- BR-PROAC-004: Insight text is generated by the cheap model tier (ARCH-025); the maintenance decision comes only from the rules engine.

**Acceptance Criteria:**
- AC-PROAC-001: `GET .../insights` returns within the §10.7 latency target (served from precomputed rows).
- AC-PROAC-002: Recording a new odometer reading triggers regeneration of that vehicle's insights.
- AC-PROAC-003: A vehicle with a `not_needed` task shows the anti-upsell message in the summary.

---

### §19.5 MOD-027 — WhatsApp Channel Integration

**Purpose:** Add WhatsApp as a customer channel, primarily to host the buddy check-in (MOD-028).

**Key rules:**
- Integration via the **Meta WhatsApp Cloud API directly** (no BSP).
- Inbound messages arrive on `POST /webhooks/whatsapp`; the webhook MUST verify the Meta signature before any processing (mirrors ARCH-016 webhook discipline).
- **24-hour window (ARCH-024):** business-initiated messages outside an open window MUST use a pre-approved template; free-form sends are allowed only when `whatsapp_conversations.window_expires_at` is in the future. Every customer inbound message refreshes the window.
- Opt-in is required before any WhatsApp message is sent; opt-in state stored on the customer profile.
- `wa_phone` stored via `EncryptedString`; decrypted only at send time (consistent with ARCH-019).

**New endpoints:**
- `POST /webhooks/whatsapp` — public, Meta-signature-verified — inbound messages + status callbacks
- `GET  /webhooks/whatsapp` — public — Meta webhook verification handshake
- `POST /customers/me/whatsapp/opt-in` — customer — enable WhatsApp; capture consent

**Business Rules:**
- BR-WA-001: The inbound webhook MUST verify the Meta signature before any DB read/write.
- BR-WA-002: A free-form outbound message is sent only when the 24h window is open; otherwise an approved template is used (ARCH-024).
- BR-WA-003: No WhatsApp message is sent to a customer who has not opted in.
- BR-WA-004: Outbound and inbound messages are logged to `whatsapp_messages`; `wa_message_id` is used for idempotency on status callbacks.

**Acceptance Criteria:**
- AC-WA-001: An inbound webhook with an invalid signature is rejected with `400` and no state change.
- AC-WA-002: A free-form send attempted outside an open window is blocked and falls back to a template.
- AC-WA-003: A duplicate status callback (same `wa_message_id`) is acknowledged with no duplicate processing.

---

### §19.6 MOD-028 — Conversational Buddy Check-in Agent

**Purpose:** A monthly WhatsApp conversation, in a warm "car buddy" persona, that gathers the rich driving profile and surfaces vehicle problems — without feeling like a form.

**Key rules:**
- **Bounded and goal-driven:** the agent has a fixed field checklist (`buddy_checklist`) and a turn budget (default 6). It asks for the next missing field per turn, dressed in persona, and concludes warmly when the checklist is complete or the budget is exhausted.
- Runs on the **cheap model tier** with a cached persona/system prompt (ARCH-025).
- Opener is a pre-approved WhatsApp template; the free-form conversation runs inside the 24h window opened by the customer's reply (ARCH-024).
- On completion, extracted fields are written to `vehicle_usage` (`profile_source = buddy_agent`); any odometer figure mentioned is written to `odometer_readings` (`source = buddy_agent`); any reported problem is written to `customer_context` as an open thread.
- The buddy agent is a routed specialist — it never calls another agent (ARCH-022); it reads/writes `customer_context` via the deterministic context service (ARCH-023).
- Scheduled monthly per opted-in customer by a Celery Beat job.

**New endpoints:** none customer-facing — driven by the WhatsApp webhook (MOD-027) and a Celery Beat schedule.

**Business Rules:**
- BR-BUDDY-001: The conversation MUST terminate at or before the configured turn budget.
- BR-BUDDY-002: The agent runs on the cheap model tier; the persona prompt is cached.
- BR-BUDDY-003: Extracted profile data is written to `vehicle_usage`; the agent never writes maintenance rules or insights.
- BR-BUDDY-004: If the customer does not reply to the template opener, no further free-form message is sent (window never opened).
- BR-BUDDY-005: The monthly schedule is idempotent — one open buddy conversation per customer at a time.

**Acceptance Criteria:**
- AC-BUDDY-001: A completed conversation populates `vehicle_usage` with `profile_source = buddy_agent`.
- AC-BUDDY-002: The conversation never exceeds the turn budget.
- AC-BUDDY-003: A reported problem (e.g. "brakes squeak") is recorded as an open thread in `customer_context`.

---

### §19.7 MOD-029 — Expert Role + Knowledge Curation

**Purpose:** Give independent experts the tools to own the maintenance rules and gate scraped knowledge.

**Key rules:**
- New `expert` role (amends §2). Experts work in a dedicated Admin-portal section; they are not provider sub-roles and have no servicing income.
- `maintenance_rules` are writable ONLY by the `expert` role (ARCH-027). Providers may submit observations (free-text, queued for expert review) but cannot write rules.
- Rule edits are versioned and append-only; every expert action is written to `expert_curation_log` before the action (log-before-act, consistent with ARCH-008).
- **Knowledge ingestion gate (ARCH-028):** scraped content enters `knowledge_items` as `ingestion_status = pending`. An LLM pre-classifier (batched, off the hot path) flags marketing/sponsored copy, classifies `claim_type`, and proposes a `trust_tier`. An expert confirms or corrects via the existing scrape approval queue → `approved` / `rejected`. Only `approved` items are query-visible.
- Torqe's own customer reviews bypass the gate — ingested directly at `trust_tier = gold`.

**New endpoints:**
- `GET  /expert/curation/queue` — expert — pending `knowledge_items` with classifier proposals
- `POST /expert/curation/{id}/approve` — expert — approve/correct trust tier + claim type
- `POST /expert/curation/{id}/reject` — expert — reject an item
- `GET  /expert/observations` — expert — provider-submitted observations
- `POST /provider/maintenance/observations` — ops manager / owner — submit a field observation (queued, non-binding)

**Business Rules:**
- BR-EXP-001: Only the `expert` role may create, edit, or retire `maintenance_rules` (ARCH-027).
- BR-EXP-002: Every expert action writes an `expert_curation_log` row before the action.
- BR-EXP-003: `knowledge_items` are query-visible only when `ingestion_status = approved`.
- BR-EXP-004: Provider observations are advisory input only — they never alter a rule automatically.
- BR-EXP-005: Maintenance rule changes are versioned; prior versions are retained, never overwritten.

**Acceptance Criteria:**
- AC-EXP-001: A non-expert role calling `POST /expert/maintenance/rules` receives `403 FORBIDDEN`.
- AC-EXP-002: A pending `knowledge_item` is never returned by any customer-facing query.
- AC-EXP-003: Approving an item writes `approved_by` + `approved_at` and an `expert_curation_log` row.

---

### §19.8 MOD-030 — AI Platform Layer

**Purpose:** The cross-cutting foundation for all agents — orchestration, unified context, and model routing. Built first in Phase 8.

**Key rules:**
- **Orchestrator** (`app/ai_platform/orchestrator.py`) — classifies each interaction's intent and routes it to exactly ONE specialist (AI Search, maintenance chatbot, buddy). Routing is lightweight (rules + cheap-tier classification). Agents never call agents (ARCH-022).
- **Context service** (`app/ai_platform/context_service.py`) — deterministic assembly of `customer_context`. Each specialist declares the context fields it needs; the service runs DB queries and renders a compact markdown context block. No LLM call (ARCH-023).
- **Summarizer** (`app/jobs/ai_platform_jobs.py`) — a scheduled, off-request LLM job that distils raw conversation transcripts (`customer_memory`) into structured facts in `customer_context`.
- **Model router** (`app/ai_platform/model_router.py`) — config-driven three-tier routing (`cheap` / `mid` / `frontier`). Feature code requests a tier, never a model id (ARCH-025). The tier→model map is environment config; during development all tiers may point at one free model, swapped to paid models before the pilot launch.
- **Cost controls** — prompt caching on system prompts + shared context; semantic caching of common answers; a configurable monthly spend cap with alerting; graceful degradation (cached/cheaper response) on quota exhaustion — AI features must never hard-fail.

**Configuration (env vars):**
```
AI_MODEL_TIER_CHEAP=        # buddy agent, intent routing, data extraction
AI_MODEL_TIER_MID=          # standard chatbot answers
AI_MODEL_TIER_FRONTIER=     # complex maintenance explanation, review synthesis
AI_MONTHLY_SPEND_CAP_USD=   # hard cap; triggers degradation + alert
AI_PROMPT_CACHE_ENABLED=true
AI_SEMANTIC_CACHE_TTL=86400
```

**Business Rules:**
- BR-AIPLAT-001: Every AI interaction is routed by the orchestrator to exactly one specialist (ARCH-022).
- BR-AIPLAT-002: Context assembly is deterministic; the context service makes no LLM call (ARCH-023).
- BR-AIPLAT-003: Feature code selects a model tier, never a model id; the tier map is config-driven (ARCH-025).
- BR-AIPLAT-004: On monthly spend cap breach, AI features degrade gracefully (cached/cheaper response) and never hard-fail; an alert is raised.
- BR-AIPLAT-005: The transcript summarizer runs only as a scheduled job — never on the request path.

**Acceptance Criteria:**
- AC-AIPLAT-001: An interaction is dispatched to exactly one specialist; no agent-to-agent call occurs.
- AC-AIPLAT-002: The context service returns assembled context with zero LLM calls.
- AC-AIPLAT-003: With the spend cap set to 0, AI endpoints return a graceful degraded response, not a 5xx error.
- AC-AIPLAT-004: Swapping the tier→model config requires no change to feature code.

---

*SPECS v2.2 — §19 added for the v1.2 AI Maintenance Layer. All v1.0/v1.1 contracts (§1–§18) preserved unchanged. Binding for MOD-024–MOD-030.*
