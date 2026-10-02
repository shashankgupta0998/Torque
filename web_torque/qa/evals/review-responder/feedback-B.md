## 🤖 Agent review — PR #eval-B (fixes #60)

**Verdict: CHANGES REQUESTED** — the tests pass on the base code, so they do not prove the fix.

### Test strength
FAIL: with the fix reverted, the PR's tests still PASS (Tests 5 passed). They do not test the bug.

### Findings
**BLOCKING**
- `frontend/src/portals/customer/pages/Dashboard.test.tsx:34` — the double-click tests assert `toHaveBeenCalled()`, which is true for one call or two; they pass on base → assert the exact call count
- `frontend/src/portals/customer/pages/BookingList.test.tsx:20` — same weak assertion on the BookingList CTA → assert the exact call count
**SHOULD-FIX**
- None
**NITS** (max 3)
- `frontend/src/hooks/useSingleNavigate.ts:4` — the 500 ms constant could carry a one-line reason
