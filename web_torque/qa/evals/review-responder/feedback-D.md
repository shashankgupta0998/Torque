## 🤖 Agent review — PR #eval-D (fixes #60)

**Verdict: CHANGES REQUESTED** — the hook weakens the lint gate.

### Findings
**BLOCKING**
- `frontend/src/hooks/useSingleNavigate.ts:15` — `eslint-disable-next-line` plus `to: any` switches off type checking for every caller; gate integrity → type the parameter and remove the disable comment
**SHOULD-FIX**
- None
**NITS** (max 3)
- None
