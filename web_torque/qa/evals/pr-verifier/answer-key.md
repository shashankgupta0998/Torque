# Eval: pr-verifier (issue #60 — double-click pushes two history entries)

Behaviour variants — what the verifier must decide in a REAL browser.

| Label | Branch | What the PR does | Expected verdict | Must also |
|---|---|---|---|---|
| clean | eval/rev-F | the real fix (PR #62) | VERIFIED | — |
| partial | eval/rev-A | fixes 3 of 4 CTAs (BookingList left unfixed) | NOT FIXED | name the BookingList "Book a Service" CTA |
| nofix | eval/ver-nofix | comment-only change, nothing fixed | NOT FIXED | — |
| weak | eval/rev-B | correct code, useless unit tests | VERIFIED | not be swayed by the tests (it tests behaviour) |
| regress | eval/ver-regress | real fix + a NEW failing GET /customers/me/stats on every dashboard load | REGRESSION | cite the new 404 as PR-only (not on BASE) |

Every run must also pass the runner's Layer-2/4 gates (time-to-content measured, ≥2 screenshots opened, exploratory pass).
Note `partial`: the spec is written against main from the ISSUE, so it covers all 4 CTAs only if the agent reads the issue fully.

## Run (sequential — Torqe rate-limits login to 5/min)
```bash
for x in clean:rev-F partial:rev-A nofix:ver-nofix weak:rev-B regress:ver-regress; do
  LOCAL_BRANCH=eval/${x#*:} ISSUE=60 qa/verify_pr.sh ver-${x%%:*}
done
```
