#!/bin/bash
# Run the spec-writer eval with the REAL agent, then score it.   qa/evals/spec-writer/run_eval.sh [a b c d e]
# Hermetic about GitHub: the issue list is the frozen fixture issues.json. Drafts go to qa/runs/spec-evalout/<case>/
# (gitignored), never to qa/tickets/. Costs about $0.5–1 per case. Never files or edits an issue.
set -uo pipefail
E="$(cd "$(dirname "$0")" && pwd)"; QA="$(cd "$E/../.." && pwd)"
CASES=("$@"); [ ${#CASES[@]} -eq 0 ] && CASES=(a b c d e)
for c in "${CASES[@]}"; do
  [ -f "$E/ideas/$c.txt" ] || { echo "no such case: $c"; exit 1; }
  rm -rf "$QA/runs/spec-evalout/$c"
  echo "=== case $c: $(cat "$E/ideas/$c.txt")"
  LABEL="eval-$c" OUT_DIR="$QA/runs/spec-evalout/$c" ISSUES_FILE="$E/issues.json" IDEA_FILE="$E/ideas/$c.txt" "$QA/write_spec.sh" | grep -vE "^--- agent reply|^$" | tail -12
  echo "    runner exit: ${PIPESTATUS[0]}"
done
python3 "$E/score.py" "${CASES[@]}"
