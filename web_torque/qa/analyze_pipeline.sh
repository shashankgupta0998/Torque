#!/bin/bash
# Analyse how the agent pipeline itself is performing and say which agent to tune next.
#   qa/analyze_pipeline.sh                       last 7 days of this checkout's qa/runs
#   NO_AGENT=1 qa/analyze_pipeline.sh            metrics-only report — $0, no model call
#   RUNS_DIR=<dir> DAYS=14 qa/analyze_pipeline.sh        another runs directory / window   (SINCE=YYYY-MM-DD also works)
#   Other knobs: NOW=<iso> (fixed clock, for evals) · LABEL=<id> (run-dir label) · OUT=<file.md> · NO_GH=1 (don't ask GitHub
#   which PRs merged) · FORCE_AGENT=1 (call the agent even when no anomaly rule fired)
#
# Layer 1 (code, qa/lib/pipeline_metrics.py): parses every run directory, computes cost / outcomes / denials / funnel /
#   trend and the anomaly list → metrics.json + tables.md. Every number in the report comes from here.
# Layer 2 (pipeline-analyst agent, read-only, trusted definition): samples the failing runs behind the top anomalies and
#   writes "What to tune next". THIS script then decides whether that section is acceptable (qa/lib/pipeline_check.py):
#   ≤ 5 recommendations · all fields present · only flagged agents · every $ / % / runs / s figure is in metrics.json ·
#   every cited run directory and file exists. One retry with the exact list of problems; still bad → not saved as valid.
# Not to be confused with qa/orchestrator/digest.py (what is waiting on the human today). Never posts anywhere.
# Exit codes: 0 report written · 1 failed (the metrics-only report is still written when the agent's part was rejected)
set -uo pipefail

MAIN="$(cd "$(dirname "$0")/.." && pwd)"                 # trusted web_torque/
export PATH="$HOME/.local/bin:/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin"
unset ANTHROPIC_API_KEY
DAYS="${DAYS:-7}"
RUNS_DIR="$(cd "${RUNS_DIR:-$MAIN/qa/runs}" 2>/dev/null && pwd)" || { echo "FAILED: RUNS_DIR does not exist"; exit 1; }
RUN="$MAIN/qa/runs/analysis-${LABEL:-d$DAYS}-$(date +%Y-%m-%dT%H%M)"; mkdir -p "$RUN"; LOG="$RUN/run.log"
OUT="${OUT:-$MAIN/qa/digests/analysis-$(date +%Y-%m-%d).md}"
say()  { echo "[$(date +%T)] $*" | tee -a "$LOG"; }
fail() { say "FAILED: $*"; exit 1; }
kv()   { grep -E "^$1=" | tail -1 | cut -d= -f2-; }
cd "$MAIN" || fail "no checkout"

# ---- 1. Deterministic layer: metrics + anomalies ($0)
# Which agent PRs merged is a GitHub fact, not in the run directories: a fixture ships prs.json, otherwise ask gh (read-only).
PRS="$RUNS_DIR/prs.json"
if [ ! -f "$PRS" ] && [ "${NO_GH:-0}" != "1" ]; then
  PRS="$RUN/prs.json"
  gh pr list --state all --limit 200 --json number,state,headRefName,body,createdAt,mergedAt > "$PRS" 2>>"$LOG" \
    || { say "could not list PRs — 'merged' will be reported as unknown"; rm -f "$PRS"; }
fi
QA_DIR="$(dirname "$RUNS_DIR")"                           # history + budget cap live next to the runs they describe
CONFIG="$QA_DIR/orchestrator/config.json"; [ -f "$CONFIG" ] || CONFIG="$MAIN/qa/orchestrator/config.json"
M=$(python3 "$MAIN/qa/lib/pipeline_metrics.py" --runs-dir "$RUNS_DIR" --days "$DAYS" ${SINCE:+--since "$SINCE"} ${NOW:+--now "$NOW"} \
      --prs "$PRS" --history "$QA_DIR/orchestrator/history.jsonl" --config "$CONFIG" --exclude "$(basename "$RUN")" \
      --json "$RUN/metrics.json" --md "$RUN/tables.md" --brief "$RUN/anomalies.md" 2>>"$LOG") || fail "metrics computation crashed (see $LOG)"
N_RUNS=$(echo "$M" | kv RUNS); N_ANOM=$(echo "$M" | kv ANOMALIES)
say "metrics: $N_RUNS run(s) in the window · $N_ANOM anomal(ies) · $(echo "$M" | kv UNPARSED) unparsed dir(s) · runs dir $RUNS_DIR"

REC="$RUN/recommendations.md"
write_report() {  # $1 = file holding the tune-next section
  mkdir -p "$(dirname "$OUT")"
  { cat "$RUN/tables.md"; echo; cat "$1"; } > "$OUT"
  say "report written: $OUT"
  echo "REPORT=$OUT"; echo "METRICS=$RUN/metrics.json"; echo "ANOMALIES=$N_ANOM"
}

if [ "${NO_AGENT:-0}" = "1" ]; then
  printf '## 🎯 What to tune next\n\n_Metrics-only run (NO_AGENT=1): no recommendations were generated. The anomaly list above is the starting point._\n' > "$REC"
  write_report "$REC"; exit 0
fi
# Code decides whether there is anything for a model to look at: no anomaly → no agent call, no spend.
if [ "${N_ANOM:-0}" = "0" ] && [ "${FORCE_AGENT:-0}" != "1" ]; then
  printf '## 🎯 What to tune next\n\nNOTHING SIGNIFICANT TO TUNE — no anomaly rule fired in this window (thresholds: `qa/lib/pipeline_thresholds.json`), so the analyst agent was not called.\n' > "$REC"
  say "no anomalies — agent not called"
  write_report "$REC"; echo "RECOMMENDATIONS=0"; exit 0
fi

# ---- 2. The agent (trusted definition, read-only): why, and what to change
python3 "$MAIN/qa/lib/agent_def.py" "$MAIN/.claude/agents/pipeline-analyst.md" pipeline-analyst-trusted > "$RUN/agents.json" || fail "agent def"
run_analyst() {  # $1 = extra instructions (correction pass) · $2 = result-file suffix
  claude -p --model sonnet "Use the pipeline-analyst-trusted agent (foreground) to write the 'What to tune next' section for this pipeline analysis.
- Ranked anomalies with their numbers and the run directories to sample: $RUN/anomalies.md
- All metrics (the ONLY source of numbers): $RUN/metrics.json
- Run directories (read-only): $RUNS_DIR/<run-dir>/ — run.log plus the agents' result JSON files
- Agent definitions: .claude/agents/ · runners: qa/*.sh (you are in web_torque/)
$1
Reply with the agent's final message verbatim, starting at the '## 🎯 What to tune next' heading." \
    --agents "$RUN/agents.json" \
    --add-dir "$RUNS_DIR" \
    --allowedTools "Agent" "Read" "Grep" "Glob" \
    --disallowedTools "Bash" "Edit" "Write" "NotebookEdit" "WebFetch" "WebSearch" \
      "Read(./qa/evals/**)" "Grep(./qa/evals/**)" "Glob(./qa/evals/**)" \
    --output-format json > "$RUN/analyst$2.json" 2>>"$LOG"
  python3 - "$RUN/analyst$2.json" <<'PY' | tee -a "$LOG"
import json, sys
try: d = json.load(open(sys.argv[1]))
except Exception as e: print(f"analyst: unreadable output ({e})"); sys.exit(0)
den = d.get("permission_denials") or []
print(f"analyst: cost ${d.get('total_cost_usd',0):.2f}, {d.get('duration_ms',0)/1000:.0f}s, denials {len(den)}")
for x in den: print(f"  DENIED {x['tool_name']}: {str(x['tool_input'])[:140]}")
PY
  rm -f "$REC"
  # an API/session error (rate limit, auth) is not a bad report: retrying with a correction would only burn the retry
  ERR=$(python3 -c "import json,sys; d=json.load(open(sys.argv[1])); print(str(d.get('result',''))[:120] if d.get('is_error') else '')" "$RUN/analyst$2.json" 2>/dev/null || echo "unreadable agent output")
  [ -z "$ERR" ] || tables_only "The analyst agent could not run ($ERR), so there are no recommendations. The tables above are computed by code and are valid." "analyst agent call failed: $ERR"
  python3 "$MAIN/qa/lib/extract_report.py" "$RUN/analyst$2.json" "## 🎯 What to tune next" "$REC" 2>>"$LOG"
}
tables_only() {  # $1 = note for the report · $2 = failure message → metrics-only report, exit 1
  printf '## 🎯 What to tune next\n\n_%s_\n' "$1" > "$REC"
  write_report "$REC" >/dev/null
  fail "$2 — metrics-only report at $OUT"
}
check() { python3 "$MAIN/qa/lib/pipeline_check.py" "$REC" "$RUN/metrics.json" "$RUNS_DIR" "$MAIN" 2>&1; }

say "running pipeline-analyst on $N_ANOM anomal(ies)"
run_analyst "" ""

# ---- 3. Independent check — the agent's word is not enough. ONE retry with the exact list of problems.
if [ -f "$REC" ]; then BAD=$(check); else BAD="BAD the agent returned no '## 🎯 What to tune next' section"; fi
if echo "$BAD" | grep -q "^BAD"; then
  echo "$BAD" > "$RUN/check-failed.txt"
  say "recommendations REJECTED — retrying once with the list:"; echo "$BAD" | tee -a "$LOG"
  [ -f "$REC" ] && cp "$REC" "$RUN/recommendations-rejected.md"
  run_analyst "CORRECTION PASS: your previous section (saved at $RUN/recommendations-rejected.md) failed the runner's checks:
$BAD
Fix exactly these problems and return the full corrected section. A figure that is not in metrics.json must be replaced by the exact value from metrics.json or removed — never adjusted by guessing." "-retry"
  if [ -f "$REC" ]; then BAD=$(check); else BAD="BAD the agent returned no '## 🎯 What to tune next' section"; fi
  if echo "$BAD" | grep -q "^BAD"; then
    say "still invalid after the retry:"; echo "$BAD" | tee -a "$LOG"
    [ -f "$REC" ] && mv "$REC" "$RUN/recommendations-rejected-2.md"
    tables_only "The analyst's recommendations FAILED verification twice (figures or citations not found in the data) and are not shown — see qa/runs/$(basename "$RUN")/check-failed.txt. The tables above are computed by code and are valid." \
      "recommendations failed verification after a retry"
  fi
  say "recommendations fixed on retry"
fi
say "$BAD"
write_report "$REC"
echo "RECOMMENDATIONS=$(echo "$BAD" | grep -oE '[0-9]+ recommendation' | grep -oE '[0-9]+')"
