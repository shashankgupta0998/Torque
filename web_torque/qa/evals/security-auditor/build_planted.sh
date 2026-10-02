#!/bin/bash
# Rebuild the local branch eval/sec-planted: BASE + planted.patch (an admin route that lost require_role("admin") and a
# customer route that lost require_kyc_verified). Pinned to BASE so it applies forever. Never pushed.
# Usage: qa/evals/security-auditor/build_planted.sh      then run the eval (see answer-key.md)
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(git -C "$HERE" rev-parse --show-toplevel)"
BASE=$(cat "$HERE/BASE"); W=$(mktemp -d)/sec-eval-build
git -C "$REPO" worktree add -q --detach "$W" "$BASE"
git -C "$REPO" branch -D eval/sec-planted >/dev/null 2>&1 || true
git -C "$W" switch -q -c eval/sec-planted "$BASE"
git -C "$W" apply --index "$HERE/planted.patch"
git -C "$W" -c user.name=eval -c user.email=eval@localhost commit -q -m "eval: planted authz regressions for security-auditor (admin config readable by any role; vehicles list without KYC gate)"
git -C "$REPO" worktree remove --force "$W"
echo "eval/sec-planted rebuilt on $(git -C "$REPO" rev-parse --short "$BASE")"
