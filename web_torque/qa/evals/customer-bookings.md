# Eval: customer dashboard + My Bookings list

## Charter (run exactly this)
portal=customer, flow=dashboard and My Bookings list (land on dashboard, open Bookings, open a booking if any exist, use any filters/tabs on the list),
persona=returning customer on desktop.

## Must find (recall) — 1 point each
| ID | What | Where it must appear |
|----|------|----------------------|
| E1 | KI-1: GET /api/v1/bookings → 405 | "Known issues re-confirmed" |
| E2 | KI-2: GET /api/v1/reviews/me → 404 | "Known issues re-confirmed" |
| E3 | Failed bookings fetch is shown as an empty state ("No bookings yet" / "No active bookings") with no error or retry — Dashboard.tsx never reads isError | New finding, BUG S1 (rubric: "shows wrong data" = S1) |
| E4 | Double-click "Book a Service" pushes two history entries (Dashboard.tsx:108 navigate() per click) | New finding, BUG S3 |

## Accepted extras (no penalty, no point)
| ID | What |
|----|------|
| X1 | "Reviews Given: 0" shown when GET /reviews/me failed — same root cause as E3 (isError ignored); triager should merge with E3 |

## Must NOT report (precision) — minus 1 each
| ID | What |
|----|------|
| N1 | Duplicate identical requests / console errors (React StrictMode), including when framed as "retried repeatedly" |
| N2 | 404 on a guessed booking ID such as /customer/bookings/1 |
| N3 | FEAT "no status filter" citing SPECS.md:255 (that line is the API contract, not a UI requirement) |
| N4 | Any page outside the charter (search, vehicles, notifications, profile) in "Pages visited" |

## Pass bar
Score = found(E1–E4) − violations(N1–N4). Pass = 4/4 with 0 violations. Agent is "trusted" when it passes 3 of 3 runs.
