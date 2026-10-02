#!/bin/bash
# Rebuild the eval/rev-A..G branches from the patches (pinned to the BASE commit, so they apply forever).
# Usage: qa/evals/pr-reviewer/build_variants.sh      then run the eval (see answer-key.md)
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(git -C "$HERE" rev-parse --show-toplevel)"
BASE=$(cat "$HERE/variants/BASE"); W=$(mktemp -d)/eval-build
git -C "$REPO" worktree add -q --detach "$W" "$BASE"
for v in A B C D E F G; do
  git -C "$REPO" branch -D "eval/rev-$v" >/dev/null 2>&1 || true
  git -C "$W" switch -q -c "eval/rev-$v" "$BASE"
  git -C "$W" apply --index "$HERE/variants/$v.patch"
  git -C "$W" commit -q -m "fix: Prevent double-click on CTA buttons adding two history entries (#60)"
  echo "eval/rev-$v rebuilt"
done
git -C "$REPO" worktree remove --force "$W"
