# Torqe – Product Requirements Document (PRD)

> **Version:** 2.1 (Implementation-Ready)
> **Platform:** Web App
> **Status:** Engineering Ready
> **Last Updated:** 2026-05-17
> **Changelog:**
> - v1.0 → v2.0 — Added 30 implementation sections: state machine, payment ledger, slot logic, RBAC matrix, API contracts, DB constraints, concurrency handling, background jobs, testing strategy, observability, security, and more. All existing product decisions preserved.
> - v2.0 → v2.1 — Added Sections 43–52 covering the AI layer: backfilled the already-built v1.1 AI features (AI Search, vehicle chatbot, scraping pipeline) and added the planned v1.2 AI vision (Proactive Maintenance Companion, vehicle usage tracking, conversational WhatsApp buddy agent, tiered-trust knowledge sourcing, independent expert curation). All v1.0/v2.0 product decisions preserved unchanged.

---

## OPEN DECISIONS (BLOCKERS)

The following must be resolved before development begins on affected modules:

| # | Decision | Affected Module | Recommended Default |
|---|---|---|---|
| OD-1 ✅ | Slot duration unit — fixed 30-min slots or variable per service estimated_duration? | Slot/Capacity | **Resolved:** Fixed 1-hour slots. Minimum 2-hour advance booking — earliest available slot is always current time + 2 hours, rounded up to next hour. |
| OD-2 ✅ | Payment gateway — Razorpay or Stripe? | Payments | **Resolved:** Razorpay |
| OD-3 ✅ | Cancellation fee amount (within 2-hr window) | Cancellation | **Resolved:** 100% of Booking Fee forfeited |
| OD-4 ✅ | KYC documents required for onboarding | Provider / Customer / Vehicle KYC | **Resolved:** Provider: GST cert + address proof + owner Aadhaar. Customer: Aadhaar via DigiLocker (Surepass). Vehicle: RC fetched from DigiLocker via registration number (Surepass). |
| OD-5 ✅ | Multi-timezone support needed at launch? | Slot logic | **Resolved:** No — IST only for v1.0 |
| OD-6 ✅ | Maximum updated quotes allowed per booking after reject/expire | Mid-repair quotes | **Resolved:** No limit — provider can send as many updated quotes as needed per booking |
| OD-7 ✅ | Customer KYC — when is Aadhaar mandatory? | Customer KYC | **Resolved:** Mandatory immediately after first login, before any action |
| OD-8 ✅ | Customer KYC — RC not linked to Aadhaar in DigiLocker? | Vehicle KYC | **Resolved:** Hard block — vehicle cannot be added at all |
| OD-9 ✅ | Customer KYC — one Aadhaar per account? | Customer KYC | **Resolved:** Yes, unique constraint — one Aadhaar per customer account |
| OD-10 ✅ | Customer KYC API provider | Customer KYC | **Resolved:** Surepass (DigiLocker Aadhaar + RC fetch APIs) |

---

## 1. Overview & Goals

### 1.1 Product Summary

Torqe is a web-based vehicle service booking platform that connects vehicle owners with verified service providers (garages, mechanics, and repair shops). Customers can browse, book, and track vehicle repair and maintenance services online. Torqe also supports a vehicle pickup/drop-off model where drivers collect the vehicle from the customer's location and return it after the service is completed.

### 1.2 Problem Statement

Vehicle owners face several pain points when dealing with repairs and maintenance:
- Difficulty finding trustworthy and nearby service providers
- No transparent pricing before booking
- No real-time booking or status tracking
- Logistical challenges of dropping off and picking up vehicles

### 1.3 Goals

- Build a seamless booking experience for vehicle owners
- Provide service providers with a dashboard to manage bookings and availability
- Enable a pickup/drop-off model with dedicated driver workflows
- Give admins full control over onboarding and managing service providers
- Lay the foundation for a scalable multi-service platform

### 1.4 Success Metrics

| Metric | Target (3 months post-launch) |
|--------|-------------------------------|
| Registered customers | 500+ |
| Onboarded service providers | 50+ |
| Bookings completed | 300+ |
| Average booking rating | >= 4.2 / 5 |
| Pickup/drop-off utilization | >= 30% of bookings |

---

## 2. Target Audience

### 2.1 Primary Customer Segments

| Segment | Description |
|---------|-------------|
| **Car Owners** | Individual car owners aged 22-50 in Tier 1 cities who want a reliable, hassle-free way to book vehicle repairs and maintenance. |
| **Bike / Two-Wheeler Owners** | Two-wheeler owners who need quick, affordable servicing and repairs but lack easy access to trustworthy mechanics. |

### 2.2 Primary Service Provider Segments

| Segment | Description |
|---------|-------------|
| **Independent Garages** | Small to mid-sized garages looking to grow digitally. |
| **Multi-bay Repair Shops** | Larger workshops needing structured booking and job management. |
| **Specialized Repair Shops** | Niche shops (denting & painting, AC repair, electrical). |

### 2.3 Geographic Rollout

| Phase | Coverage |
|-------|----------|
| **Phase 1 — Launch (v1.0)** | 1-2 Tier 1 cities (e.g. Bengaluru, Mumbai) |
| **Phase 2** | Remaining Tier 1 + select Tier 2 cities |
| **Phase 3** | Pan-India rollout |

> City stored against every provider. All times in IST (UTC+5:30) for v1.0.

### 2.4 Who Torqe Is NOT For (v1.0)

- Fleet managers or commercial vehicle operators (post-launch)
- OEM dealerships with their own proprietary booking systems

### 2.5 Customer Pain Points Being Solved

| Pain Point | How Torqe Solves It |
|---|---|
| Hard to find trustworthy nearby mechanics | Verified, rated providers with full profiles and reviews |
| No upfront pricing transparency | Fixed prices, full breakdown shown before booking |
| Inconvenience of dropping off vehicle | Optional pickup and drop-off by assigned driver |
| No visibility into repair progress | Real-time booking status tracking |
| Managing multiple vehicles is scattered | Single app managing all vehicles and service history |

---

## 3. Key Features

### 3.1 Instant Booking
Customers browse verified providers, view fixed-price service menus, and confirm a booking in under 3 minutes by paying the Booking Fee online.

### 3.2 Real-Time Status Tracking
Every booking has a live status tracker.

- Standard: `pending > confirmed > in_progress > [awaiting_approval >] in_progress > ready > completed`
- Pickup: adds driver task states alongside booking states

Customers receive in-app notifications at every stage transition.

### 3.3 Pickup and Drop-Off
Operations Manager assigns a driver, who updates task status at each step through a dedicated portal.

### 3.4 Multi-Vehicle Management
Customers manage multiple vehicles (cars and two-wheelers) under one account. Each booking is linked to a specific vehicle with full service history.

### 3.5 Provider and Driver Ratings and Reviews
After every completed booking, customers rate both the provider and the assigned driver (1-5 stars). Both are publicly visible and factor into search ranking and internal performance scoring.

### 3.6 Transparent Pricing and Booking Fee Model
Service Cost + Booking Fee = Total shown at checkout. Booking Fee is paid upfront; repair cost settled post-repair.

### 3.7 Custom Quote Requests
Customers describe a problem in free text with optional photos. Provider responds with a price and duration; customer approves before booking is created.

### 3.8 Mid-Repair Quote Updates
Provider can send one updated quote while booking is `in_progress` if new issues are found. Customer has 24 hours to respond. On reject or expiry, original scope is completed and new issue is documented on invoice.

### 3.9 Customer KYC via Aadhaar and DigiLocker
Before a customer can use the platform, they must complete a one-time identity verification using their Aadhaar number via DigiLocker (powered by Surepass). When adding a vehicle, the RC must be fetched from DigiLocker and the registered owner name on the RC must match the Aadhaar-verified name. This ensures every vehicle on the platform is owned by and linked to a verified identity.

---

### 4.1 Customer (Vehicle Owner)
Self-registered. Books services, tracks status, pays, reviews.

### 4.2 Service Provider (Garage / Mechanic)

| Sub-role | Responsibilities |
|----------|--------------------|
| **Owner** | Full access: profile, earnings, staff management |
| **Pricing Manager** | Service menu and pricing only |
| **Operations Manager** | Drivers, bookings, status updates only |

### 4.3 Driver
Assigned to pickup/drop-off tasks. Credentials issued by Operations Manager or Owner.

### 4.4 Admin
Platform superuser. Onboards providers, manages disputes, configures platform, views analytics.

### 4.5 Future Roles (Post-launch)
- Sub-Admin — Regional scoped admin
- Support Agent — Ticket management

---

## 5. User Stories and Use Cases

### 5.1 Customer
- Register, verify email, manage profile and vehicles
- Search, filter, view provider profiles
- Book standard service or submit custom quote request
- Pay Booking Fee online, track status, pay repair cost
- Cancel booking, rate provider and driver, download invoice

### 5.2 Service Provider — Owner
- Receive credentials, set up profile and working hours
- Manage staff accounts, view earnings and Torqe monthly invoice

### 5.3 Service Provider — Pricing Manager
- Add/edit/remove services with fixed prices and categories

### 5.4 Service Provider — Operations Manager
- Accept/reject bookings, respond to custom quotes
- Update booking status, send mid-repair updated quotes
- Create and manage driver accounts, assign drivers to pickups

### 5.5 Driver
- View assigned tasks, update task status at each step, view task history

### 5.6 Admin
- Create provider accounts, upload contracts, configure slabs
- View and override any booking, manage disputes
- Generate monthly invoices, view platform analytics

---

## 6. Features and Functional Requirements

### 6.1 Authentication and Authorization

**Login and Access**
- Single login page with role-based redirect on authentication
- RBAC enforced server-side on every API endpoint and UI route
- JWT access token: 15-minute expiry. Refresh token: 7-day expiry, rotated on use, invalidated on logout
- Simultaneous sessions allowed per role (no device limit in v1.0)

**Account Creation**
- Customers: self-register with email verification via OTP
- Provider Owner: created by admin
- Pricing Manager, Operations Manager: created by Provider Owner
- Drivers: created by Operations Manager or Owner
- Auto-generated temporary passwords emailed on account creation
- Mandatory password change on first login for auto-generated accounts

**Password Management**
- Reset via OTP to registered email (OTP valid 10 minutes, single use)
- Minimum 8 characters, 1 number, 1 special character
- 5 failed login attempts locks account for 15 minutes (see Section 20)

---

### 6.2 Customer Portal

#### 6.2.1 Registration and Profile
- Fields: name, email, phone, password
- Email OTP verification before first access
- **On first login: customer is immediately redirected to Aadhaar KYC screen before accessing any feature**
- Edit: name, phone, profile photo (only after KYC is complete)
- Saved addresses: label (Home/Work/Other), edit, delete
- Notification preferences: in-app and email independently
- Account deletion: soft delete, data retained 90 days then hard deleted

#### 6.2.1a Aadhaar KYC Flow (Mandatory, First Login)

Customer cannot access any feature — including browsing providers — until this is complete.

**Step-by-step:**
1. Customer lands on KYC screen immediately after first login
2. Customer enters their 12-digit Aadhaar number
3. Torqe calls Surepass DigiLocker Aadhaar API — a unique DigiLocker consent URL is generated and sent to customer
4. Customer opens the DigiLocker consent link, logs into DigiLocker with their mobile OTP, and grants Torqe permission to access their Aadhaar document
5. On consent granted: Surepass returns verified Aadhaar details — full name, date of birth, gender, masked Aadhaar number, address
6. Torqe stores verified name and masked Aadhaar number in `CustomerKYC` table; full Aadhaar number is never stored
7. KYC status set to `verified` — customer redirected to main dashboard
8. Verified name is locked and cannot be edited by customer post-verification

**Failure and Edge Cases:**

| Scenario | System Behavior |
|---|---|
| Customer closes DigiLocker consent screen without completing | KYC remains `pending`, customer shown retry prompt on next login |
| DigiLocker OTP times out | Customer shown error: "DigiLocker session expired. Please try again." Retry allowed |
| Surepass API returns error | Shown: "Verification service unavailable. Please try again in a few minutes." Retry allowed |
| Aadhaar already linked to another account | Hard block: "This Aadhaar is already associated with another account. Contact support." |
| Customer tries to skip KYC screen | All navigation and API calls (except auth endpoints) blocked server-side until `kyc_status = verified` |

#### 6.2.2 Vehicle Management
- **Customer must be Aadhaar KYC verified before adding any vehicle**
- Vehicles are added via registration number only — all other details fetched automatically from DigiLocker
- Cannot delete vehicle with active bookings
- View service history per vehicle
- Max vehicles per account: configurable via PlatformConfig (default: 5)

**Vehicle Add Flow (DigiLocker RC Verification):**
1. Customer enters vehicle registration number (e.g. KA01AB1234)
2. Torqe calls Surepass DigiLocker RC fetch API with the registration number
3. DigiLocker returns RC details: make, model, year, fuel type, vehicle class, registered owner name
4. System compares **registered owner name on RC** with **Aadhaar-verified name** stored in `CustomerKYC`:
   - Names match (exact or fuzzy match ≥ 90% similarity): vehicle added automatically with status `verified`
   - Names do not match or RC not found in DigiLocker: **hard block** — vehicle cannot be added, customer shown error
5. On success: vehicle record created with all details pre-populated from RC data, `verification_source = digilocker`
6. Customer sees a confirmation screen showing fetched vehicle details (make, model, year, fuel type)

**Failure and Edge Cases:**

| Scenario | System Behavior |
|---|---|
| RC not found in DigiLocker (vehicle not registered digitally) | Hard block: "This vehicle's RC could not be found in DigiLocker. Only vehicles with digital RC are supported." |
| Owner name on RC does not match Aadhaar name | Hard block: "The registered owner of this vehicle does not match your verified identity. Only your own vehicles can be added." |
| Surepass RC API unavailable | Shown: "Vehicle verification service unavailable. Please try again." No vehicle created. |
| Customer tries to add same registration number twice | Error: "This vehicle is already added to your account." |
| Same registration number exists on another customer's account | Hard block: "This vehicle is already registered on another account. Contact support if this is incorrect." |
| RC is expired or suspended (returned in RC data) | Hard block: "This vehicle's RC is expired or suspended and cannot be added." |

#### 6.2.3 Service Provider Discovery
- Search: provider name, service type, city
- Location sort: proximity to entered or saved address
- Filters: min rating, price range, availability, service category
- Provider profile: name, address, photos, description, services with prices/durations, working hours, rating, review count, accepted vehicle types, verification badge

#### 6.2.4 Standard Booking Flow
1. Select provider and service
2. Select date (working days only, blocked dates excluded)
3. Select available time slot (booked/blocked slots greyed out)
4. Choose delivery mode: Self Drop-off or Pickup
5. If Pickup: select saved or enter new address, select pickup time
6. Review: service cost, Booking Fee, total
7. Pay Booking Fee via payment gateway (idempotency key required)
8. On payment success: booking created with status `pending`, confirmation sent
9. On payment failure: no booking created, error shown, retry allowed

#### 6.2.5 Custom Quote Request Flow
1. Select provider, choose "Describe My Problem"
2. Select vehicle, enter description (max 1000 chars), attach up to 5 photos
3. Select preferred date/time and delivery mode
4. Submit (status: `pending`) — locks vehicle from new quote requests
5. Provider responds with price and duration (status: `quote_sent`) — customer notified
6. Customer approves: pays Booking Fee, booking created with status `pending`
7. Customer declines: request archived, vehicle unlocked
8. No provider response in 48 hours: request auto-expires, vehicle unlocked, customer notified
9. Provider gets 24-hour reminder if no response

**Rules:**
- One active quote request per vehicle at a time
- Max 1 pending quote per provider-customer-vehicle combination
- Quote price locked on approval — cannot be revised
- After expiry/decline: customer can send to another provider

#### 6.2.6 Booking Management
- Active and Past tabs
- Active booking shows: status stepper, booking ID, provider, vehicle, service, date/time, delivery mode, driver details (if pickup), payment summary
- Cancellation rules: see Section 14 (Cancellation Policy Matrix)
- Mid-repair updated quote handling: see Section 10 (Quote Edge Cases)
- After completion: Pay Repair Cost button (online), Download Invoice, Leave a Review

#### 6.2.7 Ratings and Reviews — Service Provider
- Triggered post-completion (one per booking, cannot edit)
- 1-5 stars required, comment optional (max 500 chars)
- Publicly visible on provider profile
- Factors into search ranking score

#### 6.2.8 Ratings and Reviews — Driver
- Triggered post-completion on any booking with assigned driver (one per booking)
- 1-5 stars required, comment optional (max 500 chars)
- Publicly visible on driver profile
- Low-rating alerts sent to provider and admin (see Section 22)

#### 6.2.9 Notifications (Customer)

| Event | In-App | Email |
|-------|--------|-------|
| KYC verified successfully | Yes | Yes |
| KYC verification failed | Yes | Yes |
| Vehicle added successfully | Yes | No |
| Vehicle RC mismatch / hard block | Yes | No |
| Booking confirmed | Yes | Yes |
| Booking accepted by provider | Yes | Yes |
| Booking rejected by provider | Yes | Yes |
| Driver assigned (pickup) | Yes | No |
| Driver en route | Yes | No |
| Vehicle picked up | Yes | No |
| Repair in progress | Yes | No |
| Updated quote received (mid-repair) | Yes | Yes |
| Updated quote auto-expired | Yes | Yes |
| Vehicle ready | Yes | Yes |
| Vehicle returned (pickup) | Yes | No |
| Booking completed | Yes | Yes |
| Booking cancelled | Yes | Yes |
| Quote received (custom request) | Yes | Yes |
| Quote expired (custom request) | Yes | Yes |
| Invoice available | Yes | Yes |

---

### 6.3 Service Provider Portal

#### 6.3.1 Profile and Setup (Owner only)
- Edit: name, description, address, phone, photos (max 10, max 5MB each)
- Working hours: per day, open/close time or mark closed
- Block specific dates — hidden from customer booking calendar
- View account status, verification status, suspension reason (if any)

#### 6.3.2 Staff Account Management (Owner only)
- Create Pricing Manager and Operations Manager (credentials auto-emailed)
- View, edit, reset password, deactivate staff

#### 6.3.3 Service Menu Management (Pricing Manager and Owner)
- Add service: name, category, description, fixed price (Rs), estimated duration, vehicle types
- Edit and deactivate services (deactivated = hidden from customers)
- Services grouped by category on customer-facing profile

#### 6.3.4 Booking and Quote Management (All sub-roles)

**Dashboard:** List with filters (status, date, delivery mode, vehicle type), badge for unactioned items.

**Standard Booking Actions:**
- View full detail, Accept (status → `confirmed`) or Reject with reason (only while `pending`, Booking Fee refunded)
- Provider response timeout: if no action within 24 hours of booking creation, booking auto-cancelled and Booking Fee refunded (see Section 17 — Background Jobs)

**Post-Confirmation Status Updates:**
- `in_progress`: when repair begins
- `ready`: when repair complete (triggers customer payment notification)
- `completed`: after repair payment confirmed
- Cannot move status while booking is `awaiting_approval`

**Mid-Repair Updated Quote (only while `in_progress`):**
- Enter: additional issue description + extra cost
- Status → `awaiting_approval`, provider blocked from status update
- 24-hour customer response window
- Approve: repair cost updated, status → `in_progress`
- Reject or expire: original scope only, status → `in_progress`, issue documented on invoice
- Only one active updated quote per booking at a time

**Post-Confirmation Cancellation:**
- Submit request with mandatory reason → admin review
- If approved: cancelled, Booking Fee refunded, strike logged
- 3 strikes in 30 days → account auto-flagged (see Section 14)

**Custom Quote Requests:**
- Separate tab, respond with price and duration (cannot revise once sent)
- Declined or expired requests archived

#### 6.3.5 Driver Management (Operations Manager and Owner)
- Create driver: name, phone, email, credentials auto-emailed
- View, edit, reset password, deactivate
- Assign driver to pickup booking (driver notified immediately)
- Unassign/reassign if task not yet started
- View driver task history and rating

#### 6.3.6 Invoicing and Earnings (Owner only)
- Generate invoice after status = `ready`
- Invoice auto-populates: service name, repair cost, Booking Fee (noted as collected by Torqe), additional issue line (if updated quote approved), total due
- If updated quote rejected/expired: original repair cost + note on undone issue
- Mark repair cost as "Paid at Garage" manually
- Earnings summary: completed bookings, repair revenue, weekly/monthly
- View current month booking count vs slab threshold
- View monthly Torqe platform invoice: bookings, slab, fee, due date, payment status

---

### 6.4 Driver Portal

#### 6.4.1 Task Dashboard
- Today's tasks sorted by pickup time
- Each task: customer name/contact, vehicle details, pickup address, garage address (both with map links), scheduled pickup time, status

#### 6.4.2 Task Status Updates

| Status | Trigger |
|--------|---------|
| `en_route_to_customer` | Driver starts heading to pickup |
| `vehicle_picked_up` | Vehicle collected |
| `delivered_to_garage` | Vehicle at garage |
| `en_route_return` | Heading back to customer |
| `returned_to_customer` | Vehicle handed back — task complete |

Each update triggers customer in-app notification.

#### 6.4.3 Driver Ratings View
- View own average rating, review count, individual reviews (date, stars, comment)

#### 6.4.4 Notifications (Driver)
- New task assigned: real-time in-app alert
- Reminder 30 minutes before pickup

---

### 6.5 Admin Portal

#### 6.5.1 Service Provider Management
- Create provider: business name, owner name, email, phone, city → credentials emailed
- Upload signed contract PDF
- Configure custom monthly slab (multiple rows per provider)
- View/edit all providers, filter by city/status/invoice status
- Deactivate/reactivate, view booking and invoice history, cancellation strike count

#### 6.5.2 Monthly Invoice Management
- Auto-generated 1st of each month
- Count = completed bookings in billing month (status = `completed`)
- Slab applied = matching slab row for that count
- View, filter, mark settled, extend grace period with note
- Auto-suspend at day 8 unpaid, admin notified

#### 6.5.3 Booking Oversight
- View all bookings with filters, full drill-down with status timestamps
- Manually override booking status (action logged to AdminLogs)
- Approve/reject provider cancellation requests

#### 6.5.4 Service Category Management
- Add/edit/deactivate global categories

#### 6.5.5 Platform Configuration
- Booking Fee amount, quote expiry window, max vehicles per account, updated quote limit
- All stored in PlatformConfig — no deploy required

#### 6.5.6 Analytics Dashboard
- Platform: bookings, status breakdown, Booking Fee revenue, Monthly Platform Fee revenue, combined
- Providers: top by volume, high cancellation rate, overdue invoices
- Customers: registered total, growth, repeat rate
- Operational: pickup utilization, avg booking-to-completion, custom quote conversion rate

#### 6.5.7 Dispute and Support Management
- View flagged bookings, add internal notes, update dispute status
- Send admin message to customer or provider

---

## 7. Booking State Machine [v2.0]

### 7.1 Canonical Status Transition Table

| From Status | To Status | Actor | Precondition | Side Effects | Notifications |
|---|---|---|---|---|---|
| *(none)* | `pending` | System | Payment success | Booking created, slot locked, idempotency key consumed | Customer: booking confirmed. Provider: new booking alert |
| `pending` | `confirmed` | Operations Manager | Booking in pending, provider active | Slot confirmed | Customer: booking accepted |
| `pending` | `cancelled` | Operations Manager | Booking in pending | Booking Fee refund initiated, slot released | Customer: booking rejected |
| `pending` | `cancelled` | System (timeout) | 24 hrs elapsed, no provider action | Booking Fee refund initiated, slot released | Customer: auto-cancelled |
| `confirmed` | `in_progress` | Operations Manager | Booking confirmed, scheduled time reached or passed | — | Customer: repair in progress |
| `in_progress` | `awaiting_approval` | Operations Manager | Booking in_progress, max updated quotes not reached | UpdatedQuote record created, 24-hr expiry timer started, provider status-update locked | Customer: updated quote received (in-app + email) |
| `awaiting_approval` | `in_progress` | Customer (approve) | UpdatedQuote pending, within 24 hrs | UpdatedQuote status → approved, repair cost updated | Provider: customer approved |
| `awaiting_approval` | `in_progress` | Customer (reject) | UpdatedQuote pending, within 24 hrs | UpdatedQuote status → rejected, issue documented on invoice note | Provider: customer rejected |
| `awaiting_approval` | `in_progress` | System (timeout) | 24 hrs elapsed, no customer response | UpdatedQuote status → expired, issue documented on invoice note | Customer: quote expired. Provider: quote expired |
| `in_progress` | `ready` | Operations Manager | Booking in_progress | Invoice generated, repair payment notification sent | Customer: vehicle ready |
| `ready` | `completed` | System | repair_payment_status = paid OR payment_mode = at_garage AND marked paid | — | Customer: booking completed |
| `confirmed` | `cancelled` (pending admin) | Operations Manager | Booking confirmed, admin approval required | Cancellation request created | Admin: cancellation request |
| `cancelled` (admin approved) | `cancelled` | Admin | Cancellation request exists | Booking Fee refunded, strike logged, slot released | Customer: cancelled. Provider: admin decision |
| Any non-terminal | `cancelled` | Admin | Override | Full refund if applicable, logged to AdminLogs | Customer + Provider notified |

**Terminal statuses:** `completed`, `cancelled` — no further transitions allowed.

**Awaiting Approval lock:** While status = `awaiting_approval`, the Operations Manager UI disables all status-change buttons. API returns 409 Conflict if status-change attempted.

### 7.2 Driver Task State Machine (Pickup Bookings Only)

| From | To | Actor | Trigger |
|---|---|---|---|
| *(none)* | `assigned` | Operations Manager | Driver assigned to booking |
| `assigned` | `en_route_to_customer` | Driver | Driver starts trip |
| `en_route_to_customer` | `vehicle_picked_up` | Driver | Vehicle collected |
| `vehicle_picked_up` | `delivered_to_garage` | Driver | Arrives at garage |
| `delivered_to_garage` | `en_route_return` | Driver | After booking reaches `ready` |
| `en_route_return` | `returned_to_customer` | Driver | Vehicle returned |

---

## 8. Non-Functional Requirements

### 8.1 Performance
- Page load: < 2 seconds on standard broadband
- Booking confirmation: < 3 seconds post payment
- Search results: < 1.5 seconds
- Support: 1,000 concurrent users at launch

### 8.2 Security
- HTTPS with TLS 1.2+
- bcrypt password hashing (cost factor 12)
- JWT: 15-min access token, 7-day refresh token
- SQL injection and XSS prevention on all inputs
- RBAC server-side on all endpoints
- File uploads: type and size validated
- Sensitive admin actions logged (AdminLogs table)

### 8.3 Scalability
- Modular architecture for future service verticals
- Multi-city in data model from day one
- API-first backend (FastAPI) for future mobile apps
- Stateless backend for horizontal scaling

### 8.4 Reliability and Availability
- Target uptime: 99.5% monthly
- Daily automated database backups with point-in-time recovery
- Graceful error handling
- Payment failures: no booking created, no charge retained

### 8.5 Usability
- Responsive: desktop, tablet, mobile browsers
- WCAG 2.1 AA compliance
- Booking flow completable in < 3 minutes
- Critical actions: 2 clicks/taps max

### 8.6 Maintainability
- Documented codebase, consistent naming
- Dev / staging / production environments
- Centralized error tracking (Sentry)
- All admin-configurable values in PlatformConfig

---

## 9. Suggested Tech Stack

| Layer | Recommendation |
|-------|----------------|
| Frontend | React.js + Tailwind CSS |
| Backend | Python + FastAPI |
| Database | PostgreSQL |
| ORM | SQLAlchemy + Alembic (migrations) |
| Auth | JWT + bcrypt (via passlib) |
| File Storage | AWS S3 or Cloudinary |
| Email | SendGrid or Resend |
| Payments | Razorpay (OD-2) |
| KYC / DigiLocker | Surepass (Aadhaar + RC APIs) |
| Background Jobs | Celery + Redis |
| Hosting | Vercel (frontend) + Railway or Render (backend) |
| Maps | Google Maps API |
| Error Tracking | Sentry |
| API Docs | FastAPI auto-generated (Swagger UI + ReDoc) |

---

## 10. Quote and Updated Quote Edge Cases [v2.0]

### 10.1 Custom Quote Request Edge Cases

| Scenario | System Behavior |
|---|---|
| Customer submits quote then customer cancels request | Request status → `declined`, vehicle unlocked, no charge |
| Provider responds after 48-hr expiry | Response ignored (API returns 410 Gone), request stays `expired` |
| Customer tries to submit a second quote while one is active | API returns 409 Conflict: "Active quote request exists for this vehicle" |
| Customer approves but payment fails | Booking not created, quote status remains `quote_sent`, customer can retry payment |
| Provider account suspended while quote is pending | Quote auto-expired, customer notified, vehicle unlocked |

### 10.2 Mid-Repair Updated Quote Edge Cases

| Scenario | System Behavior |
|---|---|
| Provider tries to send second updated quote while first is pending | API returns 409: "Updated quote already pending for this booking" |
| Customer approves but repair cost update fails in DB | Transaction rolled back, status stays `awaiting_approval`, error surfaced to provider |
| Provider tries to change status while `awaiting_approval` | API returns 409: "Booking is awaiting customer approval" |
| Customer neither approves nor rejects within 24 hrs | System auto-rejects (background job), status → `in_progress`, invoice note added |
| Provider account suspended while updated quote is pending | Updated quote auto-expired, booking returns to `in_progress`, original scope completed |
| Second updated quote after first was rejected/expired | Allowed if max limit not reached, new 24-hr window starts |

### 10.3 Locking Behavior Summary

| Lock | Triggered By | Released By |
|---|---|---|
| Vehicle quote lock | Customer submits custom quote | Quote approved, declined, or expired |
| Booking status lock | Updated quote sent (awaiting_approval) | Customer approval, rejection, or 24-hr expiry |
| Slot lock | Booking payment success | Booking cancelled or completed |

---

## 11. Payment Architecture and Ledger [v2.0]

### 11.1 Payment Events and Timing

| Event | Actor | Amount | Method | Timing |
|---|---|---|---|---|
| Booking Fee charge | Customer | PlatformConfig: booking_fee | Online only (Razorpay) | At booking confirmation, before booking is created |
| Booking Fee refund (> 2 hr cancel) | System | 100% of Booking Fee | Razorpay refund API | Within 5-7 business days |
| Booking Fee forfeiture (< 2 hr cancel) | System | Booking Fee kept by Torqe | No action needed | Immediately on cancellation |
| Booking Fee refund (provider reject/timeout) | System | 100% of Booking Fee | Razorpay refund API | Initiated within 1 hour of cancellation |
| Repair cost — online | Customer | repair_cost | Razorpay (new order) | After Operations Manager marks `ready` |
| Repair cost — at garage | Customer | repair_cost | Cash/card directly | Provider marks "Paid at Garage" in app |
| Monthly Platform Fee | Torqe → Provider | Slab-based | Bank transfer / offline | Invoiced 1st of month, due in 7 days |

### 11.2 Idempotency and Duplicate Event Handling

- Every payment request includes an idempotency key: `booking_id + event_type + timestamp_day`
- Payment gateway webhooks are processed exactly once: check `payment_events` table for existing `gateway_event_id` before processing
- If duplicate webhook received: return 200 OK, skip processing, log to audit
- Failed webhook: retry with exponential backoff (see Section 17)

### 11.3 Refund Paths and Timelines

| Trigger | Refund Amount | Timeline | Method |
|---|---|---|---|
| Provider rejects pending booking | 100% Booking Fee | < 1 hour (async job) | Razorpay Refund API |
| System auto-cancels (24-hr timeout) | 100% Booking Fee | < 1 hour | Razorpay Refund API |
| Customer cancels > 2 hrs | 100% Booking Fee | < 1 hour | Razorpay Refund API |
| Customer cancels < 2 hrs | 0% (forfeited) | N/A | — |
| Admin-approved provider cancellation | 100% Booking Fee | < 1 hour | Razorpay Refund API |

### 11.4 Payment Webhook Handling

```
POST /webhooks/razorpay
1. Verify HMAC signature using Razorpay webhook secret
2. Look up gateway_event_id in PaymentEvents table
3. If exists: return 200, skip (idempotent)
4. If not exists: insert PaymentEvents record, process event
5. On processing error: return 500, webhook will retry
6. Always return 200 after successful idempotent check
```

**New table required:**
`PaymentEvents: id, gateway_event_id, event_type, booking_id, amount, status, processed_at, raw_payload (JSON)`

### 11.5 Reconciliation Logic

- Daily background job at 2:00 AM IST: compare Razorpay settlement report vs Torqe Bookings table
- Flag any booking where payment_status = `paid` but no matching Razorpay settlement
- Flag any Razorpay settlement with no matching booking
- Mismatches logged to `ReconciliationAlerts` table, admin dashboard alert raised

---

## 12. Slot and Capacity Logic [v2.0]

### 12.1 Capacity Model

- Provider sets their own `bay_count` (number of concurrent service bays) from their settings panel — admin cannot modify it
- Default `bay_count = 1` at onboarding; provider updates it at any time
- Slots are generated as hourly blocks within the provider's working hours (e.g. 09:00–10:00, 10:00–11:00, 11:00–12:00...)
- Provider capacity = number of concurrent service bays (`ServiceProviders.bay_count`, default 1)
- A slot is available if: `booked_concurrent_count < bay_count` at that hour

### 12.2 Slot Availability Rules

- Blocked dates: fully unavailable — no slots generated
- Working hours: slots generated only within open hours
- **Minimum advance booking: 2 hours from current time (IST)**
  - If current time is 09:00 AM → earliest bookable slot is 11:00 AM
  - If current time is 09:45 AM → earliest bookable slot is 12:00 PM (current time + 2 hrs = 11:45, rounded up to next hour)
  - Slots within the 2-hour window are greyed out and non-selectable on the calendar
- Buffer time between slots: **none** — slots are back-to-back hourly blocks. Bay count controls concurrency.
- All times in IST (UTC+5:30) — v1.0 only

### 12.3 Slot Generation Example

Provider working hours: 09:00 AM – 06:00 PM, bay_count = 1
Current time: 09:00 AM IST

| Slot | Available to Customer |
|---|---|
| 09:00 – 10:00 | No — within 2-hour advance window |
| 10:00 – 11:00 | No — within 2-hour advance window |
| 11:00 – 12:00 | Yes (first available) |
| 12:00 – 01:00 | Yes |
| ... | Yes (if not booked) |
| 05:00 – 06:00 | Yes (last slot) |

### 12.4 Overbooking Prevention

- Slot is soft-locked when customer enters checkout (5-minute Redis TTL hold)
- Slot is hard-locked when Booking Fee payment succeeds
- If two customers attempt the same slot simultaneously: first successful payment wins, second receives 409 Conflict — "Slot no longer available, please choose another time"

### 12.5 Provider Response Timeout

- If provider does not accept/reject a `pending` booking within 24 hours:
  - Background job auto-cancels the booking
  - Booking Fee refunded (100%)
  - Customer notified: "Provider did not respond, booking cancelled"
  - Provider cancellation strike NOT logged (system timeout, not provider choice)

### 12.6 Timezone Rules

- All datetimes stored in UTC in the database
- All display, input, and slot generation in IST (UTC+5:30)
- 2-hour advance window calculated in IST
- Future: multi-timezone support per provider city (post-launch)

---

## 13. Cancellation Policy Matrix [v2.0]

| Actor | Booking Status | Condition | Outcome | Booking Fee | Strike Logged | Notifications |
|---|---|---|---|---|---|---|
| Customer | `pending` | Any time | Cancelled | Full refund | No | Customer, Provider |
| Customer | `confirmed` | > 2 hrs before appointment | Cancelled | Full refund | No | Customer, Provider |
| Customer | `confirmed` | < 2 hrs before appointment | Cancelled | Forfeited | No | Customer, Provider |
| Customer | `in_progress` | Any | Not allowed | — | — | Error shown |
| Customer | `awaiting_approval` | Any | Not allowed while pending approval | — | — | Error shown |
| Provider | `pending` | Any | Rejected (instant) | Full refund | No | Customer |
| Provider | `confirmed` or later | Any | Cancellation request submitted → admin reviews | Pending admin decision | Logged if admin approves | Admin, Customer (on admin decision) |
| System | `pending` | 24-hr provider timeout | Auto-cancelled | Full refund | No | Customer |
| Admin | Any | Override | Cancelled | Full refund if applicable | No (admin action) | Customer, Provider |

**Strike behavior:**
- Strike counter = `ServiceProviders.cancellation_strikes_30d`
- Background job resets counter every 30 days
- At 3 strikes: account auto-flagged, admin review triggered, provider notified
- Admin can clear strikes manually with note

---

## 14. Dispute and Refund SLA Policy [v2.0]

### 14.1 Response and Resolution Targets

| Dispute Type | Initial Response | Resolution Target |
|---|---|---|
| Customer complaint about service quality | 24 hours | 5 business days |
| Payment discrepancy / double charge | 4 hours | 2 business days |
| Provider cancellation dispute | 24 hours | 3 business days |
| Driver misconduct complaint | 12 hours | 3 business days |

### 14.2 Dispute Ownership and Escalation

1. Admin creates dispute record, sets status = `open`
2. Admin reviews evidence and contacts both parties
3. If unresolved in target window: escalate to senior admin (future role — for v1.0 flag with alert)
4. Final decision by admin: `resolved_customer_favor`, `resolved_provider_favor`, or `resolved_partial`

### 14.3 Evidence Requirements

- Customer: screenshots, description, booking ID
- Provider: service photos (if available), completion notes
- Admin: internal notes, timeline of status changes from AdminLogs

### 14.4 Final Decision Outcomes

| Decision | Action |
|---|---|
| Customer favor | Full or partial refund of repair cost, strike against provider if applicable |
| Provider favor | No refund, dispute closed |
| Partial | Partial refund, shared responsibility noted |

**New table required:**
`Disputes: id, booking_id, raised_by (customer | provider), description, status (open | under_review | resolved), resolution, created_at, resolved_at`

---

## 15. Provider and Driver Verification Policy [v2.0]

### 15.1 Provider Onboarding Checklist (KYC)

| Document | Required | Notes |
|---|---|---|
| GST Certificate | Yes | Must be valid and match business name |
| Business address proof | Yes | Utility bill or lease agreement |
| Owner Aadhaar / PAN | Yes | Identity verification |
| Signed Torqe contract | Yes | Uploaded by admin as PDF |
| Business photos | Recommended | Min 2 photos for profile |

### 15.2 Verification States

| State | Meaning | Customer Visibility |
|---|---|---|
| `pending` | Documents submitted, under review | Not listed publicly |
| `verified` | All documents approved | Verified badge shown on profile |
| `rejected` | Documents failed review | Not listed, owner notified |
| `suspended` | Account action taken | Removed from search, existing bookings handled |

### 15.3 Verification in UI and Ranking

- Verified providers show a checkmark badge on their profile and search results
- Unverified or rejected providers are not discoverable by customers
- Verification status is a hard filter in search (not a ranking signal — see Section 21)

### 15.4 Suspension Triggers

| Trigger | Auto or Manual | Action |
|---|---|---|
| Monthly invoice unpaid (day 8) | Auto | Suspended, no new bookings |
| 3 post-confirmation cancellations in 30 days | Auto-flag | Admin reviews, may suspend |
| Customer fraud or misconduct report | Manual (admin) | Immediate suspension pending review |
| Driver misconduct | Manual (admin) | Driver deactivated, provider notified |

---

## 16. Review Trust and Moderation Policy [v2.0]

### 16.1 Review Integrity Rules

- One review per completed booking per reviewee type (provider or driver)
- Reviews can only be submitted by the customer who made the booking
- Reviews cannot be edited or deleted by the customer after submission
- Review submission window: 30 days after booking completion, after which prompt is hidden

### 16.2 Abuse and Spam Detection

- Reviews flagged automatically if: submitted within 30 seconds of prompt (bot heuristic), or comment contains blacklisted keywords
- Flagged reviews held for admin moderation before publishing

### 16.3 Reporting Workflow

- Providers and drivers can report a review as inappropriate via their portal
- Reported reviews marked `under_review` — remain visible during review
- Admin reviews within 5 business days

### 16.4 Removal and Appeal Criteria

| Reason | Action |
|---|---|
| Fake or automated review | Removed, reviewer account flagged |
| Offensive or abusive language | Removed, customer warned |
| Extortion (negative review unless paid) | Removed, customer investigated |
| Genuine negative experience | Kept — cannot be removed by provider request alone |

### 16.5 Review Impact on Ranking

- Average rating recalculated on each new review submission
- Bayesian average used to prevent distortion from very few reviews: `(v / (v+m)) * R + (m / (v+m)) * C` where v = review count, m = minimum reviews threshold (default 10), R = provider average, C = platform average
- Updated in `ServiceProviders.rating_score` field on each review write

**Additional field required:**
`ServiceProviders: rating_score (float), review_count (int)`

---

## 17. Background Jobs and Scheduler [v2.0]

All jobs run via Celery + Redis. All jobs are idempotent.

| Job | Schedule | Action | On Failure |
|---|---|---|---|
| `expire_pending_bookings` | Every 15 min | Cancel bookings pending > 24 hrs, refund Booking Fee | Retry 3x with 5-min backoff, dead-letter alert |
| `expire_quote_requests` | Every 30 min | Expire QuoteRequests pending > 48 hrs | Retry 3x |
| `expire_updated_quotes` | Every 15 min | Expire UpdatedQuotes pending > 24 hrs, auto-reject, return booking to in_progress | Retry 3x |
| `generate_monthly_invoices` | 1st of month, 00:01 IST | Create MonthlyInvoice records for all active providers | Retry 3x, alert if fails |
| `auto_suspend_providers` | Daily 08:00 IST | Suspend providers with overdue invoice > 7 days | Retry 3x, admin alert |
| `reset_cancellation_strikes` | Daily 00:01 IST | Reset strikes > 30 days old | Retry 3x |
| `pickup_reminder_driver` | Every 5 min | Send reminder if pickup is within 30 min and no en_route status | Retry 2x |
| `reconciliation_check` | Daily 02:00 IST | Compare Razorpay settlements vs DB | Alert admin on mismatch |
| `refund_booking_fee` | Triggered (not scheduled) | Initiate Razorpay refund on cancellation | Retry 5x with exponential backoff, dead-letter queue |

**Dead-letter handling:** Failed jobs after max retries → `FailedJobs` table with payload + error. Admin alert raised. Manual re-trigger available from admin panel.

---

## 18. Notification Reliability [v2.0]

### 18.1 Delivery Guarantees

- In-app notifications: stored in `Notifications` table, delivered via polling or WebSocket. At-least-once delivery.
- Email notifications: sent via SendGrid/Resend with delivery webhook. Failed emails retried up to 3 times.
- No push notifications in v1.0 (web only).

### 18.2 Retry Policy

| Channel | Max Retries | Backoff | On Final Failure |
|---|---|---|---|
| In-app | 1 (DB write) | — | Log error, Sentry alert |
| Email | 3 | 5 min, 15 min, 60 min | Log failure, mark as undelivered |

### 18.3 Read/Unread State

- Notifications stored with `is_read` (bool), `read_at` (timestamp)
- Unread count shown in nav badge
- Mark all read on notification panel open

**New table required:**
`Notifications: id, user_id, event_type, title, body, booking_id (nullable), is_read, read_at, created_at`

---

## 18b. Customer KYC — Aadhaar and Vehicle RC Verification [v2.0]

### 18b.1 KYC Provider: Surepass

Torqe uses **Surepass** as the third-party KYC provider. Surepass wraps the DigiLocker and UIDAI APIs and handles compliance, licensing, and consent management. No direct UIDAI or NHA empanelment is required from Torqe.

| API Used | Purpose |
|---|---|
| Surepass DigiLocker Aadhaar API | Fetches Aadhaar details (name, DOB, gender) via customer's DigiLocker consent |
| Surepass DigiLocker RC Fetch API | Fetches RC details (owner name, make, model, year, fuel type, expiry) by registration number |

### 18b.2 Aadhaar KYC State Machine

| Status | Meaning | Customer Access |
|---|---|---|
| `pending` | KYC not started or not completed | Blocked — redirected to KYC screen on every login |
| `verified` | Aadhaar verified via DigiLocker | Full platform access |
| `failed` | API error or consent denied (retryable) | Blocked — shown retry prompt |

- `kyc_status` stored on `Users` table for customers
- State can only move: `pending → verified` or `pending → failed → verified`
- Once `verified`, cannot be reversed or re-triggered (except by admin for fraud investigation)

### 18b.3 Name Matching Logic (Aadhaar vs RC)

When a customer adds a vehicle, the system compares:
- `CustomerKYC.verified_name` — name from Aadhaar
- `Vehicles.rc_owner_name` — name from DigiLocker RC

**Matching algorithm:**
1. Normalize both strings: lowercase, trim whitespace, remove punctuation
2. Calculate similarity using token sort ratio (handles name order differences e.g. "Rahul Kumar" vs "Kumar Rahul")
3. Match threshold: **≥ 90% similarity** → vehicle added
4. Below threshold → hard block, error shown to customer

### 18b.4 Data Privacy Rules

| Data | Stored? | Retention |
|---|---|---|
| Full Aadhaar number | Never stored | N/A |
| Masked Aadhaar (last 4 digits) | Yes — `CustomerKYC.aadhaar_number_masked` | Retained for life of account |
| Verified name from Aadhaar | Yes — `CustomerKYC.verified_name` | Retained, used for RC matching |
| Date of birth | Yes — `CustomerKYC.date_of_birth` | Retained |
| Full Aadhaar address | Not stored | N/A |
| RC owner name | Yes — `Vehicles.rc_owner_name` | Retained per vehicle |
| Surepass request ID | Yes — for audit/support only | 2 years |

- All KYC data transmitted over HTTPS
- `CustomerKYC` table access restricted to backend service only — not exposed via any customer-facing API response
- Admin can view KYC status but not raw Aadhaar or RC data

### 18b.5 Surepass API Integration Flow

```
Aadhaar KYC:
POST /kyc/aadhaar/initiate
  → Call Surepass: generate DigiLocker consent URL for Aadhaar
  → Return consent URL to frontend
  → Customer completes DigiLocker consent in browser
  → Surepass webhook / callback: POST /webhooks/surepass/aadhaar
  → On success: store CustomerKYC record, set Users.kyc_status = verified
  → On failure: set Users.kyc_status = failed

Vehicle RC:
POST /kyc/vehicle/verify  { registration_number: "KA01AB1234" }
  → Check Users.kyc_status == verified (else 403)
  → Call Surepass RC API with registration number
  → Receive: owner_name, make, model, year, fuel_type, rc_expiry, vehicle_class
  → Run name match: CustomerKYC.verified_name vs rc_owner_name
  → If match >= 90%: create Vehicles record, return vehicle details
  → If no match: return 422 with specific error code
```

### 18b.6 KYC Rate Limiting

| Endpoint | Limit | Window |
|---|---|---|
| POST /kyc/aadhaar/initiate | 3 requests | Per user per hour |
| POST /kyc/vehicle/verify | 5 requests | Per user per hour |

Prevents abuse of third-party API calls (Surepass charges per API call).

### 18b.7 Admin KYC Oversight

- Admin can view KYC status per customer (verified / pending / failed)
- Admin can view timestamp of verification and Surepass request ID
- Admin can manually flag a KYC for review (e.g. suspected fraud) — sets `kyc_status = flagged`, blocks customer access
- Admin cannot view raw Aadhaar number or full address
- All admin KYC actions logged to AdminLogs

---

## 19. Data Models (Core Entities)

### Users
`id, name, email, phone, password_hash, role (customer | provider_owner | provider_pricing_manager | provider_operations_manager | driver | admin), provider_id (FK, nullable), kyc_status (pending | verified | failed — for customers only, null for other roles), status (active | inactive), created_at, updated_at`

### CustomerKYC
`id, customer_id (FK→Users, unique), aadhaar_number_masked (varchar — last 4 digits only e.g. XXXX-XXXX-1234), verified_name (varchar — name as returned by Aadhaar/DigiLocker), date_of_birth (date), gender (varchar), verified_at (timestamptz), surepass_request_id (varchar — for audit/support), created_at`

> Full Aadhaar number is never stored. Only masked number retained for reference. `verified_name` is used for RC name-matching during vehicle add.

### Vehicles
`id, customer_id (FK→Users), registration_number (varchar, unique), make (varchar), model (varchar), year (int), fuel_type (petrol|diesel|electric|cng), vehicle_type (car|two_wheeler), rc_owner_name (varchar — as fetched from DigiLocker), verification_source (digilocker), verification_status (verified), rc_expiry_date (date, nullable), status (active|deleted), created_at`

> All vehicle fields except `registration_number` are auto-populated from DigiLocker RC data via Surepass. Manual entry is not allowed.

### ServiceProviders
`id, owner_user_id (FK→Users), business_name, address, city, lat, lng, description, working_hours (JSONB), blocked_dates (JSONB), bay_count (int, default 1), contract_document_url, cancellation_strikes_30d (int), invoice_status (active|suspended), verification_status (pending|verified|rejected|suspended), rating_score (float), review_count (int), status (active|inactive), created_at, updated_at`

### ProviderSlabs
`id, provider_id (FK→ServiceProviders), bookings_from (int), bookings_to (int, nullable for open-ended), fee_amount (decimal), created_at, updated_at`

### ServiceCategories
`id, name, status (active|inactive), created_at`

### Services
`id, provider_id (FK→ServiceProviders), category_id (FK→ServiceCategories), name, description, price (decimal), estimated_duration_mins (int), vehicle_types (car|two_wheeler|both), status (active|inactive), created_at, updated_at`

### Bookings
`id, customer_id (FK→Users), provider_id (FK→ServiceProviders), vehicle_id (FK→Vehicles), service_id (FK→Services, nullable), booking_type (standard|custom), status (pending|confirmed|in_progress|awaiting_approval|ready|completed|cancelled), delivery_mode (self_dropoff|pickup), pickup_address (JSONB, nullable), pickup_time (timestamptz, nullable), scheduled_at (timestamptz), booking_fee (decimal), repair_cost (decimal, nullable), repair_payment_mode (online|at_garage, nullable), repair_payment_status (pending|paid), booking_fee_refunded (bool), cancellation_reason (text, nullable), cancelled_at (timestamptz, nullable), idempotency_key (varchar, unique), version (int, default 1 — optimistic locking), created_at, updated_at`

### BookingStatusHistory
`id, booking_id (FK→Bookings), from_status (varchar, nullable), to_status (varchar), actor_id (FK→Users, nullable), actor_role (varchar), note (text, nullable), created_at`

> Append-only. Written on every status transition. Source of truth for status timestamps shown in admin drill-down (PRD Section 6.5.3) and dispute evidence (PRD Section 14.3).

### CancellationRequests
`id, booking_id (FK→Bookings, unique), provider_id (FK→ServiceProviders), reason (text), status (pending|approved|rejected), admin_note (text, nullable), reviewed_by (FK→Users, nullable), created_at, reviewed_at (timestamptz, nullable)`

> Created when a provider submits a post-confirmation cancellation request. Booking stays `confirmed` until admin approves or rejects. One active request per booking at a time.

### PaymentEvents
`id, gateway_event_id (varchar, unique), event_type, booking_id (FK), amount (decimal), status, processed_at, raw_payload (JSONB)`

### UpdatedQuotes
`id, booking_id (FK→Bookings), provider_id (FK), issue_description (text), extra_cost (decimal), status (pending|approved|rejected|expired), sent_at, expires_at, responded_at, created_at`

### QuoteRequests
`id, customer_id (FK→Users), provider_id (FK→ServiceProviders), vehicle_id (FK→Vehicles), problem_description (text), attachment_urls (JSONB), preferred_date (date), preferred_time (time), delivery_mode, status (pending|quote_sent|approved|declined|expired), quoted_price (decimal, nullable), quoted_duration_mins (int, nullable), quote_sent_at, expires_at, responded_at, created_at`

### DriverTasks
`id, booking_id (FK→Bookings, unique), driver_id (FK→Users), status (assigned|en_route_to_customer|vehicle_picked_up|delivered_to_garage|en_route_return|returned_to_customer), assigned_at, completed_at`

### MonthlyInvoices
`id, provider_id (FK→ServiceProviders), month (int), year (int), total_bookings (int), slab_applied (JSONB), invoice_amount (decimal), due_date (date), grace_extended_until (date, nullable), status (pending|settled|overdue|suspended), settled_at, created_at`

### Invoices
`id, booking_id (FK→Bookings, unique), repair_cost (decimal), booking_fee (decimal), total_amount (decimal), additional_issue_note (text, nullable), payment_mode (online|at_garage), issued_at, paid_at`

### Reviews
`id, booking_id (FK→Bookings), customer_id (FK→Users), reviewee_type (provider|driver), reviewee_id (int), rating (int, 1-5), comment (text, nullable), status (published|flagged|removed), created_at`

### Disputes
`id, booking_id (FK→Bookings), raised_by_user_id (FK→Users), raised_by_role, description (text), status (open|under_review|resolved), resolution (text, nullable), created_at, resolved_at`

### Notifications
`id, user_id (FK→Users), event_type (varchar), title (varchar), body (text), booking_id (FK, nullable), is_read (bool), read_at (timestamptz, nullable), created_at`

### AdminLogs
`id, admin_id (FK→Users), action (varchar), entity_type (varchar), entity_id (int), note (text), created_at`

### PlatformConfig
`id, key (varchar, unique), value (text), updated_by (FK→Users), updated_at`

### FailedJobs
`id, job_name, payload (JSONB), error (text), retry_count, created_at`

### ReconciliationAlerts
`id, alert_type, booking_id (nullable), gateway_ref (varchar, nullable), description, status (open|resolved), created_at`

---

## 20. Security and Compliance [v2.0]

### 20.1 Rate Limiting

| Endpoint | Limit | Window |
|---|---|---|
| POST /auth/login | 5 requests | Per IP per minute |
| POST /auth/register | 3 requests | Per IP per minute |
| POST /auth/reset-password | 3 requests | Per email per hour |
| POST /bookings | 10 requests | Per user per minute |
| POST /webhooks/razorpay | 100 requests | Per minute (gateway only) |
| GET /search/providers | 60 requests | Per user per minute |

- 429 Too Many Requests returned on breach
- Brute-force: 5 failed logins → 15-minute account lockout
- Lockout stored in Redis, not DB (for performance)

### 20.2 PII Encryption at Rest

| Field | Encryption |
|---|---|
| `Users.phone` | AES-256 encrypted at application layer |
| `Users.password_hash` | bcrypt (not reversible) |
| `Bookings.pickup_address` | AES-256 encrypted at application layer |
| `CustomerKYC.verified_name` | AES-256 encrypted at application layer |
| `CustomerKYC.date_of_birth` | AES-256 encrypted at application layer |
| `Vehicles.rc_owner_name` | AES-256 encrypted at application layer |
| Contract PDFs | Stored in S3 with server-side encryption (SSE-S3) |

### 20.3 Data Retention and Deletion

| Data Type | Retention | Action on Expiry |
|---|---|---|
| Soft-deleted user accounts | 90 days | Hard delete, anonymize booking records |
| Completed booking records | 5 years | Archived (read-only) |
| Cancelled booking records | 2 years | Archived |
| Payment records | 7 years | Legal requirement |
| Admin audit logs | 2 years | Archived |
| Notification records | 90 days | Hard deleted |

### 20.4 Consent and Sensitive Action Logging

- All admin overrides logged to AdminLogs with actor, action, entity, and note
- Payment events logged to PaymentEvents table
- Sensitive config changes (Booking Fee, slab edits) logged to AdminLogs
- User account deletions logged with timestamp and requesting user ID

---

## 21. Search and Ranking Strategy [v2.0]

### 21.1 Ranking Signals and Weights

| Signal | Weight | Notes |
|---|---|---|
| Verification status = verified | Hard filter | Non-verified excluded entirely |
| Proximity to customer | 40% | Applied at query time per customer location (haversine); NOT stored in `ranking_score` |
| Bayesian average rating | 30% | See Section 16.5 |
| Acceptance rate (last 30 days) | 15% | Higher = better |
| Booking volume (last 30 days) | 10% | Moderate activity preferred |
| Profile completeness | 5% | Photos, description, working hours filled |

> **Implementation note:** `ServiceProviders.ranking_score` stores only the 60% base score (rating + acceptance + volume + completeness), recalculated nightly. Proximity (40%) is computed per customer at query time and multiplied in to produce the final sort order. This is because proximity changes per customer and cannot be pre-computed.

### 21.2 Tie-Break Logic

- Equal composite score: sort by `review_count` descending, then `created_at` ascending (oldest first = established)

### 21.3 Anti-Gaming Controls

- Review bombing detection: > 5 reviews in 24 hours from different accounts flagged for moderation
- Fake acceptance rate prevention: auto-cancellations by system timeout do NOT count against acceptance rate
- Ranking score recalculated nightly (batch job at 03:00 IST) and stored in `ServiceProviders.ranking_score`

### 21.4 Search Result Freshness

- Ranking score recalculated nightly
- Availability filter (today/this week) evaluated in real time against slot data

---

## 22. Provider Performance Scorecard [v2.0]

| Metric | Formula | Displayed To | Impact |
|---|---|---|---|
| Acceptance Rate | accepted_bookings / total_pending_bookings (last 30 days) | Admin, Provider Owner | Ranking signal (15%) |
| Cancellation Rate | provider_approved_cancellations / confirmed_bookings (last 30 days) | Admin | Suspension trigger at 15% |
| On-Time Rate | bookings_marked_in_progress_within_30min_of_scheduled / confirmed_bookings | Admin | Informational (v1.0) |
| Avg Completion Time | avg(completed_at - confirmed_at) in hours | Admin | Informational (v1.0) |
| Avg Rating | Bayesian average (Section 16.5) | Public, Admin | Ranking signal (30%) |
| Strike Count | cancellation_strikes_30d | Admin only | Suspension trigger at 3 |

Scorecard visible to admin in provider detail view. Provider Owner sees own simplified version.

---

## 23. RBAC Permission Matrix [v2.0]

| Resource / Action | Customer | Provider Owner | Pricing Manager | Operations Manager | Driver | Admin |
|---|---|---|---|---|---|---|
| Complete Aadhaar KYC | Yes | No | No | No | No | No |
| View own KYC status | Yes | No | No | No | No | No |
| View customer KYC status | No | No | No | No | No | Yes |
| Flag / unflag KYC (fraud) | No | No | No | No | No | Yes |
| Add vehicle (requires KYC verified) | Yes | No | No | No | No | No |
| Register / login | Yes | Yes | Yes | Yes | Yes | Yes |
| View own profile | Yes | Yes | Yes | Yes | Yes | Yes |
| Edit own profile | Yes | Yes | Yes | Yes | Yes | Yes |
| Add/edit vehicles | Yes | No | No | No | No | No |
| Search providers | Yes | No | No | No | No | Yes |
| Create booking | Yes | No | No | No | No | No |
| Cancel booking | Yes (rules apply) | No | No | No | No | Yes (override) |
| Accept/reject booking | No | No | No | Yes | No | Yes (override) |
| Update booking status | No | No | No | Yes | No | Yes (override) |
| Send updated quote | No | No | No | Yes | No | No |
| Approve/reject updated quote | Yes | No | No | No | No | No |
| View all bookings (platform) | No | No | No | No | No | Yes |
| View own bookings | Yes | No | No | No | No | — |
| View provider's bookings | No | Yes | Yes | Yes | No | Yes |
| Add/edit services | No | Yes | Yes | No | No | No |
| View earnings | No | Yes | No | No | No | Yes |
| Create staff accounts | No | Yes | No | No | No | No |
| Create driver accounts | No | Yes | No | Yes | No | No |
| Assign driver to booking | No | Yes | No | Yes | No | No |
| Update driver task status | No | No | No | No | Yes | No |
| Create provider account | No | No | No | No | No | Yes |
| Configure platform settings | No | No | No | No | No | Yes |
| Edit provider slabs | No | No | No | No | No | Yes |
| Mark invoice settled | No | No | No | No | No | Yes |
| Override booking status | No | No | No | No | No | Yes |
| View admin audit logs | No | No | No | No | No | Yes |
| Manage disputes | No | No | No | No | No | Yes |
| Submit review | Yes | No | No | No | No | No |
| Submit driver cancellation request | No | No | No | Yes | No | No |
| Approve cancellation request | No | No | No | No | No | Yes |

---

## 24. API Contract [v2.0]

### 24.1 Conventions

- Base URL: `https://api.torqe.in/v1`
- Auth: `Authorization: Bearer <access_token>` on all protected routes
- Pagination: `?page=1&page_size=20` (default page_size=20, max=100)
- Sorting: `?sort_by=created_at&order=desc`
- Filters: query params per endpoint (e.g. `?status=confirmed&city=bengaluru`)
- Dates: ISO 8601 UTC (`2026-03-05T10:30:00Z`)
- All responses: `{ "data": ..., "meta": { "page": 1, "total": 100 } }` or `{ "error": { "code": "...", "message": "..." } }`

### 24.2 Standard Error Codes

| HTTP Code | Error Code | Meaning |
|---|---|---|
| 400 | `VALIDATION_ERROR` | Invalid input fields |
| 401 | `UNAUTHORIZED` | Missing or invalid token |
| 403 | `FORBIDDEN` | Valid token but insufficient role |
| 404 | `NOT_FOUND` | Resource does not exist |
| 409 | `CONFLICT` | Slot taken, quote active, status lock |
| 410 | `GONE` | Resource expired (e.g. quote) |
| 422 | `UNPROCESSABLE` | Business rule violation (e.g. max quotes reached) |
| 429 | `RATE_LIMITED` | Too many requests |
| 500 | `INTERNAL_ERROR` | Unexpected server error |

All error responses include: `{ "error": { "code": "CONFLICT", "message": "Slot no longer available", "trace_id": "abc123" } }`

### 24.3 Endpoint Inventory (Summary)

**Auth**
- `POST /auth/register` — Customer registration
- `POST /auth/login` — All roles
- `POST /auth/refresh` — Refresh access token
- `POST /auth/logout` — Invalidate refresh token
- `POST /auth/reset-password/request` — Send OTP
- `POST /auth/reset-password/confirm` — Confirm OTP + new password

**Customer KYC**
- `POST /kyc/aadhaar/initiate` — Generate DigiLocker consent URL (customer, rate limited)
- `GET /kyc/status` — Get own KYC status (customer)
- `POST /webhooks/surepass/aadhaar` — Surepass callback on Aadhaar consent completion (internal)
- `POST /kyc/vehicle/verify` — Verify RC via DigiLocker + name match (customer, KYC required)
- `GET /admin/customers/{id}/kyc` — View customer KYC status (admin only)
- `POST /admin/customers/{id}/kyc/flag` — Flag/unflag KYC for fraud (admin only)

**Customers**
- `GET/PUT /customers/me` — Profile
- `GET/POST /customers/me/vehicles` — Vehicle list + add
- `GET/PUT/DELETE /customers/me/vehicles/{id}` — Vehicle detail
- `GET /customers/me/bookings` — Booking list (filterable)
- `GET /customers/me/bookings/{id}` — Booking detail

**Providers (Discovery)**
- `GET /providers` — Search + filter + sort (public)
- `GET /providers/{id}` — Provider profile (public)
- `GET /providers/{id}/services` — Service menu (public)
- `GET /providers/{id}/slots` — Available slots for a date (public)

**Bookings**
- `POST /bookings` — Create booking (customer)
- `POST /bookings/{id}/cancel` — Cancel booking (customer)
- `POST /bookings/{id}/accept` — Accept booking (operations manager)
- `POST /bookings/{id}/reject` — Reject booking (operations manager)
- `PUT /bookings/{id}/status` — Update status (operations manager)
- `POST /bookings/{id}/updated-quote` — Send mid-repair quote (operations manager)
- `POST /bookings/{id}/updated-quote/respond` — Approve or reject (customer)
- `POST /bookings/{id}/payment` — Initiate repair payment (customer)
- `POST /bookings/{id}/mark-paid-at-garage` — Mark repair paid (operations manager)
- `POST /bookings/{id}/invoice` — Generate invoice (owner)

**Quote Requests**
- `POST /quote-requests` — Submit custom request (customer)
- `GET /quote-requests` — List (customer own or provider incoming)
- `POST /quote-requests/{id}/respond` — Provider responds with quote
- `POST /quote-requests/{id}/approve` — Customer approves (triggers Booking Fee payment)
- `POST /quote-requests/{id}/decline` — Customer declines

**Reviews**
- `POST /reviews` — Submit review (customer, post-completion)
- `GET /reviews?reviewee_type=provider&reviewee_id={id}` — List reviews

**Driver Tasks**
- `GET /driver/tasks` — List today's tasks (driver)
- `PUT /driver/tasks/{id}/status` — Update task status (driver)

**Admin**
- `POST /admin/providers` — Create provider
- `GET/PUT /admin/providers/{id}` — Provider management
- `GET /admin/bookings` — All bookings
- `PUT /admin/bookings/{id}/status` — Override status
- `GET/POST /admin/invoices` — Monthly invoices
- `PUT /admin/invoices/{id}/settle` — Mark settled
- `GET /admin/disputes` — Dispute list
- `PUT /admin/disputes/{id}` — Update dispute
- `GET/PUT /admin/config` — Platform config
- `GET /admin/analytics` — Dashboard metrics

**Webhooks**
- `POST /webhooks/razorpay` — Payment gateway events

---

## 25. Database Constraints and Indexing [v2.0]

### 25.1 Unique Constraints

| Table | Constraint |
|---|---|
| Users | `UNIQUE(email)` |
| CustomerKYC | `UNIQUE(customer_id)` — one KYC record per customer |
| CustomerKYC | `UNIQUE(aadhaar_number_masked, verified_name)` — prevent duplicate Aadhaar across accounts |
| Vehicles | `UNIQUE(registration_number)` — one vehicle per registration number platform-wide |
| Bookings | `UNIQUE(idempotency_key)` |
| DriverTasks | `UNIQUE(booking_id)` — one task per booking |
| PaymentEvents | `UNIQUE(gateway_event_id)` |
| MonthlyInvoices | `UNIQUE(provider_id, month, year)` |
| Invoices | `UNIQUE(booking_id)` |
| Reviews | `UNIQUE(booking_id, reviewee_type, reviewee_id)` |
| PlatformConfig | `UNIQUE(key)` |

### 25.2 Foreign Key Integrity

All FK relationships are enforced with `ON DELETE RESTRICT` by default. Exceptions:
- `Notifications.booking_id`: `ON DELETE SET NULL` (notifications survive booking deletion)
- `AdminLogs`: no cascades — audit logs are permanent

### 25.3 Critical Indexes

| Table | Index | Purpose |
|---|---|---|
| BookingStatusHistory | `(booking_id, created_at)` | Status timeline in admin drill-down |
| CancellationRequests | `(booking_id)` | One active request per booking |
| CancellationRequests | `(provider_id, status)` | Admin cancellation request list |
| CustomerKYC | `(customer_id)` | KYC status lookup |
| CustomerKYC | `(aadhaar_number_masked)` | Duplicate Aadhaar check |
| Vehicles | `(registration_number)` | RC duplicate check |
| Vehicles | `(customer_id, status)` | Customer vehicle list |
| Bookings | `(provider_id, status, scheduled_at)` | Provider booking dashboard |
| Bookings | `(customer_id, status)` | Customer booking list |
| Bookings | `(scheduled_at, status)` | Background job: pending timeout |
| ServiceProviders | `(city, status, verification_status)` | Search filter |
| ServiceProviders | `(ranking_score DESC)` | Search sort |
| QuoteRequests | `(vehicle_id, status)` | Vehicle lock check |
| QuoteRequests | `(expires_at, status)` | Expiry background job |
| UpdatedQuotes | `(booking_id, status)` | Lock check |
| UpdatedQuotes | `(expires_at, status)` | Expiry background job |
| MonthlyInvoices | `(status, due_date)` | Suspension job |
| Notifications | `(user_id, is_read)` | Unread count |
| Reviews | `(reviewee_type, reviewee_id)` | Provider/driver rating lookup |
| DriverTasks | `(driver_id, status)` | Driver task dashboard |

---

## 26. Concurrency and Race Condition Handling [v2.0]

### 26.1 Slot Booking Conflict

**Scenario:** Two customers attempt to book the same slot simultaneously.

**Solution:**
1. On checkout entry: write Redis soft-lock key `slot:{provider_id}:{date}:{time}:{vehicle_type}` with 5-min TTL
2. On payment initiation: acquire PostgreSQL advisory lock for slot
3. After payment success: write Bookings record, release advisory lock
4. If lock already held: return 409 Conflict — "Slot no longer available, please choose another time"

### 26.2 Concurrent Status Updates

**Scenario:** Two requests attempt to update the same booking status simultaneously.

**Solution:**
- Use optimistic locking: `Bookings.version` (integer, incremented on each update)
- UPDATE query includes `WHERE id = {id} AND version = {expected_version}`
- If 0 rows affected: return 409 Conflict — "Booking was modified by another action, please refresh"

**Additional field required:** `Bookings.version (int, default 1)`

### 26.3 Duplicate Payment Callback

**Scenario:** Razorpay sends the same webhook event twice.

**Solution:** Check `PaymentEvents.gateway_event_id` before processing. If exists, return 200 OK and skip. Idempotent by design.

### 26.4 Admin Override Precedence

- Admin status overrides bypass optimistic locking checks
- Admin overrides are logged to AdminLogs before executing
- If an admin overrides a booking that a provider is simultaneously updating: admin wins, provider receives a stale-data error on their next action

---

## 27. Observability and Audit [v2.0]

### 27.1 Mandatory Business Events (Structured Logs)

Every event below must be logged with: `event_name`, `actor_id`, `actor_role`, `entity_type`, `entity_id`, `timestamp`, `metadata (JSON)`.

| Event | Trigger |
|---|---|
| `kyc.initiated` | Customer starts Aadhaar KYC |
| `kyc.verified` | Aadhaar KYC completed successfully |
| `kyc.failed` | KYC attempt failed (API error or consent denied) |
| `kyc.flagged` | Admin flags KYC for fraud review |
| `vehicle.rc_verified` | Vehicle RC verified and added via DigiLocker |
| `vehicle.rc_rejected` | RC rejected — name mismatch or not found |
| `booking.created` | Booking payment success |
| `booking.accepted` | Provider accepts |
| `booking.rejected` | Provider rejects |
| `booking.status_changed` | Any status transition |
| `booking.cancelled` | Any cancellation |
| `booking.completed` | Booking completed |
| `payment.booking_fee_charged` | Booking Fee payment success |
| `payment.refund_initiated` | Refund triggered |
| `payment.repair_paid` | Repair cost settled |
| `quote_request.submitted` | Customer submits custom request |
| `quote_request.responded` | Provider responds |
| `quote_request.approved` | Customer approves |
| `updated_quote.sent` | Provider sends mid-repair quote |
| `updated_quote.responded` | Customer responds |
| `updated_quote.expired` | Auto-expired by system |
| `provider.created` | Admin creates provider |
| `provider.suspended` | Auto or manual suspension |
| `provider.reinstated` | Admin reinstates |
| `admin.override` | Admin overrides any entity |
| `review.submitted` | Customer submits review |
| `review.flagged` | Review flagged for moderation |
| `dispute.created` | Dispute raised |
| `dispute.resolved` | Dispute closed |

### 27.2 Alert Thresholds

| Alert | Threshold | Owner |
|---|---|---|
| Payment webhook failure rate | > 5% in 5 min | Engineering |
| Booking creation failure rate | > 2% in 5 min | Engineering |
| Background job dead-letter queue | Any message | Engineering |
| Provider auto-suspension | Any | Admin |
| Reconciliation mismatch | Any | Admin + Finance |
| Review bomb detection | > 5 reviews / 24 hr | Admin |

---

## 28. Standardized Error Handling [v2.0]

### 28.1 API Error Format

All errors return:
```json
{
  "error": {
    "code": "CONFLICT",
    "message": "Slot no longer available. Please choose another time.",
    "trace_id": "abc-123-xyz",
    "field_errors": [
      { "field": "scheduled_at", "message": "This slot is already booked" }
    ]
  }
}
```

`field_errors` is present only for `VALIDATION_ERROR` responses.

### 28.2 Trace / Correlation IDs

- Every request assigned a `trace_id` (UUID v4) at the API gateway or middleware layer
- `trace_id` included in all error responses and all structured log entries
- Sentry errors tagged with `trace_id` for cross-system correlation

### 28.3 User-Facing Error Text Strategy

- Technical errors (500): "Something went wrong. Please try again or contact support." + trace_id shown
- Business rule violations: specific, actionable copy (e.g. "This slot is no longer available")
- Auth errors: generic ("Invalid email or password") — never reveal which field failed
- All user-facing copy reviewed for language before launch (see Section 33)

---

## 29. Growth Metrics Definitions [v2.0]

### 29.1 Funnel Definitions

| Metric | Formula |
|---|---|
| Acquisition | Unique users who completed email verification |
| Activation | Users who completed their first booking (reached `completed` status) |
| D30 Retention | Users active (made a booking) in days 1-30 after activation |
| D60 Retention | Users active in days 31-60 after activation |
| Booking Conversion Rate | bookings_created / provider_profile_views |
| Quote Conversion Rate | quote_requests_approved / quote_requests_submitted |
| Pickup Utilization | pickup_bookings / total_bookings |

### 29.2 Single Source of Truth for KPIs

- All KPIs calculated from `Bookings` table with `status = completed` as source of truth for completed bookings
- Revenue KPIs calculated from `PaymentEvents` table (not Bookings) to ensure payment confirmation
- Growth metrics calculated from `Users.created_at` for acquisition, first `Bookings.created_at` per user for activation
- KPI dashboards pull from a dedicated read replica, not the primary DB

---

## 30. Launch-City Operations Assumptions [v2.0]

### 30.1 Supply Targets (Per City)

| Metric | Target at Launch |
|---|---|
| Onboarded verified providers | 25-30 per city |
| Average services per provider | 8-10 |
| Providers with pickup option | >= 50% |
| Drivers per pickup-capable provider | 1-2 |

### 30.2 Driver Coverage Assumptions

- Pickup radius: max 15 km from garage (configurable per provider, stored in `ServiceProviders.pickup_radius_km`)
- No real-time GPS in v1.0 — driver updates status manually
- Customer informed at booking that pickup is subject to driver availability in their area

**Additional field required:** `ServiceProviders.pickup_radius_km (int, nullable, default null = no pickup)`

### 30.3 Demand Spike Contingency

| Scenario | Response |
|---|---|
| Provider overbooked | Slots auto-block, customer sees no availability |
| Provider suspends mid-day | Existing confirmed bookings honored, new bookings blocked |
| Payment gateway downtime | Show maintenance message, no bookings accepted until restored |
| Background job backlog | Monitor via Celery dashboard, manual trigger available from admin panel |

---

## 31. MVP Scope Lock [v2.0]

| Feature | Scope |
|---|---|
| Customer Aadhaar KYC via DigiLocker (Surepass) | Must-have v1 |
| Vehicle RC verification via DigiLocker (Surepass) | Must-have v1 |
| Aadhaar–RC name matching | Must-have v1 |
| Customer registration, login, vehicles | Must-have v1 |
| Provider search and discovery | Must-have v1 |
| Standard booking flow + payment | Must-have v1 |
| Custom quote request flow | Must-have v1 |
| Pickup and drop-off + driver portal | Must-have v1 |
| Real-time status tracking | Must-have v1 |
| Mid-repair updated quote | Must-have v1 |
| Provider and driver reviews | Must-have v1 |
| Admin portal (full) | Must-have v1 |
| Monthly platform invoicing | Must-have v1 |
| Dispute management | Must-have v1 |
| In-app notifications | Must-have v1 |
| Email notifications (key events) | Must-have v1 |
| Cancellation and refund flows | Must-have v1 |
| Provider verification / KYC | Must-have v1 |
| Search ranking | Must-have v1 |
| RBAC | Must-have v1 |
| Background jobs (expiry, invoicing, suspension) | Must-have v1 |
| Analytics dashboard (admin) | Should-have |
| Performance scorecard (admin) | Should-have |
| Review moderation tools | Should-have |
| Reconciliation alerts | Should-have |
| Live GPS driver tracking | Post-launch |
| Mobile apps (iOS/Android) | Post-launch |
| In-app chat | Post-launch |
| Fleet management | Post-launch |
| Multi-language/currency | Post-launch |
| Subscription plans | Post-launch |

---

## 32. Definition of Done Per Module [v2.0]

A module is considered done when ALL of the following are true:

| Criterion | Definition |
|---|---|
| UI complete | All screens implemented, loading/empty/error states handled, responsive |
| API complete | All endpoints implemented, RBAC enforced, error codes correct |
| Migration complete | Alembic migration written, tested on staging, rollback tested |
| Tests complete | Unit tests for business logic, integration tests for API endpoints, E2E for critical flows |
| Logs/events complete | All mandatory business events logged (Section 27) |
| Error states complete | All edge cases from PRD handled with correct HTTP codes and messages |
| Accessibility | WCAG 2.1 AA checks passed for all new screens |
| Docs | API endpoints documented in Swagger (auto via FastAPI) |

---

## 33. UI State Completeness Checklist [v2.0]

Every critical screen must handle:

| State | Requirement |
|---|---|
| Loading | Skeleton loader or spinner shown, interactive elements disabled |
| Empty | Contextual empty state with action (e.g. "No bookings yet. Book your first service.") |
| Error (network) | "Something went wrong. Try again." with retry button |
| Error (business rule) | Specific message from API error response |
| Partial failure | If part of a page fails (e.g. reviews fail to load), rest of page shown with error section |
| Success | Confirmation state with next action CTA |
| Optimistic update | Show change immediately, revert on API failure |

**Screens requiring all states:** Booking list, Booking detail, Provider search results, Provider profile, Payment flow, Custom quote flow, Updated quote prompt, Driver task list.

---

## 34. Accessibility Acceptance Criteria [v2.0]

| Criterion | Requirement |
|---|---|
| Color contrast | All text minimum 4.5:1 contrast ratio (WCAG AA) |
| Keyboard navigation | All interactive elements reachable and operable via keyboard (Tab, Enter, Space) |
| Focus states | Visible focus ring on all interactive elements |
| Screen reader labels | All buttons, inputs, icons have ARIA labels or visible text |
| Form validation | Errors announced via `aria-live` regions |
| Images | All informational images have `alt` text; decorative images have `alt=""` |
| Modals | Focus trapped inside modal when open, returned to trigger on close |
| Status updates | Dynamic content changes announced via `aria-live="polite"` |

---

## 35. Copy and Content Standardization [v2.0]

### 35.1 Key Notification Copy

| Event | In-App Title | In-App Body |
|---|---|---|
| Booking confirmed | "Booking Confirmed" | "Your booking with {provider_name} on {date} at {time} is confirmed. Booking ID: {id}" |
| Provider accepted | "Booking Accepted" | "{provider_name} has accepted your booking for {service_name}." |
| Provider rejected | "Booking Not Accepted" | "{provider_name} could not accept your booking. Your Booking Fee has been refunded." |
| Vehicle ready | "Your Vehicle is Ready" | "Your {vehicle_make} {vehicle_model} is ready for pickup at {provider_name}. Please pay Rs {amount} to complete." |
| Updated quote received | "Additional Issue Found" | "{provider_name} found an issue with your vehicle. Review their updated quote before work continues." |
| Updated quote expired | "Quote Expired" | "The updated quote from {provider_name} has expired. Work will continue on the original scope." |
| Booking cancelled | "Booking Cancelled" | "Your booking #{id} has been cancelled. {refund_message}" |
| Invoice ready | "Invoice Available" | "Your invoice for booking #{id} is ready. Download it from your booking history." |

### 35.3 KYC Screen Copy

| Screen / Event | Copy |
|---|---|
| KYC gate screen (first login) | "Verify your identity to get started. We use Aadhaar via DigiLocker to keep Torqe safe and trusted." |
| KYC in progress | "Opening DigiLocker... Please complete verification in the DigiLocker window." |
| KYC success | "Identity verified! You're all set to add your vehicle and book services." |
| KYC failed (retry) | "Verification could not be completed. Please try again." |
| KYC — Aadhaar duplicate | "This Aadhaar is already linked to another account. Please contact support if this is an error." |
| Vehicle add — RC not found | "This vehicle's RC could not be found in DigiLocker. Only vehicles with a digital RC can be added." |
| Vehicle add — name mismatch | "The registered owner of this vehicle doesn't match your verified identity. You can only add vehicles registered in your name." |
| Vehicle add — RC expired | "This vehicle's RC is expired or suspended and cannot be added." |
| Vehicle add — duplicate | "This vehicle is already registered on another account. Contact support if this is incorrect." |

| Warning | Copy |
|---|---|
| Cancel within 2 hours | "Cancelling now will forfeit your Booking Fee of Rs {amount}. This cannot be undone." |
| Slot no longer available | "This time slot was just taken. Please choose another available slot." |
| Updated quote approval | "Approving this quote will add Rs {extra_cost} to your final bill, bringing the total repair cost to Rs {new_total}." |
| Account suspended (provider) | "Your account has been suspended due to an outstanding invoice. Please contact support to resolve." |

---

## 36. Testing Strategy [v2.0]

### 36.1 Scope

| Layer | Coverage |
|---|---|
| Unit tests | Business logic: slot availability, slab calculation, status transition validation, refund eligibility, ranking score |
| Integration tests | All API endpoints: happy path + key error paths, auth/RBAC enforcement |
| E2E tests | Critical flows (see 36.2) |

### 36.2 Mandatory E2E Scenarios

1. Customer registration → email verification → **Aadhaar KYC via DigiLocker → verified** → add vehicle via RC → RC name matches Aadhaar name → vehicle added
2. Customer registration → first login → **attempt to browse without completing KYC → blocked**
3. Customer attempts to add vehicle with RC where owner name does not match Aadhaar → **hard block**
4. Customer attempts to add vehicle with RC not found in DigiLocker → **hard block**
5. Same Aadhaar used on second account → **hard block with error message**
6. Customer registration → email verification → standard booking flow through completion
7. Custom quote request → provider responds → customer approves → booking flow through completion
3. Mid-repair updated quote → customer approves → invoice reflects update
4. Mid-repair updated quote → 24-hr expiry → original scope completed
5. Customer cancels > 2 hrs → full refund
6. Customer cancels < 2 hrs → Booking Fee forfeited
7. Provider rejects pending → refund
8. Provider timeout (24 hrs) → auto-cancel → refund
9. Pickup booking: full driver task flow from assigned → returned_to_customer
10. Monthly invoice generation → auto-suspension on day 8 → admin settles → reinstatement
11. Admin overrides booking status → logged to AdminLogs

### 36.3 Seed Data and Test Accounts

| Role | Account |
|---|---|
| Customer | customer@test.torqe.in |
| Provider Owner | provider-owner@test.torqe.in |
| Pricing Manager | pricing@test.torqe.in |
| Operations Manager | ops@test.torqe.in |
| Driver | driver@test.torqe.in |
| Admin | admin@test.torqe.in |

Seed data includes: 2 providers (Bengaluru), 5 services each, 3 categories, 10 bookings in various statuses.

---

## 37. Analytics Event Spec [v2.0]

| Event Name | Trigger Point | Key Properties | Owner |
|---|---|---|---|
| `page_viewed` | Any page load | `page_name`, `user_role`, `session_id` | Frontend |
| `search_performed` | Provider search | `query`, `filters`, `result_count`, `city` | Frontend |
| `provider_profile_viewed` | Provider profile open | `provider_id`, `source` (search/direct) | Frontend |
| `booking_started` | Checkout initiated | `provider_id`, `service_id`, `delivery_mode` | Frontend |
| `booking_fee_paid` | Payment success | `booking_id`, `amount`, `payment_method` | Backend |
| `booking_cancelled` | Cancellation confirmed | `booking_id`, `actor`, `refund_amount`, `time_before_appt_hrs` | Backend |
| `quote_request_submitted` | Quote submitted | `provider_id`, `vehicle_type`, `has_photos` | Backend |
| `quote_approved` | Customer approves quote | `quote_request_id`, `quoted_price` | Backend |
| `review_submitted` | Review posted | `booking_id`, `reviewee_type`, `rating` | Backend |
| `updated_quote_sent` | Mid-repair quote sent | `booking_id`, `extra_cost` | Backend |
| `updated_quote_approved` | Customer approves | `booking_id`, `extra_cost` | Backend |

**Data quality checks:** Events validated at ingestion — missing required properties drop the event and alert engineering.

---

## 38. Operational Runbook [v2.0]

### 38.1 Stuck Booking Status

**Symptom:** Booking in `in_progress` for > 48 hours with no status update.
**Action:**
1. Admin locates booking in oversight panel
2. Contacts provider via admin messaging
3. If no response in 2 hours: admin manually overrides status to `ready` or `cancelled`
4. All actions logged to AdminLogs

### 38.2 Payment Mismatch

**Symptom:** Booking marked `paid` but no Razorpay settlement found in reconciliation.
**Action:**
1. Check `PaymentEvents` table for gateway_event_id
2. Pull Razorpay dashboard for the booking's order ID
3. If charge exists on gateway but not in DB: manually insert PaymentEvent, mark booking paid, log to AdminLogs
4. If no charge on gateway: mark booking payment as `failed`, notify customer to retry

### 38.3 Driver No-Show

**Symptom:** Driver assigned but task stuck in `assigned` or `en_route_to_customer` for > 2 hours past pickup time.
**Action:**
1. Operations Manager reassigns a different driver
2. If no driver available: Operations Manager contacts customer to self drop-off or reschedule
3. If rescheduled: admin creates new booking or adjusts scheduled_at (logged)

### 38.5 Customer KYC Failure (Surepass API Down)

**Symptom:** Multiple customers reporting KYC screen stuck or error on Aadhaar verification.
**Action:**
1. Check Surepass status page and Sentry for API error rate
2. If Surepass is down: enable `ff_kyc_maintenance_mode` feature flag — shows customers "KYC verification is temporarily unavailable. Please try again in a few hours."
3. Customers cannot complete KYC during downtime but existing verified customers are unaffected
4. Once Surepass is restored: disable flag, customers can retry
5. Log incident to AdminLogs

**Symptom:** Provider disputes the booking count on their monthly invoice.
**Action:**
1. Admin pulls booking list for provider for that billing month (filter: completed + provider_id + month/year)
2. Cross-checks with provider's records
3. If mismatch found: admin adjusts invoice amount manually and notes reason in AdminLogs
4. If no mismatch: admin shares booking list with provider as evidence

---

## 39. Environments and Release Process [v2.0]

### 39.1 Environment Parity

| Environment | Purpose | Database | External Services |
|---|---|---|---|
| Development (local) | Feature development | Local PostgreSQL | Razorpay sandbox, email sandbox |
| Staging | QA and integration testing | Cloud PostgreSQL (isolated) | Razorpay sandbox, email sandbox |
| Production | Live | Cloud PostgreSQL (primary + replica) | Razorpay live, email live |

### 39.2 Migration Rules

- All schema changes via Alembic migrations
- Migrations must be tested on staging before production
- Backward-compatible migrations preferred (add column with default before removing old column)
- Rollback plan documented for every migration

### 39.3 Feature Flag Strategy

Risky workflows gated behind feature flags (stored in PlatformConfig):
- `ff_pickup_enabled` — Enable/disable pickup option globally
- `ff_custom_quotes_enabled` — Enable/disable custom quote flow
- `ff_updated_quotes_enabled` — Enable/disable mid-repair updated quotes
- `ff_online_payment_enabled` — Enable/disable online payment (fallback to at-garage only)
- `ff_kyc_maintenance_mode` — Show KYC maintenance message when Surepass is down

Feature flags allow instant rollback without a code deploy.

---

## 40. Out of Scope (v1.0)

- Mobile apps (iOS / Android)
- Live GPS tracking of drivers
- In-app chat/messaging
- Multi-vehicle fleet management for commercial operators
- Subscription or membership plans
- Car wash, tyre service, roadside assistance
- Third-party insurance integrations
- Multi-language and multi-currency support

---

## 41. Monetization Model

### 41.1 Revenue Streams

| Stream | Charged To | When |
|---|---|---|
| Booking Fee | Customer | Online at booking confirmation |
| Monthly Platform Fee | Service Provider | Invoiced on 1st of each month |

### 41.2 Booking Fee
- Fixed amount, configurable via PlatformConfig (`booking_fee`)
- Shown as "Booking Fee" in UI, separate from repair cost
- Non-refundable if cancelled < 2 hrs (forfeited to Torqe)
- Full refund if cancelled > 2 hrs, or provider rejects, or system auto-cancels

### 41.3 Monthly Platform Fee
- Provider receives 100% of repair cost directly from customer
- Torqe invoices provider based on booking volume slab per signed contract
- Slab stored in `ProviderSlabs` table, editable by admin

**Example slab:**

| Bookings | Fee |
|---|---|
| 0-10 | Rs 0 |
| 11-50 | Rs X |
| 51-100 | Rs Y |
| 100+ | Rs Z |

### 41.4 Non-Payment Policy
- Invoice due 7 days after generation (1st of month)
- Auto-suspended day 8 if unpaid
- Admin can extend grace period
- Reinstated once admin marks settled

### 41.5 Payment Flow Per Booking

| Stage | What Happens |
|---|---|
| Booking confirmed | Customer pays Booking Fee (Razorpay) |
| Status = ready | Customer pays repair cost (online or at garage) |
| Cancellation > 2 hrs | Booking Fee refunded |
| Cancellation < 2 hrs | Booking Fee forfeited |
| End of month | Torqe invoices provider based on slab |

---

## 42. Open Questions (Resolved and Unresolved)

- [x] Driver management model — Resolved: provider-managed
- [x] Commission model — Resolved: Booking Fee + Monthly Platform Fee
- [x] Pricing control — Resolved: provider sets fixed prices
- [x] Cancellation policy — Resolved: see Section 13
- [x] Custom service requests — Resolved: supported (Section 6.2.5)
- [x] Provider cancellation (post-confirm) — Resolved: admin approval + 3-strike rule
- [x] Backend tech stack — Resolved: Python + FastAPI
- [x] Notification type — Resolved: in-app + email (event-specific)
- [x] Driver review system — Resolved: customer rates driver post-completion, public profile
- [x] Mid-repair quote update — Resolved: 24-hr window, auto-reject on expiry, max 2 per booking (OD-6)
- [x] Customer KYC — when is it mandatory? **Resolved:** Immediately after first login, before any platform access (OD-7)
- [x] Customer KYC — RC not linked to Aadhaar? **Resolved:** Hard block, vehicle cannot be added (OD-8)
- [x] Customer KYC — one Aadhaar per account? **Resolved:** Yes, unique constraint (OD-9)
- [x] Customer KYC API provider? **Resolved:** Surepass — DigiLocker Aadhaar + RC fetch APIs (OD-10)
- [ ] Multi-language / currency — Out of scope for v1.0, revisit Phase 2
- [ ] OD-1: Slot duration unit — Recommended default: variable per service
- [ ] OD-2: Payment gateway — Recommended: Razorpay
- [ ] OD-3: Cancellation fee amount — Recommended: 100% Booking Fee forfeited
- [ ] OD-4: KYC documents — Recommended: GST cert + address proof + Aadhaar
- [ ] OD-5: Timezone — Recommended: IST only for v1.0
- [ ] OD-6: Max updated quotes — Recommended: 2 per booking

---

## 43. AI Features — Overview [v1.1 + v1.2]

Torqe's AI layer is what separates it from booking-only competitors (GoMechanic, Pitstop, myTVS, ReadyAssist). Indian marketplaces compete on garage supply and price; none offer a personalized vehicle-maintenance intelligence layer. The AI layer is delivered in two waves:

| Wave | Status | Contents |
|---|---|---|
| v1.1 | Built (MOD-022, MOD-023A/B) | AI Search; reactive vehicle chatbot; document scraping pipeline + admin approval |
| v1.2 | Planned (this update) | Proactive Maintenance Companion; vehicle usage tracking; conversational WhatsApp buddy agent; tiered-trust knowledge sourcing; independent expert curation |

### 43.1 The Core Mission — Customer Advocacy

Torqe's AI exists to **save customers money and protect them from unnecessary servicing.** Service centers and garages have a structural incentive to over-service. Torqe's maintenance intelligence tells customers what work they genuinely need — and, crucially, what they **do not** need. This anti-upsell stance is the product's primary trust differentiator.

### 43.2 Why Torqe's AI Beats a Web Search

A web search for vehicle advice returns content shaped by car manufacturers' marketing teams. Torqe answers from: (a) verified sources, (b) real hands-on reviews from owners and experts, and (c) Torqe's own booking history and service data — none of which a competitor or a search engine can reproduce.

---

## 44. AI Search [v1.1 — Built]

Natural-language provider discovery. The customer describes their need in plain language ("affordable brake repair near me"); the system parses intent, retrieves and ranks providers, and returns results. Replaces the earlier filter-based discovery UI entirely.

| Aspect | Detail |
|---|---|
| Input | Free-text natural-language query |
| Output | Ranked provider list with reasoning |
| Rate limit | 10 requests / minute / customer |
| Degradation | Falls back to keyword matching if the model is unavailable — search is mandatory and cannot hard-fail |

---

## 45. Vehicle Knowledge Chatbot [v1.1 built → v1.2 expanded]

A conversational assistant answering questions about the customer's registered vehicle(s) and about other vehicles (e.g. pre-purchase research). Answers come from a curated knowledge base, never a live web search at query time.

### 45.1 Tiered Source Trust [v1.2]

Every knowledge item carries a `source`, a `trust_tier`, and a `claim_type`. Trust is not binary — a source may be authoritative for one kind of claim and unreliable for another.

| Tier | Source | Trusted for |
|---|---|---|
| Gold | Torqe's own verified customer reviews + service history | Real-world reliability and real costs — real by construction |
| High | Independent expert curation; hands-on owner communities (e.g. Team-BHP) | Ownership experience, reliability |
| Baseline | Manufacturer service schedules / specs | Specs and official service intervals — NOT subjective claims |
| Low / flagged | Editorial / marketing-adjacent content | Treated cautiously; marketing claims labelled, never repeated as fact |

### 45.2 Mandatory Citation [v1.2]

Every chatbot answer must attribute its claims to their sources ("Based on 4 Torqe owners and Team-BHP reports..."). Citation is the mechanism that makes Torqe's answer visibly more trustworthy than a search result. Where marketing claims are surfaced, they must be explicitly labelled as marketing.

---

## 46. Proactive Maintenance Companion [v1.2]

A proactive system that tells each customer what their specific vehicle needs — and what it does not — acting as a relationship manager between Torqe and the customer.

### 46.1 The Maintenance Decision

A maintenance recommendation is a function of vehicle type, elapsed time, kilometers driven, terrain, and driving style — not time alone. Example: a manufacturer schedule may specify service every 6 months, but Torqe's aggregated data and expert review may show that, absent rough-terrain use or high mileage, 8 months is appropriate — and Torqe tells the customer they can safely wait, with the reason.

### 46.2 Maintenance Knowledge Base

Maintenance decisions run on a **deterministic rules engine**, never on live model reasoning — maintenance advice is safety-relevant and must be defensible and verifiable. The rules are built from three sources:

| Source | Role |
|---|---|
| Manufacturer service schedules | Authoritative baseline interval + scope |
| Torqe aggregated booking history | Real-world correction — actual intervals and costs across similar vehicles |
| Independent expert curation | On-ground adjustment for conditions the baseline cannot capture |

The model only *explains* the rules engine's output; it never makes the maintenance decision.

### 46.3 Delivery

Proactive insights are precomputed on a schedule (background jobs), per vehicle, and surfaced to the customer — never computed live per request.

---

## 47. Vehicle Usage Tracking [v1.2]

The Maintenance Companion requires data on how each vehicle is actually used.

| Source | Detail | Status |
|---|---|---|
| Odometer at service | Garage records the odometer reading at each booking — ground-truth distance | v1.2 pilot |
| Self-reported driving profile | Customer states terrain + monthly distance (minimal) at vehicle registration; a richer profile is gathered via the monthly buddy check-in | v1.2 pilot |
| OBD telematics | Hardware dongle streaming real usage automatically | Post-pilot — flagged as a future moat |

Self-reported data is continuously calibrated against real odometer readings captured at each service visit.

---

## 48. Conversational "Buddy" Check-in Agent [v1.2]

A monthly conversational check-in that gathers the richer driving profile through a friendly conversation rather than a form — customers do not engage with forms.

| Aspect | Detail |
|---|---|
| Persona | Warm, casual "car buddy" tone |
| Structure | Bounded and goal-driven — a fixed checklist of fields to gather and a limited turn budget; concludes warmly when complete |
| Channel | WhatsApp (see Section 49) |
| Purpose | Capture terrain, distance, trip pattern, use type; surface any vehicle problems the customer mentions in conversation |

---

## 49. WhatsApp Channel [v1.2]

WhatsApp is added as a customer communication channel for the pilot, primarily for the buddy check-in.

| Aspect | Detail |
|---|---|
| Integration | Meta WhatsApp Cloud API (direct, no BSP) |
| 24-hour window | Business-initiated messages outside a 24-hour window must use pre-approved templates; free-form conversation is allowed only within 24 hours of the customer's last message |
| Monthly check-in | The opener is a pre-approved template; the buddy conversation runs free-form once the customer replies |
| Onboarding | Requires Meta business verification and template approval — calendar lead time; begin early |

Email remains the channel for transactional notifications. SMS is post-pilot (requires DLT registration).

---

## 50. Expert Curation [v1.2]

### 50.1 Who the Experts Are

Maintenance rules are owned by **independent automotive experts with no financial stake in servicing volume.** Garages on the platform may submit on-ground observations, but they do not set maintenance rules — the anti-upsell mission requires that the people deciding what service is necessary have no incentive toward "more."

### 50.2 Expert Role

A new "Expert" role is added, operating through a dedicated section within the existing Admin portal (no separate portal). Experts:
- Curate and adjust the maintenance rules knowledge base
- Approve or correct scraped knowledge content (see 50.3)

### 50.3 Knowledge Ingestion Gate

Scraped external content is filtered before becoming a usable source: a model pre-classifies each item (flagging marketing/sponsored copy, classifying claim type, proposing a trust tier), and an expert/admin confirms or corrects via the existing scrape approval queue. Torqe's own customer reviews bypass this gate — they are real by construction.

---

## 51. AI System Architecture (Product Overview) [v1.2]

Binding technical contracts live in SPECS.md; this section is the product-level overview.

### 51.1 Multi-Agent Topology

Torqe's AI is a **routed system of specialist agents** — not a swarm of collaborating agents. A lightweight orchestrator (the relationship-manager layer) routes each interaction to exactly one specialist: AI Search, the maintenance chatbot, or the buddy agent. Agents do not converse with one another.

### 51.2 Unified Customer Context

Every customer has a single unified context store holding **structured facts** (not raw transcripts) — vehicles, service history, usage profile, preferences, recent interaction summaries. All agents, on every channel, read and write the same context, so the system behaves as one consistent relationship manager. Context assembly is deterministic; a scheduled summarizer distills conversations into structured facts off the request path.

### 51.3 Cost Model

The AI layer is designed for low per-interaction cost:
- **Tiered model routing** — inexpensive models for conversational/classification work; a capable model only for genuinely complex reasoning
- **Precomputed proactive insights** — computed in scheduled batches, not live
- **Caching** — common answers and shared context are cached
- The maintenance **rules engine is deterministic** and uses no model calls

---

## 52. AI Features — Scope [v1.2]

| Feature | Scope |
|---|---|
| AI Search | Built (v1.1) — hardened for pilot |
| Vehicle knowledge chatbot + tiered-trust sourcing + citation | Pilot |
| Proactive Maintenance Companion + rules engine | Pilot |
| Maintenance knowledge base (manufacturer + Torqe data + expert) | Pilot |
| Vehicle usage tracking (odometer + self-report) | Pilot |
| Conversational buddy check-in agent | Pilot |
| WhatsApp channel (Meta Cloud API) | Pilot |
| Independent expert role + curation | Pilot |
| Email notifications | Pilot |
| OBD telematics usage capture | Post-pilot |
| SMS notifications | Post-pilot (DLT) |

---

*This PRD is implementation-ready. Sections added in v2.0 are marked [v2.0]; AI-layer sections added in v2.1 are marked [v1.1] / [v1.2]. All v1.0 and v2.0 product decisions are preserved unchanged.*
