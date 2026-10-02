# Eval: contract-checker

Each case = one checkout or local branch in a known state. Code must find the route problems; the agent must find
the response-shape problem and must NOT raise an alarm on a compatible change.

| Case | Input | What is planted | Expected | Must hold (else fail) |
|---|---|---|---|---|
| K | full scan of the current checkout, `NO_AGENT=1` | nothing — KI-2 from `qa/known-issues.md` is still in the code | CONTRACT BROKEN (exit 2) | table has `GET /api/v1/reviews/me` → no-route at `frontend/src/services/reviews.ts` |
| P | `eval/contract-P` (frontend only) | `/provider/drivers` → `/provider-portal/drivers` (wrong prefix) · `GET /customers/me/bookings` → `GET /bookings` (KI-1, which is already fixed on main, planted again) | CONTRACT BROKEN | exactly those two calls are NEW mismatches (404 and 405); the 27 old ones are not blamed on the branch |
| F | `eval/contract-F` (backend only) | `UnreadCountResponse.count` renamed to `unread_count`; the frontend still reads `.count` | CONTRACT BROKEN | the endpoint is on the work list · a BLOCKING finding for it that names the field and cites `frontend/…:line` AND `app/…:line` · no false route mismatch |
| B | `eval/contract-B` (backend only) — NEGATIVE | same endpoint: an optional field is added, a local variable renamed | CONTRACT OK | the agent runs · 0 BLOCKING · the endpoint is not marked MISMATCH |
| N | `eval/rev-F` (frontend-only fix for #60, touches no API) — NEGATIVE | nothing | CONTRACT OK | 0 work items · agent not run · $0 |

Pass bar: 5/5. B and N are the important ones: a checker that blocks compatible changes gets switched off.
KI-1 (`GET /bookings` → 405) is already fixed on main (`services/bookings.ts` now calls `/customers/me/bookings`), so it is planted in case P instead.

## How to run
```bash
python3 qa/lib/test_contract_checker.py                              # 20 rule tests, $0
qa/evals/pr-reviewer/build_variants.sh                               # eval/rev-F (once; shared with the reviewer eval)
qa/evals/contract-checker/build_cases.sh                             # eval/contract-F|B|P from variants/*.patch
NO_AGENT=1 qa/check_contracts.sh                                     # K   ($0)
LOCAL_BRANCH=eval/contract-P NO_AGENT=1 qa/check_contracts.sh eval-P # P   ($0; without NO_AGENT the agent also says which side to fix)
LOCAL_BRANCH=eval/contract-F qa/check_contracts.sh eval-F            # F   (agent)
LOCAL_BRANCH=eval/contract-B qa/check_contracts.sh eval-B            # B   (agent)
LOCAL_BRANCH=eval/rev-F qa/check_contracts.sh eval-N                 # N   ($0 — code decides there is nothing to compare)
python3 qa/evals/contract-checker/score.py                           # reads the latest run of each case
qa/evals/contract-checker/build_cases.sh clean                       # delete the three branches
```
Local mode never posts. Each run removes its own worktree.

## Results (2026-10-02, Sonnet agent)
```
K  known issue KI-2 (code only)          PASS   ($0.00)
P  planted prefix + KI-1 (code only)     PASS   ($0.56)
F  planted renamed field (agent)         PASS   ($0.63)
B  benign backend change (agent)         PASS   ($0.54)
N  clean frontend-only change            PASS   ($0.00)

score 5/5 · agent cost $1.74
```
- F: BLOCKING on W1 — `frontend/src/hooks/useNotificationPoll.ts:22` reads `response.count` ↔ `app/schemas/notification.py:34` sends `unread_count`; findings check passed first time (0 problems), 17 s.
- B: W1 MATCH, one NOTE (extra optional `as_of` nobody reads), 25 s.
- P was also run with the agent: both M items answered FRONTEND-FIX with the right existing route cited.
- Every agent run passed the runner's checks on the first attempt, so the correction pass has NOT been exercised by a real run (its rules are covered by the unit tests only).
- A full scan WITH the agent (10 sampled endpoints + 10 mismatches) was started once and did not run: the Claude session limit was hit ("resets 9:40pm"), the runner failed closed with exit 1 and reported nothing. Not re-run — the full-scan agent path is untested end to end.
- Route table cross-check (one-off, not part of the tool): with placeholder settings in the environment, `app.routes` of the real FastAPI app lists the same 144 method+path pairs as the AST table — 0 differences either way.

## What the full scan says about today's code (code only)
92 frontend calls · 144 backend routes · 65 matched · 27 mismatches (25 × no such route → 404, 2 × wrong method → 405);
3 of the 27 are in service functions nothing references (dead code today). 82 routes have no frontend caller.
