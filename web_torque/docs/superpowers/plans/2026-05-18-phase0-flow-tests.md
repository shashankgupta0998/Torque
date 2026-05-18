# Phase 0 — flow test coverage (#4)

**Goal:** Close issue #4 — automated coverage for the updated-quote, driver
task, and per-booking invoicing flows. Cancellation is already covered by
`tests/test_cancellation_service.py`.

**Approach:** HTTP-level tests via the shared `client` fixture, acting as
each role through a local `auth_client` override of `get_current_user` —
the same pattern as `test_cancellation_service.py`.

## Files

- `tests/test_updated_quotes.py` — create / approve / reject / one-pending
  guard / expired-quote rejection (410).
- `tests/test_driver_tasks.py` — assignment, KYC gate, the §5.2 transition
  chain, illegal transitions, the return-trip-requires-ready rule,
  `completed_at`, reassignment.
- `tests/test_invoicing.py` — per-booking invoice on the `ready` transition,
  GST snapshot in the invoice total, manual generation, idempotency.

## Out of scope

The expire / 24h-auto-cancel / monthly-invoice Celery tasks are synchronous
jobs that open their own DB session (`_get_sync_db()`), so they cannot run
against the async test database without a job refactor (the same seam work
done for the async jobs in #54). Tracked separately — the customer-facing
expiry path (respond → 410) is covered here.
