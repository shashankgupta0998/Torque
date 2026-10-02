#!/bin/bash
# Fixer ↔ reviewer ↔ verifier loop for ONE AFK issue:
#   fix → review (shadow) → if CHANGES REQUESTED: one revision → review again
#   → browser verification (frontend PRs; NOT FIXED/REGRESSION can use the revision budget)
#   → push branch, open a DRAFT PR, post the final review as a COMMENT. A human merges.
# Usage: qa/fix_and_review.sh <issue>        MAX_REVISIONS (default 1)   NO_PUSH=1 to stop before GitHub
set -uo pipefail

N="${1:?usage: qa/fix_and_review.sh <issue-number>}"
MAIN="$(cd "$(dirname "$0")/.." && pwd)"
export PATH="$HOME/.local/bin:/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin"
MAX="${MAX_REVISIONS:-1}"
LOG="$MAIN/qa/runs/loop-$N-$(date +%Y-%m-%dT%H%M).log"
say()  { echo "[$(date +%T)] $*" | tee -a "$LOG"; }
notify() { osascript -e "display notification \"$2\" with title \"Torqe #$N: $1\"" >/dev/null 2>&1; }
kv()   { grep -E "^$1=" | tail -1 | cut -d= -f2-; }
cost() { python3 -c "import json,sys; print(round(json.load(open(sys.argv[1])).get('total_cost_usd',0),2))" "$1" 2>/dev/null || echo 0; }

review() {  # $1 = round label → sets VERDICT, REVIEW
  local out; out=$(LOCAL_BRANCH="$BRANCH" ISSUE="$N" PR_BODY_FILE="$PR_BODY" "$MAIN/qa/review_pr.sh" "fix-$N-$1" 2>&1)
  echo "$out" >> "$LOG"
  REVIEW=$(echo "$out" | kv REVIEW)
  [ -f "$REVIEW" ] || { say "review $1 failed (see $LOG)"; return 1; }
  VERDICT=$(grep -m1 -oE "Verdict: (RECOMMEND MERGE|CHANGES REQUESTED|NEEDS HUMAN)" "$REVIEW" | cut -d' ' -f2-)
  say "review $1: $VERDICT  ($(grep -m1 -oE 'reviewer: cost \$[0-9.]+' <<<"$out"))"
}

# ---- 1. Fix
say "fixing #$N"
OUT=$("$MAIN/qa/fix_issue.sh" "$N" 2>&1); RC=$?; echo "$OUT" >> "$LOG"
[ $RC -eq 0 ] || { say "fixer did not produce a commit: $(echo "$OUT" | grep FAILED | tail -1)"; notify "fix failed" "see $LOG"; exit 1; }
BRANCH=$(echo "$OUT" | kv BRANCH); WT=$(echo "$OUT" | kv WORKTREE); PR_BODY=$(echo "$OUT" | kv PR_BODY)
say "fixed on $BRANCH ($(grep -oE 'fixer: cost \$[0-9.]+' <<<"$OUT"))"

# ---- 2. Review, revise at most MAX times
R=0
review r$R || exit 1
while [ "$VERDICT" = "CHANGES REQUESTED" ] && [ $R -lt $MAX ]; do
  R=$((R+1))
  say "revision round $R"
  OUT=$(REVIEW_FILE="$REVIEW" ROUND=$R "$MAIN/qa/fix_issue.sh" "$N" 2>&1); RC=$?; echo "$OUT" >> "$LOG"
  case $RC in
    0) PR_BODY=$(echo "$OUT" | kv PR_BODY); say "revised ($(grep -oE 'fixer: cost \$[0-9.]+' <<<"$OUT"))" ;;
    3) PR_BODY=$(echo "$OUT" | kv PR_BODY); say "fixer changed no code (disputed/deferred all items) — stopping the loop"; break ;;
    *) say "revision failed: $(echo "$OUT" | grep FAILED | tail -1)"; VERDICT="NEEDS HUMAN"; break ;;
  esac
  review r$R || exit 1
done
FINAL="$VERDICT"
[ "$FINAL" = "CHANGES REQUESTED" ] && FINAL="NEEDS HUMAN"   # out of revision budget → a human decides

# ---- 2b. Browser verification (frontend PRs): prove the fix in a real browser before a human sees it.
#      NOT FIXED / REGRESSION gets the same revision budget as a review: the fixer reads the verification report.
VVERDICT="NOT RUN"; VREPORT=""
verify() {
  local out; out=$(LOCAL_BRANCH="$BRANCH" ISSUE="$N" "$MAIN/qa/verify_pr.sh" "fix-$N-v$1" 2>&1); echo "$out" >> "$LOG"
  VREPORT=$(echo "$out" | kv REPORT); VVERDICT=$(echo "$out" | kv VERDICT)
  [ -n "$VVERDICT" ] || VVERDICT="NOT RUN: $(echo "$out" | grep FAILED | tail -1 | sed 's/.*FAILED: //')"
  say "browser verification $1: $VVERDICT"
}
if [ "$FINAL" = "RECOMMEND MERGE" ]; then
  verify 0
  if { [ "$VVERDICT" = "NOT FIXED" ] || [ "$VVERDICT" = "REGRESSION" ]; } && [ $R -lt $MAX ]; then
    R=$((R+1)); say "revision round $R (from browser verification)"
    OUT=$(REVIEW_FILE="$VREPORT" ROUND=$R "$MAIN/qa/fix_issue.sh" "$N" 2>&1); RC=$?; echo "$OUT" >> "$LOG"
    if [ $RC -eq 0 ]; then
      PR_BODY=$(echo "$OUT" | kv PR_BODY)
      review r$R || exit 1
      [ "$VERDICT" = "RECOMMEND MERGE" ] && verify $R
      FINAL="$VERDICT"
    fi
  fi
  case "$VVERDICT" in
    VERIFIED) ;;
    "NOT RUN"*) say "browser verification not possible ($VVERDICT) — review verdict stands, PR says so" ;;
    *) FINAL="NEEDS HUMAN" ;;
  esac
fi
say "final: $FINAL after $R revision(s); browser: $VVERDICT"

# ---- 3. Hand off to the human: draft PR + the final review as a comment
if [ "${NO_PUSH:-0}" = "1" ]; then
  say "NO_PUSH=1 — branch $BRANCH stays local. Review: $REVIEW"; notify "$FINAL" "local only: $BRANCH"; exit 0
fi
git -C "$WT" push -q -u origin "$BRANCH" >>"$LOG" 2>&1 || { say "push failed"; exit 1; }
{ cat "$PR_BODY"; printf '\n---\n_Fixer ↔ reviewer ↔ verifier loop: %s revision(s); review verdict **%s**; browser verification **%s**. Opened as a draft — a human reviews and merges._\n\n🤖 Generated with [Claude Code](https://claude.com/claude-code)\n' "$R" "$FINAL" "$VVERDICT"; } > "$WT/pr-body.tmp"
URL=$(cd "$WT" && gh pr create --draft --base main --head "$BRANCH" \
      --title "fix: $(gh issue view "$N" --json title -q .title | sed -E 's/^\[S[0-9]\] *//') (#$N)" --body-file pr-body.tmp 2>>"$LOG")
rm -f "$WT/pr-body.tmp"
[ -n "$URL" ] || { say "gh pr create failed"; exit 1; }
"$MAIN/qa/lib/gh_post.sh" review "${URL##*/}" "$REVIEW" >>"$LOG" 2>&1 && say "posted final review on $URL"
[ -n "$VREPORT" ] && [ -f "$VREPORT" ] && "$MAIN/qa/lib/gh_post.sh" comment "${URL##*/}" "$VREPORT" >>"$LOG" 2>&1 && say "posted browser verification on $URL"
notify "$FINAL" "draft PR ${URL##*/} ready for you"
say "DONE: $URL — $FINAL"
echo "PR=$URL"
echo "VERDICT=$FINAL"
