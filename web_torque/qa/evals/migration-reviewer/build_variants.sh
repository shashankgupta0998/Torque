#!/bin/bash
# Rebuild the local eval/mig-A..C branches from the patches (pinned to the BASE commit, so they apply forever).
# Case D reuses eval/rev-F (frontend-only) — build it with qa/evals/pr-reviewer/build_variants.sh.
# Usage: qa/evals/migration-reviewer/build_variants.sh           then run the eval (see answer-key.md)
#        qa/evals/migration-reviewer/build_variants.sh --clean   delete the eval/mig-* branches again
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(git -C "$HERE" rev-parse --show-toplevel)"
if [ "${1:-}" = "--clean" ]; then
  for v in A B C; do git -C "$REPO" branch -D "eval/mig-$v" 2>/dev/null && echo "eval/mig-$v deleted" || true; done
  exit 0
fi
BASE=$(cat "$HERE/variants/BASE"); W=$(mktemp -d)/mig-eval-build
git -C "$REPO" worktree add -q --detach "$W" "$BASE"
trap 'git -C "$REPO" worktree remove --force "$W"' EXIT
msg() { case $1 in
  A) echo "feat: record the channel that created a booking (bookings.source)";;
  B) echo "feat: booking tips; provider about text replaces description";;
  C) echo "feat: vehicle colour and primary-vehicle flag";;
esac; }
for v in A B C; do
  git -C "$REPO" branch -D "eval/mig-$v" >/dev/null 2>&1 || true
  git -C "$W" switch -q -c "eval/mig-$v" "$BASE"
  git -C "$W" apply --index "$HERE/variants/$v.patch"
  git -C "$W" commit -q -m "$(msg $v)"
  echo "eval/mig-$v rebuilt"
done
git -C "$W" switch -q --detach "$BASE"
