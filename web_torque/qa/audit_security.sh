#!/bin/bash
# Security audit of the Torqe API: authorization + configuration. Read-only; files nothing; never targets a non-local host.
#   qa/audit_security.sh [label]                 audit THIS checkout                         → qa/findings/<ts>-security-audit.md
#   REF=<branch|sha> qa/audit_security.sh <label>  audit another ref in a throwaway worktree  → findings stay in the run dir (SAVE=1 to also save)
#   BASE=<ref>       also flag routes whose protection got weaker than at <ref> (e.g. BASE=origin/main for a PR branch)
#   RULES=R-ADMIN,R-KYC-CUSTOMER   restrict the candidates (cheap, focused runs)
#   NO_AGENT=1       deterministic layer only (free): inventory + candidates, no model
#   PROBE=1 [PROBE_URL=http://localhost:8000]   after the agent, send read-only GETs for CONFIRMED cross-role findings as evidence
#
# Layers:  1. code (qa/lib/security_*.py, static ast — no server): route inventory with resolved Depends chains, rule + config checks → numbered candidates
#          2. security-auditor agent (trusted definition from this checkout, Read/Grep/Glob only): confirms or dismisses each candidate by reading the code path
#          3. THIS script checks the report (every candidate answered, HIGH dismissals carry evidence, every file:line exists, no secret unmasked,
#             no public-by-design route reported as unprotected) — only then is it saved as a findings file for ticket-triager
#          4. optional live probe (GET only, localhost only, ≤4 logins) adds status codes as evidence; a CONFIRMED finding the live app denies is downgraded
# Exit codes: 0 audit complete · 1 failed (no valid findings file) · 3 static layer only (NO_AGENT=1 or zero candidates)
set -uo pipefail

LABEL="${1:-main}"
MAIN="$(cd "$(dirname "$0")/.." && pwd)"                 # trusted web_torque/
REPO="$(git -C "$MAIN" rev-parse --show-toplevel)"
export PATH="$HOME/.local/bin:/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin"
unset ANTHROPIC_API_KEY
[[ "$LABEL" =~ ^[A-Za-z0-9._-]+$ ]] || { echo "label must match [A-Za-z0-9._-]+" >&2; exit 1; }
TS=$(date +%Y-%m-%dT%H%M)
RUN="$MAIN/qa/runs/security-$LABEL-$TS"; mkdir -p "$RUN"; LOG="$RUN/run.log"
WT="$REPO/.claude/worktrees/security-audit-$LABEL"
say()  { echo "[$(date +%T)] $*" | tee -a "$LOG"; }
cleanup() { [ -n "${REF:-}" ] && [ -d "$WT" ] && git -C "$REPO" worktree remove --force "$WT" >>"$LOG" 2>&1; return 0; }
fail() { say "FAILED: $*"; cleanup; exit 1; }
kv()   { grep -E "^$1=" | tail -1 | cut -d= -f2-; }

# ---- 1. What to audit: this checkout, or another ref in a detached worktree (never edited, removed at the end)
if [ -n "${REF:-}" ]; then
  cleanup
  git -C "$REPO" worktree add -q --detach "$WT" "$REF" >>"$LOG" 2>&1 || fail "worktree add failed for $REF"
  TARGET="$WT/web_torque"
else
  TARGET="$MAIN"
fi
[ -f "$TARGET/app/main.py" ] || fail "no app/main.py under $TARGET"
SHA=$(git -C "$TARGET" rev-parse --short HEAD)
say "auditing ${REF:-this checkout} at $SHA (label $LABEL)"

# ---- 2. Deterministic layer (the code under audit is only parsed, never imported or run)
BASEARG=()
if [ -n "${BASE:-}" ]; then
  mkdir -p "$RUN/base"
  git -C "$REPO" archive "$BASE" web_torque/app 2>>"$LOG" | tar -x -C "$RUN/base" 2>>"$LOG" || fail "cannot read web_torque/app at $BASE"
  python3 "$MAIN/qa/lib/security_routes.py" "$RUN/base/web_torque" "$RUN/baseline.json" >>"$LOG" 2>&1 || fail "baseline inventory failed"
  rm -rf "$RUN/base"; BASEARG=(--baseline "$RUN/baseline.json")
fi
ST=$(python3 "$MAIN/qa/lib/security_audit.py" "$TARGET" --out "$RUN" --rules "${RULES:-}" ${BASEARG[@]+"${BASEARG[@]}"} 2>>"$LOG") || fail "static audit failed (see $LOG)"
ROUTES=$(echo "$ST" | kv ROUTES); NC=$(echo "$ST" | kv CANDIDATES)
say "static: $ROUTES routes · $NC candidates (HIGH $(echo "$ST" | kv HIGH) · MEDIUM $(echo "$ST" | kv MEDIUM) · LOW $(echo "$ST" | kv LOW))${RULES:+ · rules: $RULES}${BASE:+ · baseline: $BASE}"
echo "CANDIDATES=$RUN/candidates.md"
if [ "${NO_AGENT:-0}" = "1" ] || [ "$NC" -eq 0 ]; then
  say "$([ "$NC" -eq 0 ] && echo 'no candidates — nothing for the agent to judge' || echo 'NO_AGENT=1 — static layer only')"; cleanup; exit 3
fi

# ---- 3. The agent (trusted definition; read-only tools; no Bash, no web, no .env)
python3 "$MAIN/qa/lib/agent_def.py" "$MAIN/.claude/agents/security-auditor.md" security-auditor-trusted > "$RUN/agents.json" || fail "agent def"
REPORT="$RUN/report.md"
run_agent() {  # $1 = output json · $2 = extra instructions
  (cd "$TARGET" && claude -p --model sonnet "Use the security-auditor-trusted agent (foreground) to audit the Torqe API in this directory (commit $SHA, label '$LABEL').
- Candidates to confirm or dismiss (C1…C$NC), known-gap status, public-by-design routes and the full route inventory: $RUN/candidates.md
- The code is here: app/ (routers, dependencies, services, repositories, config.py, main.py). Project rules: CLAUDE.md.
$2
Reply with the agent's final message verbatim, including the full '## 🔐 Security audit' report (every Verdicts row and every finding block)." \
    --agents "$RUN/agents.json" \
    --allowedTools "Agent" "Read" "Grep" "Glob" \
    --disallowedTools "Bash" "Edit" "Write" "NotebookEdit" "WebFetch" "WebSearch" \
      "Read(./qa/evals/**)" "Grep(./qa/evals/**)" "Glob(./qa/evals/**)" \
      "Read(./.env)" "Read(./**/.env)" "Read(./**/.env.local)" "Read(./**/.env.production)" "Read(./**/.env.staging)" \
    --output-format json > "$1" 2>>"$LOG")
  python3 - "$1" <<'PY' | tee -a "$LOG"
import json, sys
try: d = json.load(open(sys.argv[1]))
except Exception as e: print(f"auditor: unreadable output ({e})"); sys.exit(0)
den = d.get("permission_denials") or []
print(f"auditor: cost ${d.get('total_cost_usd',0):.2f}, {d.get('duration_ms',0)/1000:.0f}s, denials {len(den)}")
for x in den: print(f"  DENIED {x['tool_name']}: {str(x['tool_input'])[:140]}")
PY
  python3 "$MAIN/qa/lib/extract_report.py" "$1" "## 🔐 Security audit" "$REPORT" 2>>"$LOG"
}
check_report() { python3 "$MAIN/qa/lib/security_report.py" check "$REPORT" "$RUN/candidates.json" "$TARGET" > "$RUN/check.txt" 2>>"$LOG"; local rc=$?; cat "$RUN/check.txt" | tee -a "$LOG"; return $rc; }

say "running security-auditor on $NC candidates"
run_agent "$RUN/auditor.json" "" || fail "agent returned no '## 🔐 Security audit' report (see $LOG)"

# ---- 4. Independent checks — the agent's word is not enough. One retry with the exact problems; then a human looks.
[ -z "$(git -C "$TARGET" status --porcelain -- app 2>/dev/null)" ] || [ -z "${REF:-}" ] || fail "the audited worktree changed during the audit — the agent must be read-only"
if ! check_report; then
  cp "$REPORT" "$RUN/report.rejected.md"
  say "report rejected by the runner — one retry with the problems listed"
  run_agent "$RUN/auditor-retry.json" "- Your previous report was REJECTED by the runner's checks. Previous report: $RUN/report.rejected.md · Problems: $RUN/check.txt
- Keep every verdict and finding that was not flagged; fix exactly the flagged problems (re-open the cited files to correct line numbers; add the missing verdict rows or fields). Return the complete corrected report." \
    || fail "retry returned no report"
  check_report || fail "report still fails the runner's checks after one retry (see $RUN/check.txt) — not saved as findings"
fi
say "report accepted: $(head -1 "$RUN/check.txt")"

# ---- 5. Optional live probe: GET only, localhost only (refused in code otherwise), evidence for CONFIRMED cross-role findings
PROBE_NOTE="skipped — PROBE=1 not set (static audit only)"; PROBEARG=()
if [ "${PROBE:-0}" = "1" ]; then
  PO=$(python3 "$MAIN/qa/lib/security_probe.py" "${PROBE_URL:-http://localhost:8000}" "$REPORT" "$RUN/candidates.json" "$RUN/inventory.json" "$RUN/probe.json" 2>>"$LOG"); PRC=$?
  echo "$PO" >> "$LOG"
  case "$(echo "$PO" | kv PROBE)" in
    done)    PROBE_NOTE="$(echo "$PO" | kv NOTE)"; PROBEARG=(--probe "$RUN/probe.json"); echo "$PO" | grep -E "^  " ;;
    skipped) PROBE_NOTE="skipped — $(echo "$PO" | kv NOTE)" ;;
    *)       PROBE_NOTE="skipped — probe refused or failed (exit $PRC): only http://localhost:<port> may be probed" ;;
  esac
fi
say "live probe: $PROBE_NOTE"

# ---- 6. Findings file in the format ticket-triager consumes (nothing is filed here)
if [ -z "${REF:-}" ] || [ "${SAVE:-0}" = "1" ]; then
  mkdir -p "$MAIN/qa/findings"; FINDINGS="$MAIN/qa/findings/$TS-security-audit$([ "$LABEL" = main ] || echo "-$LABEL").md"
else
  FINDINGS="$RUN/findings.md"                           # another ref (eval / PR branch): keep it out of the triager's inbox
fi
python3 "$MAIN/qa/lib/security_report.py" findings "$REPORT" "$FINDINGS" --label "$LABEL" --sha "$SHA" --routes "$ROUTES" --candidates "$NC" \
  --probe-note "$PROBE_NOTE" ${PROBEARG[@]+"${PROBEARG[@]}"} >>"$LOG" 2>&1 || fail "could not write the findings file"
grep -q "## Known issues re-confirmed" "$FINDINGS" || fail "findings file is not in the triager format"
cleanup
say "done: $(grep -c '^### \[' "$FINDINGS") finding(s) → $FINDINGS"
echo "REPORT=$REPORT"
echo "FINDINGS=$FINDINGS"
echo "AUDITED=$LABEL"
exit 0
