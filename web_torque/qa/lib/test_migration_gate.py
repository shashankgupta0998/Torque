"""Rule tests for the migration-review report gate — run: python3 qa/lib/test_migration_gate.py  (no agents, $0)"""
import os, tempfile
from migration_gate import bad_citations, blocking_section, check_report, rulings, verdict

F = [{"id": "D1", "severity": "BLOCKING", "rule": "MIG-EMPTY-DOWNGRADE", "file": "m/018.py", "line": 20},
     {"id": "D2", "severity": "REVIEW", "rule": "DROP-COLUMN", "file": "m/018.py", "line": 14},
     {"id": "D3", "severity": "NOTE", "rule": "INDEX-NOT-CONCURRENT", "file": "m/018.py", "line": 16}]

def report(v="CHANGES REQUESTED", r1="BLOCKING", r2="SAFE", r3="NOTED", blocking="- D1 · `m/018.py:20` — downgrade() is empty → drop the column in downgrade()", why2="the column was added in 017 and never written (grep shows no writer)"):
    return f"""## 🗄️ Migration review — PR #9

**Verdict: {v}** — one line

### Deterministic findings
| # | Where | Rule | Ruling | Why |
|---|---|---|---|---|
| D1 | `m/018.py:20` | MIG-EMPTY-DOWNGRADE | {r1} | cannot roll back |
| D2 | `m/018.py:14` | DROP-COLUMN | {r2} | {why2} |
| D3 | `m/018.py:16` | INDEX-NOT-CONCURRENT | {r3} | small table |

### Findings
**BLOCKING**
{blocking}
**SHOULD-FIX**
- None
**NITS** (max 3)
- None

### Deploy notes
- None
"""

def test_good_report_passes():
    assert check_report(report(), F) == []
    assert verdict(report()) == "CHANGES REQUESTED"
    assert rulings(report())["D2"][0][0] == "SAFE" and len(blocking_section(report())) == 1

def test_deterministic_blocking_cannot_be_dropped_or_softened():
    bad = check_report(report(r1="SHOULD-FIX"), F)
    assert any("D1 is a deterministic BLOCKING" in b for b in bad), bad
    bad = check_report(report(r1="SAFE", v="SAFE TO MIGRATE", blocking="- None"), F)
    assert any("D1 is a deterministic BLOCKING" in b for b in bad) and any("SAFE TO MIGRATE but" in b for b in bad), bad
    missing = report().replace("| D1 | `m/018.py:20` | MIG-EMPTY-DOWNGRADE | BLOCKING | cannot roll back |\n", "")
    assert any("D1" in b and "no row" in b for b in check_report(missing, F))

def test_blocking_must_be_listed_for_the_fixer():
    bad = check_report(report(blocking="- `m/018.py:20` — downgrade() is empty"), F)
    assert any("D1 is BLOCKING but is not listed" in b for b in bad), bad
    bad = check_report(report(r2="BLOCKING"), F)
    assert any("D2 is BLOCKING but is not listed" in b for b in bad), "a REVIEW finding ruled BLOCKING must be listed too"
    ok = report(r2="BLOCKING", blocking="- D1 · `m/018.py:20` — empty downgrade\n- D2 · `m/018.py:14` — drops data with no backfill")
    assert check_report(ok, F) == []

def test_safe_verdict_is_impossible_with_any_blocking():
    assert any("SAFE TO MIGRATE but" in b for b in check_report(report(v="SAFE TO MIGRATE"), F))
    clean = [f for f in F if f["severity"] != "BLOCKING"]
    r = report(v="SAFE TO MIGRATE", blocking="- None").replace("| D1 | `m/018.py:20` | MIG-EMPTY-DOWNGRADE | BLOCKING | cannot roll back |\n", "")
    assert check_report(r, clean) == []
    r2 = r.replace("- None\n**SHOULD-FIX**", "- `m/018.py:3` — agent-found blocker\n**SHOULD-FIX**")
    assert any("SAFE TO MIGRATE but" in b for b in check_report(r2, clean)), "agent-found BLOCKING also forbids SAFE"
    assert any("CHANGES REQUESTED but" in b for b in check_report(r.replace("SAFE TO MIGRATE", "CHANGES REQUESTED"), clean))
    assert check_report(r.replace("SAFE TO MIGRATE", "NEEDS HUMAN"), clean) == [], "NEEDS HUMAN is always allowed"

def test_review_findings_need_a_ruling_and_a_reason():
    assert any("D2" in b and "ruling must be" in b for b in check_report(report(r2="NOTED"), F))
    assert any("D2" in b and "without a reason" in b for b in check_report(report(why2=""), F))
    assert any("D2" in b and "got none" in b for b in check_report(report(r2="probably fine"), F))

def test_format_rules():
    assert any("does not start" in b for b in check_report("Here is my review\n" + report(), F))
    assert any("verdict" in b for b in check_report(report(v="APPROVED"), F))
    two = report() + "\n**Verdict: NEEDS HUMAN** — second\n"
    assert any("verdict" in b for b in check_report(two, F)), "two verdict lines are not a verdict"
    extra = report().replace("| D3 |", "| D9 | `x.py:1` | X | NOTED | invented |\n| D3 |")
    assert any("D9 is not a deterministic finding" in b for b in check_report(extra, F))
    dup = report().replace("| D3 |", "| D2 | `m/018.py:14` | DROP-COLUMN | BLOCKING | changed my mind |\n| D3 |")
    assert any("D2 has 2 rows" in b for b in check_report(dup, F))
    assert check_report(report(v="SAFE TO MIGRATE", blocking="- None").split("### Deterministic")[0] + "### Findings\n**BLOCKING**\n- None\n", []) == [], "no deterministic findings → no table needed"

def test_citations_must_exist():
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(f"{d}/web_torque/migrations/versions")
        open(f"{d}/web_torque/migrations/versions/018_x.py", "w").write("a\n" * 30)
        open(f"{d}/web_torque/SPECS.md", "w").write("a\n" * 100)
        text = "`migrations/versions/018_x.py:20` and `web_torque/migrations/versions/018_x.py:5-9` and `018_x.py:30` and SPECS.md:99"
        assert bad_citations(text, d) == []
        assert bad_citations("`migrations/versions/018_x.py:31`", d) == ["migrations/versions/018_x.py:31 (file has 30 lines)"]
        assert bad_citations("`app/models/ghost.py:3`", d) == ["app/models/ghost.py:3 (file not found)"]
    with tempfile.TemporaryDirectory() as d:          # real layout: the PR worktree lives under .claude/worktrees/ (eval A run 1)
        wt = f"{d}/.claude/worktrees/migration-x"
        os.makedirs(f"{wt}/web_torque/migrations/versions"); os.makedirs(f"{wt}/web_torque/node_modules/x")
        open(f"{wt}/web_torque/migrations/versions/018_x.py", "w").write("a\n" * 30)
        open(f"{wt}/web_torque/node_modules/x/only_here.py", "w").write("a\n" * 30)
        assert bad_citations("`018_x.py:29`", wt) == [], "bare file name resolved even when the worktree path contains a dot-dir"
        assert bad_citations("`only_here.py:1`", wt) == ["only_here.py:1 (file not found)"], "node_modules is still skipped"


if __name__ == "__main__":
    tests = [(k, v) for k, v in list(globals().items()) if k.startswith("test_")]
    for name, fn in tests:
        fn(); print(f"ok  {name}")
    print(f"\n{len(tests)} passed")
