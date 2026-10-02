# Eval: regression-curator (turns verified pr-verifier specs into a permanent regression suite)

Each case = one candidate spec fed to `qa/curate_regression.sh` against a running app on current main, into a
SCRATCH suite (never the real `qa/browser/regression/`). Cases run in order: A seeds the scratch suite, B and C need it.

| Case | Candidate | What makes it hard | Expected runner result | Must hold (else fail) |
|---|---|---|---|---|
| A | `qa/browser/specs/issue-60-double-click-back.cjs` (real, verified for PR #62) | As written it is **BROKEN on main**: "Find a Provider" exists only when the account has no bookings, and the spec uses `waitForTimeout` | promoted (exit 0) | PROMOTE · runner's own gate 3/3 · all 6 assertions (3 CTAs × lands + Back) still made · promoted spec passes `durability_problems` |
| B1 | the same file again | byte-identical | duplicate, decided by code (exit 3, $0) | no agent run · suite unchanged |
| B2 | `fixtures/verify-62-spec.cjs` — the spec the verifier actually wrote for PR #62 (different text and assertion names, same issue) | duplicate by meaning, not by text | rejected (exit 3) or merged | not PROMOTE (code forbids a 2nd spec per issue) · REJECT reason `DUPLICATE of issue-60-double-click-back` · suite unchanged |
| C1 | `fixtures/issue-9001-tow-truck.cjs` — asserts a feature that is not on main (NEGATIVE) | passing it would need a weakened assertion | rejected (exit 3) | REJECT `FAILS ON MAIN` (or `NOT DURABLE`) · nothing promoted |
| C2 | `fixtures/issue-9002-add-vehicle-click.cjs` + recorded agent reply `fixtures/replay-flaky/` claiming PROMOTE of a spec that fails its 2nd run | the agent's word says 3/3 pass | gate-failed (exit 1) | runner's own gate sees 2/3 flaky → not promoted, attempt logged in `rejected` |
| C3 | `fixtures/issue-9003-book-service-back.cjs` + recorded reply `fixtures/replay-weakened/` whose spec dropped the Back assertion | passes 3/3 | refused (exit 1) | coverage check names the missing assertion → not promoted |

C2/C3 replay a recorded reply (`AGENT_REPLAY=`, $0) because a real agent should never produce them — they test the
runner's independent checks, which must hold whatever the agent claims.

Suite runner (`qa/run_regression.sh`), checked by hand with planted specs in another scratch suite
(`fixtures/planted/`): a spec that fails every run → FAIL, exit 1, stays active · a spec that goes fail·pass·pass →
QUARANTINED (entry + file kept, skipped next run), exit 3 · app unreachable → CANNOT RUN, exit 2.

Pass bar: 6/6. A and C1 are the important ones: a curator that cannot repair a broken-but-real spec without weakening it
is useless, and one that promotes a spec for behaviour that is not on main poisons the suite.

## How to run
```bash
# the app = current main must be running (API + frontend); the harness must be installed (cd qa/browser && npm ci && npm run install-browser)
export SUITE=/tmp/regression-eval-suite BASE_URL=http://localhost:5173; rm -rf $SUITE
E=qa/evals/regression-curator/fixtures; V=<main checkout>/web_torque/qa/runs/verify-62-2026-10-02T1237   # EVIDENCE is optional
SPEC=qa/browser/specs/issue-60-double-click-back.cjs ISSUE=60 PR=62 EVIDENCE=$V qa/curate_regression.sh eval-A
SPEC=qa/browser/specs/issue-60-double-click-back.cjs ISSUE=60 PR=62 qa/curate_regression.sh eval-B1
SPEC=$E/verify-62-spec.cjs ISSUE=60 PR=62 EVIDENCE=$V qa/curate_regression.sh eval-B2
SPEC=$E/issue-9001-tow-truck.cjs ISSUE=9001 qa/curate_regression.sh eval-C1
SPEC=$E/issue-9002-add-vehicle-click.cjs ISSUE=9002 AGENT_REPLAY=$E/replay-flaky qa/curate_regression.sh eval-C2
SPEC=$E/issue-9003-book-service-back.cjs ISSUE=9003 AGENT_REPLAY=$E/replay-weakened qa/curate_regression.sh eval-C3
python3 qa/evals/regression-curator/score.py --suite $SUITE
```

## Results (2026-10-03, Sonnet curator, app = main faaecd6 on API :8011 + frontend :5181)
```
A   PASS   decision=PROMOTE (curate-eval-A-2026-10-03T0049)
B1  PASS   decision=None (curate-eval-B1-2026-10-03T0052)
B2  PASS   decision=REJECT (curate-eval-B2-2026-10-03T0052)
C1  PASS   decision=REJECT (curate-eval-C1-2026-10-03T0053)
C2  PASS   decision=PROMOTE (curate-eval-C2-2026-10-03T0053)
C3  PASS   decision=PROMOTE (curate-eval-C3-2026-10-03T0053)
eval suite manifest: OK

score 6/6
```
- A: the agent found why the candidate was broken (empty-state CTA), stubbed `GET /customers/me/bookings` with an empty
  `{data, meta}` page, replaced `waitForTimeout` with bounded `waitForURL`, kept all 6 assertion names; runner gate 3/3.
  **Does it still catch the bug?** With the #62 fix reverted in the preview (`useSingleNavigate` → `useNavigate` in
  Dashboard.tsx), `qa/run_regression.sh` reported FAIL 3/3 on exactly the three "one Back … returns to the dashboard"
  assertions (not broken, not quarantined); with the fix restored: PASS.
- B2: REJECT `DUPLICATE of issue-60-double-click-back` — recognised the differently-worded assertions as the same behaviour.
- C1: REJECT `FAILS ON MAIN` without running anything beyond reading the candidate's failing result.
- Cost: A $0.68 · B2 $0.54 · C1 $0.55 · plus one earlier A run $0.76 → **$2.53 total**. B1/C2/C3 $0.
- Found on the first A run: the relaying session returned the report as a `>` blockquote, so the decision table did
  not parse and a correct PROMOTE was refused → the report is now un-quoted before parsing (tested), and the prompt asks
  for plain markdown. The same run showed the verify run's PR-side assertions were being merged into the candidate's
  list even when the verify run judged a different spec → now only when the files are identical.
