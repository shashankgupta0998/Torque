#!/bin/bash
# Triage backend logs with the incident-triager agent → a findings file for the ticket-triager (same pipeline as QA).
#   qa/triage_logs.sh [--since <ISO time>] [--top N] [--label name] <logfile>…      "-" reads stdin, e.g.
#   ssh torqe-vm journalctl -u torqe-api -o short-iso --since -24h | qa/triage_logs.sh --label vm-daily -
#   NO_ISSUES=1 → do not read GitHub issues · NO_PRIOR=1 → do not dedupe against qa/findings, qa/tickets
#   FINDINGS_DIR=<dir> → copy the findings file there instead of qa/findings/ (it is always in the run dir as findings.md)
#
# Code decides, the model judges (qa/lib/incident_*.py, tested):
#   1. every log line is REDACTED before anything looks at it; only the redacted bundle is written to the run dir
#   2. parse → cluster (exception + top app frame + route + status) → noise filter → rank → dedupe against
#      qa/known-issues.md, earlier findings/tickets and open GitHub issues → top N for diagnosis
#   3. PII or credentials in the raw log → an S1 "PII in logs" cluster (ARCH-012/019), with locations, never values
#   4. nothing new to diagnose → no model call ($0)
#   5. the agent (trusted definition, Read/Grep/Glob only) diagnoses the selected clusters
#   6. THIS script checks the reply: one block per selected cluster, counts equal the table, file:line citations
#      exist, CONFIRMED cites code, no PII pattern / raw log value / unknown redaction marker — then renders the
#      findings file from the table. It files nothing: the ticket-triager and a human decide what becomes an issue.
# Exit codes: 0 findings written · 1 failed · 3 only known issues (findings file lists them, $0) · 4 clean ($0)
set -uo pipefail

MAIN="$(cd "$(dirname "$0")/.." && pwd)"                         # web_torque/
export PATH="$HOME/.local/bin:/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin"
unset ANTHROPIC_API_KEY
SINCE=""; TOP=""; LABEL="logs"; LOGS=()
while [ $# -gt 0 ]; do
  case "$1" in
    --since) SINCE="${2:?--since needs an ISO time}"; shift 2 ;;
    --top)   TOP="${2:?--top needs a number}"; shift 2 ;;
    --label) LABEL="${2:?--label needs a name}"; shift 2 ;;
    -h|--help) sed -n '2,6p' "$0"; exit 0 ;;
    *) LOGS+=("$1"); shift ;;
  esac
done
[ ${#LOGS[@]} -gt 0 ] || { sed -n '2,6p' "$0"; exit 1; }
[[ "$LABEL" =~ ^[A-Za-z0-9._-]+$ ]] || { echo "--label: letters, digits, . _ - only"; exit 1; }
TS=$(date +%Y-%m-%dT%H%M)
RUN="$MAIN/qa/runs/incident-$LABEL-$TS"; mkdir -p "$RUN"; LOG="$RUN/run.log"
FINDINGS="${FINDINGS_DIR:-$MAIN/qa/findings}/$TS-incident-$LABEL.md"
say()  { echo "[$(date +%T)] $*" | tee -a "$LOG"; }
STDIN_COPY=""
cleanup() { [ -n "$STDIN_COPY" ] && rm -f "$STDIN_COPY"; }
trap cleanup EXIT
fail() { say "FAILED: $*"; exit 1; }
kv()   { grep -E "^$1=" | tail -1 | cut -d= -f2-; }

# ---- 1. Inputs. Raw logs are read in place and never copied into the run dir (it may be kept for weeks).
#         stdin is the one exception: it is spooled to a private temp file OUTSIDE qa/runs and deleted on exit.
#         A new source (journald API, Sentry export) = one function in SOURCES in qa/lib/incident_logs.py.
for i in "${!LOGS[@]}"; do
  if [ "${LOGS[$i]}" = "-" ]; then
    STDIN_COPY=$(mktemp "${TMPDIR:-/tmp}/torqe-incident.XXXXXX") || fail "mktemp"; chmod 600 "$STDIN_COPY"
    cat > "$STDIN_COPY"; LOGS[$i]="$STDIN_COPY"
  fi
  [ -r "${LOGS[$i]}" ] || fail "cannot read ${LOGS[$i]}"
done
say "triaging ${#LOGS[@]} log source(s) as '$LABEL'${SINCE:+ since $SINCE} (run dir $RUN)"

# ---- 2. Context for dedupe (read-only)
ARGS=(--out "$RUN" --label "$LABEL" --known "$MAIN/qa/known-issues.md")
[ -n "$SINCE" ] && ARGS+=(--since "$SINCE")
[ -n "$TOP" ] && ARGS+=(--top "$TOP")
if [ "${NO_PRIOR:-0}" != "1" ]; then
  for d in "$MAIN/qa/findings" "$MAIN/qa/tickets"; do [ -d "$d" ] && ARGS+=(--prior "$d"); done
fi
if [ "${NO_ISSUES:-0}" != "1" ]; then
  gh issue list --state open --limit 200 --json number,title,body > "$RUN/issues.json" 2>>"$LOG" \
    || fail "cannot read open GitHub issues (NO_ISSUES=1 to skip the GitHub dedupe)"
  ARGS+=(--issues "$RUN/issues.json")
fi

# ---- 3. Deterministic layer: redact → parse → cluster → rank → dedupe → bundle.md + clusters.json
OUT=$(python3 "$MAIN/qa/lib/incident_logs.py" "${ARGS[@]}" "${LOGS[@]}" 2>>"$LOG") || fail "log analysis failed (see $LOG)"
echo "$OUT" >> "$LOG"
STATUS=$(echo "$OUT" | kv STATUS); SELECTED=$(echo "$OUT" | kv SELECTED)
say "analysis: $STATUS · $(echo "$OUT" | kv LINES) lines · $(echo "$OUT" | kv EVENTS) error events in $(echo "$OUT" | kv CLUSTERS) cluster(s) · known $(echo "$OUT" | kv KNOWN) · noise events $(echo "$OUT" | kv NOISE) · PII cluster $(echo "$OUT" | kv PII)"
python3 "$MAIN/qa/lib/incident_report.py" scan "$RUN/bundle.md" "$RUN/clusters.json" --raw "${LOGS[@]}" >>"$LOG" 2>&1 \
  || fail "redaction leak in the bundle — nothing was sent to a model (see $LOG)"
mkdir -p "$(dirname "$FINDINGS")"
case "$STATUS" in
  clean) say "clean: no errors, nothing to triage — no model call"; echo "STATUS=clean"; exit 4 ;;
  known-only)
    python3 "$MAIN/qa/lib/incident_report.py" render "$RUN/clusters.json" --out "$RUN/findings.md" || fail "render failed"
    cp "$RUN/findings.md" "$FINDINGS" || fail "cannot write $FINDINGS"
    say "only known issues — listed in $FINDINGS, no model call"; echo "FINDINGS=$FINDINGS"; echo "STATUS=known-only"; exit 3 ;;
  triage) ;;
  *) fail "unexpected analysis status '$STATUS'" ;;
esac

# ---- 4. The agent diagnoses (trusted definition, read-only tools; the bundle is the only log text it gets)
python3 "$MAIN/qa/lib/agent_def.py" "$MAIN/.claude/agents/incident-triager.md" incident-triager-trusted > "$RUN/agents.json" || fail "agent def"
cd "$MAIN" || fail "no $MAIN"
say "running incident-triager on: $SELECTED"
claude -p --model sonnet "Use the incident-triager-trusted agent (foreground) to diagnose the clusters in the incident bundle.
- Bundle (redacted, the only log data you may read): $RUN/bundle.md
- Clusters to diagnose, one block each, in this order: $SELECTED
- Report label: $LABEL
You are in web_torque/ of the trusted checkout. Read-only.
Reply with ONLY the agent's final message, copied character for character: no preamble, no summary, no added
bold or reformatting. It must include the full '## 🚨 Incident triage' report." \
  --agents "$RUN/agents.json" \
  --allowedTools "Agent" "Read" "Grep" "Glob" \
  --disallowedTools "Bash" "Edit" "Write" "NotebookEdit" "WebFetch" "WebSearch" \
    "Read(./qa/evals/**)" "Grep(./qa/evals/**)" "Glob(./qa/evals/**)" "Read(./qa/findings/**)" "Read(./qa/tickets/**)" \
    "Read(**/.env)" "Read(**/.env.*)" "Grep(**/.env)" "Read(**/*.log)" "Grep(**/*.log)" \
  --output-format json > "$RUN/incident-triager.json" 2>>"$LOG"
python3 - "$RUN/incident-triager.json" <<'PY' | tee -a "$LOG"
import json, sys
d = json.load(open(sys.argv[1])); den = d.get("permission_denials") or []
print(f"incident-triager: cost ${d.get('total_cost_usd',0):.2f}, {d.get('duration_ms',0)/1000:.0f}s, denials {len(den)}")
for x in den: print(f"  DENIED {x['tool_name']}: {str(x['tool_input'])[:140]}")
PY
python3 -c "import json,sys; print(json.load(open(sys.argv[1])).get('result',''))" "$RUN/incident-triager.json" > "$RUN/reply.txt" 2>>"$LOG"
# The relaying session sometimes rewords the status line, so the report itself is the contract: BLOCKED fails, a
# missing report fails, and everything in the report is checked below.
grep -q "STATUS: BLOCKED" "$RUN/reply.txt" && fail "agent reported BLOCKED: $(grep -m1 'STATUS: BLOCKED' "$RUN/reply.txt")"
python3 "$MAIN/qa/lib/extract_report.py" "$RUN/incident-triager.json" "## 🚨 Incident triage" "$RUN/report.md" || fail "agent returned no '## 🚨 Incident triage' report"

# ---- 5. Independent checks — the agent's word is not enough
python3 "$MAIN/qa/lib/incident_report.py" check "$RUN/clusters.json" "$RUN/report.md" --root "$MAIN" --raw "${LOGS[@]}" 2>&1 | tee -a "$LOG"
[ "${PIPESTATUS[0]}" -eq 0 ] || fail "report rejected by the checks — kept as $RUN/report.md, NOT saved as findings"

# ---- 6. Findings file in the app-explorer format (numbers + evidence from the table), then one last leak scan
python3 "$MAIN/qa/lib/incident_report.py" render "$RUN/clusters.json" "$RUN/report.md" --out "$RUN/findings.md" || fail "render failed"
python3 "$MAIN/qa/lib/incident_report.py" scan "$RUN/findings.md" "$RUN/report.md" --raw "${LOGS[@]}" >>"$LOG" 2>&1 \
  || { rm -f "$RUN/findings.md"; fail "leak in the rendered findings — removed"; }
cp "$RUN/findings.md" "$FINDINGS" || fail "cannot write $FINDINGS"
say "findings: $FINDINGS ($(grep -c '^### \[BUG\]' "$FINDINGS") finding(s); $(grep -oE '^### \[BUG\] S[123]' "$FINDINGS" | cut -d' ' -f3 | sort | uniq -c | tr -s ' ' | tr '\n' ' '))"
echo "FINDINGS=$FINDINGS"
echo "STATUS=triaged"
exit 0
