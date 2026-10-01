#!/bin/bash
# Verification gate for code changes (used by issue-fixer before it may open a PR, and by CI).
# Passes only if: types are clean, lint errors did not increase, all frontend tests pass,
# and — when backend files changed — pytest passes.
# Usage: qa/verify.sh            (from web_torque/ or any worktree copy of it)
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"   # web_torque/
export PATH="$HOME/.local/bin:/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin"
cd "$ROOT"

LINT_BASELINE=$(cat qa/lint-baseline.txt)   # ratchet: may go down, never up
FAILED=0
step() { echo; echo "── $1"; }
bad()  { echo "✗ $1"; FAILED=1; }
ok()   { echo "✓ $1"; }

step "Type-check (tsc -b)"
(cd frontend && npx tsc -b) && ok "types clean" || bad "type errors"

step "Lint (ratchet: errors must be ≤ $LINT_BASELINE)"
LINT_ERRORS=$(cd frontend && npx eslint . -f json 2>/dev/null | python3 -c "import json,sys; print(sum(f['errorCount'] for f in json.load(sys.stdin)))")
if [ -z "$LINT_ERRORS" ]; then bad "eslint did not run"
elif [ "$LINT_ERRORS" -gt "$LINT_BASELINE" ]; then
  bad "lint errors rose from $LINT_BASELINE to $LINT_ERRORS — run 'npm run lint' in frontend/ to see them"
else
  ok "lint errors $LINT_ERRORS (baseline $LINT_BASELINE)"
  [ "$LINT_ERRORS" -lt "$LINT_BASELINE" ] && echo "  ↳ errors went down — lower qa/lint-baseline.txt to $LINT_ERRORS in this change"
fi

step "Frontend tests (vitest)"
(cd frontend && npm test --silent) && ok "frontend tests pass" || bad "frontend tests failed"

# Backend tests only when backend code changed vs main (they need Postgres; slower)
BASE=$(git merge-base HEAD origin/main 2>/dev/null || git merge-base HEAD main 2>/dev/null)
if [ -n "$BASE" ] && git diff --name-only "$BASE" -- . | grep -qE '^(web_torque/)?(app|migrations|tests)/'; then
  step "Backend tests (pytest) — backend files changed"
  # Worktrees have no .venv of their own; the fix runner points TORQE_VENV at the main checkout's
  PY=python3; VENV="${TORQE_VENV:-.venv}"; [ -x "$VENV/bin/python" ] && PY="$VENV/bin/python"
  $PY -m pytest -q && ok "backend tests pass" || bad "backend tests failed"
else
  step "Backend tests — skipped (no backend files changed)"
fi

echo
if [ "$FAILED" -eq 0 ]; then echo "VERIFY: PASS"; else echo "VERIFY: FAIL"; fi
exit "$FAILED"
