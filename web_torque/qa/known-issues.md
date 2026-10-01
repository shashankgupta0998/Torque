# Known issues (baseline — agent must re-find these, not file them as new)
- KI-1 (#57) Customer dashboard: GET /api/v1/bookings → 405 (frontend should call /customers/me/bookings). frontend/src/services/bookings.ts:118
- KI-2 (#59) Customer dashboard: GET /api/v1/reviews/me → 404 (endpoint does not exist). frontend/src/services/reviews.ts:58
