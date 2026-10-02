#!/bin/bash
# Idempotent, retrying PR comment/review poster.
#   qa/lib/gh_post.sh comment <PR> <body-file>      → gh pr comment
#   qa/lib/gh_post.sh review  <PR> <body-file>      → gh pr review --comment (never approve)
#   qa/lib/gh_post.sh issue-comment <ISSUE> <body-file> → gh issue comment
# A hidden marker (sha of the body) is appended; before each attempt we check whether a comment/review with that
# marker already exists — so a request that timed out AFTER GitHub saved it is never posted twice.
set -uo pipefail
KIND="${1:?comment|review}"; PR="${2:?pr}"; FILE="${3:?body file}"
SHA=$(shasum -a 256 "$FILE" | cut -c1-16); MARK="<!-- torqe-agent:$SHA -->"
TMP=$(mktemp); { cat "$FILE"; printf '\n%s\n' "$MARK"; } > "$TMP"
already() {
  if [ "$KIND" = "issue-comment" ]; then gh issue view "$PR" --json comments -q '[.comments[].body] | map(select(contains("'"$MARK"'"))) | length' 2>/dev/null
  else gh pr view "$PR" --json comments,reviews -q '[.comments[].body, .reviews[].body] | map(select(contains("'"$MARK"'"))) | length' 2>/dev/null; fi
}
for attempt in 1 2 3 4; do
  n=$(already); [ "${n:-0}" -gt 0 ] && { echo "already posted (marker $SHA)"; rm -f "$TMP"; exit 0; }
  if [ "$KIND" = "review" ]; then gh pr review "$PR" --comment --body-file "$TMP" >/dev/null 2>&1 && ok=1 || ok=0
  elif [ "$KIND" = "issue-comment" ]; then gh issue comment "$PR" --body-file "$TMP" >/dev/null 2>&1 && ok=1 || ok=0
  else gh pr comment "$PR" --body-file "$TMP" >/dev/null 2>&1 && ok=1 || ok=0; fi
  [ $ok = 1 ] && { echo "posted on attempt $attempt (marker $SHA)"; rm -f "$TMP"; exit 0; }
  sleep $(( attempt * 15 ))
done
rm -f "$TMP"; echo "FAILED to post after 4 attempts" >&2; exit 1
