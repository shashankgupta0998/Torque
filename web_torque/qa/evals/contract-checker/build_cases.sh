#!/bin/bash
# Build the local eval branches eval/contract-F|B|P from the patches (pinned to the BASE commit, so they apply forever).
#   qa/evals/contract-checker/build_cases.sh          build         then run the eval (see answer-key.md)
#   qa/evals/contract-checker/build_cases.sh clean    delete the three branches again
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(git -C "$HERE" rev-parse --show-toplevel)"
BASE=$(cat "$HERE/variants/BASE")
if [ "${1:-}" = "clean" ]; then
  for v in F B P; do git -C "$REPO" branch -D "eval/contract-$v" >/dev/null 2>&1 && echo "eval/contract-$v deleted" || true; done
  exit 0
fi
W=$(mktemp -d)/contract-checker-eval-build
git -C "$REPO" worktree add -q --detach "$W" "$BASE"
trap 'git -C "$REPO" worktree remove --force "$W"' EXIT
msg() { case "$1" in
  F) echo "refactor: clearer field name for the unread notification count" ;;
  B) echo "feat: unread-count response carries an optional as_of timestamp" ;;
  P) echo "refactor: tidy provider and booking service paths" ;;
esac; }
for v in F B P; do
  git -C "$REPO" branch -D "eval/contract-$v" >/dev/null 2>&1 || true
  git -C "$W" switch -q -c "eval/contract-$v" "$BASE"
  git -C "$W" apply --index "$HERE/variants/$v.patch"
  git -C "$W" -c user.name="contract-checker eval" -c user.email="eval@torqe.invalid" commit -q -m "$(msg "$v")"
  echo "eval/contract-$v built"
done
git -C "$W" switch -q --detach "$BASE"
