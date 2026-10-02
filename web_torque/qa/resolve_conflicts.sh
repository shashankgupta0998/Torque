#!/bin/bash
# Resolve merge conflicts on ONE agent PR by merging main into its branch (no rebase, no force-push).
#   qa/resolve_conflicts.sh <PR>          NO_PUSH=1 → stop before pushing · NO_POST=1 → no PR comment
#
# The conflict-resolver agent (trusted definition from this checkout) edits ONLY the conflicted files.
# This script decides whether the result is acceptable — "nothing lost" is checked by code:
#   every test name from BOTH sides exists in the result and passes · test count ≥ ours + theirs ·
#   no conflict markers · no other file touched · no new gate-weakening · qa/verify.sh PASS
set -uo pipefail

PR="${1:?usage: qa/resolve_conflicts.sh <pr-number>}"
MAIN="$(cd "$(dirname "$0")/.." && pwd)"
REPO="$(git -C "$MAIN" rev-parse --show-toplevel)"
export PATH="$HOME/.local/bin:/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin"
unset ANTHROPIC_API_KEY
export TORQE_VENV="$MAIN/.venv"
RUN="$MAIN/qa/runs/resolve-$PR-$(date +%Y-%m-%dT%H%M)"; mkdir -p "$RUN"; LOG="$RUN/run.log"
WT="$REPO/.claude/worktrees/resolve-$PR"
say()  { echo "[$(date +%T)] $*" | tee -a "$LOG"; }
cleanup() { [ -d "$WT" ] && git -C "$REPO" worktree remove --force "$WT" >>"$LOG" 2>&1; }
fail() { say "FAILED: $*"; cleanup; exit 1; }

# ---- 1. Preflight: only agent-owned branches, only when actually conflicting
gh pr view "$PR" --json state,headRefName,mergeable,title,body > "$RUN/pr.json" 2>>"$LOG" || fail "cannot read PR #$PR"
read -r STATE HEAD MERGEABLE < <(python3 -c "import json,sys; d=json.load(open(sys.argv[1])); print(d['state'], d['headRefName'], d['mergeable'])" "$RUN/pr.json")
[ "$STATE" = "OPEN" ] || fail "PR is $STATE"
[[ "$HEAD" == fix/* ]] || fail "branch $HEAD is not an agent branch (fix/*) — agents never push to other branches"
[ "$MERGEABLE" = "CONFLICTING" ] || fail "PR is $MERGEABLE, not CONFLICTING — nothing to resolve"

# ---- 2. Merge main into the PR branch in an isolated, detached worktree
cleanup
git -C "$REPO" fetch -q origin main "$HEAD" || fail "git fetch failed"
git -C "$REPO" worktree add -q --detach "$WT" "origin/$HEAD" >>"$LOG" 2>&1 || fail "worktree add failed"
cd "$WT" || fail "no worktree"
git -c user.name="$(git -C "$REPO" config user.name)" -c user.email="$(git -C "$REPO" config user.email)" \
    merge --no-ff --no-commit origin/main >>"$LOG" 2>&1
CONFLICTED=$(git diff --name-only --diff-filter=U)
[ -n "$CONFLICTED" ] || fail "merge produced no conflicts locally (GitHub may be stale) — nothing for the agent to do"
say "conflicted: $(echo $CONFLICTED)"
(cd web_torque/frontend && npm ci --silent >>"$LOG" 2>&1) || fail "npm ci failed"

# ---- 3. Save both sides; record every test name on each side (the "nothing lost" baseline)
for f in $CONFLICTED; do git show ":2:$f" > "$f.ours"; git show ":3:$f" > "$f.theirs"; done
test_names() {  # $1 = output json; remaining = test files (repo-relative) → collects fullName of every test
  local out=$1; shift; local rel=()
  for f in "$@"; do rel+=("${f#web_torque/frontend/}"); done
  (cd web_torque/frontend && npx vitest run "${rel[@]}" --reporter=json --outputFile="$out" >/dev/null 2>&1) || true
}
TESTS=$(echo "$CONFLICTED" | grep -E '\.test\.tsx?$' || true)
if [ -n "$TESTS" ]; then
  SIDE_FILES=()
  for f in $TESTS; do
    for side in ours theirs; do c="${f%.test.*}.__${side}__.test.${f##*.}"; cp "$f.$side" "$c"; SIDE_FILES+=("$c"); done
  done
  test_names "$RUN/baseline.json" "${SIDE_FILES[@]}"
  rm -f "${SIDE_FILES[@]}"
  python3 - "$RUN/baseline.json" > "$RUN/baseline-names.txt" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
for r in d.get("testResults", []):
    for a in r.get("assertionResults", []):
        print(a["fullName"])
PY
  say "baseline: $(wc -l < "$RUN/baseline-names.txt" | tr -d ' ') tests across both sides"
  [ -s "$RUN/baseline-names.txt" ] || fail "could not list the tests on either side — refusing to judge 'nothing lost'"
fi
# fingerprint every non-conflicted file the merge touched — the agent must not change them
git diff --cached --name-only | grep -vxF -f <(echo "$CONFLICTED") | while read -r f; do [ -f "$f" ] && shasum -a 256 "$f"; done > "$RUN/untouched.sha"

# ---- 4. The agent (trusted definition) resolves — edits allowed ONLY on the conflicted files
python3 "$MAIN/qa/lib/agent_def.py" "$MAIN/.claude/agents/conflict-resolver.md" conflict-resolver-trusted > "$RUN/agents.json" || fail "agent def"
EDIT_RULES=(); for f in $CONFLICTED; do EDIT_RULES+=("Edit(./${f#web_torque/})" "Write(./${f#web_torque/})"); done
gh pr view "$PR" --json title,body -q '"PR side: " + .title + "\n" + .body' > "$RUN/ours-intent.md" 2>/dev/null
git log --format='- %s' "$(git merge-base HEAD origin/main)"..origin/main | head -20 > "$RUN/theirs-intent.md"
cd "$WT/web_torque"
claude -p --model sonnet "Use the conflict-resolver-trusted agent (foreground). main has been merged into PR #$PR's branch and stopped on conflicts.
- Conflicted files (repo-relative; you are in web_torque/): $(echo $CONFLICTED)
- For each, both sides are saved next to it as <file>.ours (PR branch) and <file>.theirs (main).
- Intent of the PR side: $RUN/ours-intent.md · What main added meanwhile (commit list): $RUN/theirs-intent.md
Reply with the agent's final message verbatim." \
  --agents "$RUN/agents.json" \
  --allowedTools "Agent" "Read" "Grep" "Glob" "${EDIT_RULES[@]}" \
    "Bash(cd:*)" "Bash(npx vitest:*)" "Bash(qa/verify.sh:*)" "Bash(./qa/verify.sh:*)" "Bash(git diff:*)" "Bash(git status:*)" "Bash(tail:*)" "Bash(head:*)" \
  --disallowedTools "Bash(git add:*)" "Bash(git commit:*)" "Bash(git checkout:*)" "Bash(git reset:*)" "Bash(git merge:*)" "Bash(git stash:*)" \
    "Bash(git push:*)" "Bash(git rebase:*)" "Bash(gh:*)" "Bash(npm install:*)" "Bash(npm ci:*)" \
  --output-format json > "$RUN/resolver.json" 2>>"$LOG"
cd "$WT"
python3 - "$RUN/resolver.json" <<'PY' | tee -a "$LOG"
import json, sys
d = json.load(open(sys.argv[1])); den = d.get("permission_denials") or []
print(f"resolver: ${d.get('total_cost_usd',0):.2f}, {d.get('duration_ms',0)/1000:.0f}s, denials {len(den)}")
for x in den: print(f"  DENIED {x['tool_name']}: {str(x['tool_input'])[:140]}")
print(d.get("result", ""))
PY
RESULT=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1])).get('result',''))" "$RUN/resolver.json")
echo "$RESULT" | grep -q "CONFLICT NEEDS HUMAN" && fail "agent says a human must decide: $(echo "$RESULT" | grep 'CONFLICT NEEDS HUMAN')"
echo "$RESULT" | grep -q "RESOLVED" || fail "agent did not report RESOLVED"

# ---- 5. Independent checks
for f in $CONFLICTED; do grep -nE '^(<{7}|={7}|>{7})( |$)' "$f" >>"$LOG" && fail "conflict markers left in $f"; done
shasum -a 256 -c "$RUN/untouched.sha" >>"$LOG" 2>&1 || fail "agent changed a file that was not conflicted"
for f in $CONFLICTED; do
  for pat in 'eslint-disable' '@ts-ignore' '@ts-expect-error' '\.skip\(' '\.only\('; do
    n=$(grep -cE "$pat" "$f"); o=$(grep -cE "$pat" "$f.ours"); t=$(grep -cE "$pat" "$f.theirs")
    [ "$n" -le "$(( o > t ? o : t ))" ] || fail "new '$pat' in $f"
  done
done
if [ -n "$TESTS" ]; then
  test_names "$RUN/after.json" $TESTS
  python3 - "$RUN/baseline-names.txt" "$RUN/after.json" <<'PY' | tee -a "$LOG" || fail "tests were lost or fail after the merge (see $LOG)"
import json, sys
base = [l.strip() for l in open(sys.argv[1]) if l.strip()]
d = json.load(open(sys.argv[2]))
after = {a["fullName"]: a["status"] for r in d.get("testResults", []) for a in r.get("assertionResults", [])}
missing = [n for n in base if n not in after]
failing = [n for n, s in after.items() if s != "passed"]
print(f"nothing-lost check: {len(base)} tests before (both sides) · {len(after)} after · missing {len(missing)} · failing {len(failing)}")
for n in missing: print(f"  MISSING: {n}")
for n in failing: print(f"  FAILING: {n}")
sys.exit(0 if not missing and not failing and len(after) >= len(base) else 1)
PY
fi
rm -f $(for f in $CONFLICTED; do echo "$f.ours $f.theirs"; done)
(cd web_torque && qa/verify.sh >>"$LOG" 2>&1) || fail "qa/verify.sh FAILED after the merge (see $LOG)"
say "VERIFY: PASS"

# ---- 6. Commit the merge; normal push (history only grows — no force)
git add $CONFLICTED
git -c user.name="$(git -C "$REPO" config user.name)" -c user.email="$(git -C "$REPO" config user.email)" \
    commit -q -m "Merge main into $HEAD; resolve conflicts in $(echo $CONFLICTED | xargs -n1 basename | tr '\n' ' ')

Resolved by the conflict-resolver agent; runner verified: every test from both sides present
and passing, no other file touched, qa/verify.sh PASS.

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>" || fail "commit failed"
say "merge commit $(git rev-parse --short HEAD)"
if [ "${NO_PUSH:-0}" = "1" ]; then say "NO_PUSH=1 — not pushed (worktree kept at $WT)"; exit 0; fi
git push -q origin "HEAD:refs/heads/$HEAD" >>"$LOG" 2>&1 || fail "push failed (branch moved? not forcing)"
say "pushed to $HEAD"
if [ "${NO_POST:-0}" != "1" ]; then
  { echo "## 🔀 Conflicts with main resolved (agent)"; echo; echo "Merged \`main\` into this branch (no rebase, no force-push)."; echo
    echo '```'; echo "$RESULT" | sed -n '/RESOLVED/,$p'; echo '```'; echo
    grep "nothing-lost check" "$LOG" | sed 's/^/- /'; echo "- no conflict markers · no other file touched · no new eslint-disable/ts-ignore/skip/only · \`qa/verify.sh\` PASS"; echo
    echo "_The reviewer and browser verifier should re-run on the merged branch._"; } > "$RUN/comment.md"
  "$MAIN/qa/lib/gh_post.sh" comment "$PR" "$RUN/comment.md" >>"$LOG" 2>&1 && say "commented on PR #$PR"
fi
cleanup
echo "RESOLVED=$PR"
