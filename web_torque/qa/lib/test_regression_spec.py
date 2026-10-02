"""Rule tests for the spec analysis + curation checks — run: python3 qa/lib/test_regression_spec.py  (no browser, no agents, $0)"""
import os
import regression_spec as rs

HERE = os.path.dirname(os.path.abspath(__file__))
REAL = open(os.path.join(HERE, "..", "browser", "specs", "issue-60-double-click-back.cjs")).read()   # the pr-verifier's reference spec

DURABLE = """// Regression guard for issue #60 (fixed by PR #62): double-clicking a CTA pushed two history entries.
module.exports = {
  name: 'issue-60: one Back after a double-click returns to the dashboard',
  account: 'customer',
  async run(t) {
    await t.goto('/customer/dashboard');
    await t.interaction('double-click Add Vehicle', page => page.getByRole('button', { name: 'Add Vehicle' }).first().dblclick(),
      { content: page => page.getByRole('heading', { name: /vehicles/i }) });
    t.expectPath('Add Vehicle lands on /customer/vehicles', '/customer/vehicles');
    await t.page.goBack();
    await t.page.waitForURL(u => u.pathname === '/customer/dashboard', { timeout: 3000 }).catch(() => {});
    t.expectPath('one Back after double-clicking Add Vehicle returns to the dashboard', '/customer/dashboard');
  },
};
"""
OTHER = """// Guards issue #58: error state when bookings fail.
module.exports = { name: 'x', account: 'customer', async run(t) {
  await t.goto('/customer/bookings');
  t.expect('bookings page shows error state with Retry', (await t.page.getByRole('alert').count()) > 0, { expected: 'alert' });
} };
"""

def test_facts_are_read_from_the_source():
    assert rs.routes(REAL) == ["/customer/dashboard", "/customer/search", "/customer/vehicles"]
    assert rs.account(REAL) == "customer" and rs.account("module.exports = { name: 'x' }") == "customer", "harness default"
    assert rs.assertion_names(REAL) == ["${button} lands on ${dest}", "one Back after double-clicking ${button} returns to the dashboard"]
    assert "Issue #60" in rs.header(REAL) and rs.header("module.exports = {}") == ""
    assert rs.selectors(DURABLE) == ["role:button:add vehicle", "role:heading:vehicles"]
    assert rs.selectors("p.getByText(/No bookings yet/i); p.locator('.animate-pulse'); p.getByRole('alert')") == ["css:.animate-pulse", "role:alert:", "text:no bookings yet"]

def test_routes_ignore_api_paths_and_comments():
    src = "// see /customer/ghost\nawait page.route('/api/v1/bookings', r => r.abort()); await t.goto('/customer/bookings');"
    assert rs.routes(src) == ["/customer/bookings"]

def test_duplicate_signals():
    suite = [{"id": "issue-60-double-click-back", "issues": [60], "shas": [rs.sha(REAL)], "src": DURABLE},
             {"id": "issue-58-error-state", "issues": [58], "shas": ["x"], "src": OTHER}]
    same = rs.duplicate_signals(REAL, 60, suite)
    assert same[0]["id"] == "issue-60-double-click-back" and same[0]["verdict"] == "identical", "byte-identical candidate"
    assert same[1]["verdict"] == "unrelated"
    variant = REAL.replace("Reference spec", "Variant")
    assert rs.duplicate_signals(variant, 60, suite)[0]["verdict"] == "same-issue", "different text, same issue"
    lookalike = rs.duplicate_signals(DURABLE.replace("#60", "#99"), 99, suite)[0]
    assert lookalike["verdict"] == "likely" and lookalike["selectors"] == 1.0, "another issue, but same page + same selectors"
    assert rs.duplicate_signals(OTHER, None, suite[:1])[0]["verdict"] == "unrelated"
    assert rs.duplicate_signals(REAL, 60, []) == [], "empty suite → nothing to compare"

def test_durable_spec_passes_and_the_verifier_spec_does_not():
    assert rs.durability_problems(DURABLE, 60) == []
    real = rs.durability_problems(REAL, 60)
    assert len(real) == 1 and "waitForTimeout" in real[0], real

def test_each_durability_rule():
    def bad(src, issue=60): return " | ".join(rs.durability_problems(src, issue))
    assert "hard-coded host" in bad(DURABLE.replace("t.goto('/customer/dashboard')", "t.page.goto('http://localhost:5273/customer/dashboard')"))
    assert "own login" in bad(DURABLE.replace("await t.goto", "await t.page.fill('input[type=password]', 'customer123!'); await t.goto"))
    assert "outside the browser" in bad("const fs = require('fs');\n" + DURABLE.replace("// Regression", "// Regression", 1)), "require() is not allowed"
    assert "position-based" in bad(DURABLE.replace(".first().dblclick()", ".nth(2).dblclick()"))
    assert "never fail" in bad(DURABLE.replace("t.expectPath('Add Vehicle lands on /customer/vehicles', '/customer/vehicles')", "t.expect('Add Vehicle lands', true)"))
    assert "no header comment" in bad(DURABLE.split("\n", 1)[1])
    assert "does not name the issue" in bad(DURABLE, issue=61)
    assert "not a harness account" in bad(DURABLE.replace("'customer'", "'superuser'"))
    assert "no t.expect" in bad("// #60\nmodule.exports = { name: 'x', account: 'customer', async run(t) { await t.goto('/customer/dashboard'); } };")
    assert rs.durability_problems("// waitForTimeout was removed, see #60\n" + DURABLE.split("\n", 1)[1], 60) == [], "a comment mentioning a forbidden word is fine"

REPORT = """## 🧪 Regression curation — issue-60 candidate

**Decision: PROMOTE** — guards a merged, user-visible fix; rewritten without hard waits.

| Field | Value |
|---|---|
| id | `issue-60-double-click-back` |
| proves | One Back press after double-clicking a dashboard CTA returns to the dashboard |
| reason | — |

### Assertions
| Original assertion | Guarded by |
|---|---|
| Add Vehicle lands on /customer/vehicles | same |
| one Back after double-clicking Add Vehicle returns to the dashboard | `Back after double-click on Add Vehicle returns to /customer/dashboard` |

### Rewrite
- replaced waitForTimeout(800) with waitForURL

---
_Automated curation by regression-curator._
"""

def test_parse_report():
    r = rs.parse_report(REPORT)
    assert r["decision"] == "PROMOTE" and r["fields"]["id"] == "issue-60-double-click-back" and r["fields"]["proves"].startswith("One Back")
    assert r["renames"] == {"Add Vehicle lands on /customer/vehicles": "Add Vehicle lands on /customer/vehicles",
                            "one Back after double-clicking Add Vehicle returns to the dashboard": "Back after double-click on Add Vehicle returns to /customer/dashboard"}
    m = rs.parse_report(REPORT.replace("**Decision: PROMOTE**", "**Decision: MERGE INTO issue-60-double-click-back**"))
    assert (m["decision"], m["target"]) == ("MERGE", "issue-60-double-click-back")
    assert rs.parse_report("I think we should promote it.")["decision"] is None
    quoted = "\n".join("> " + l if l else ">" for l in REPORT.splitlines())
    assert rs.parse_report(quoted) == r, "a report relayed as a blockquote parses the same"

SIG_EMPTY = []
SIG_SAME = [{"id": "issue-60-double-click-back", "verdict": "same-issue"}]

def test_decision_rules():
    r = rs.parse_report(REPORT)
    assert rs.decision_problems(r, SIG_EMPTY, "issue-60-double-click-back", []) == []
    assert "PROMOTE not allowed" in rs.decision_problems(r, SIG_SAME, "issue-60-double-click-back-2", ["issue-60-double-click-back"])[0], "one spec per issue"
    assert "id must be" in rs.decision_problems(r, SIG_EMPTY, "issue-60-other", [])[0], "the runner assigns the id"
    m = rs.parse_report(REPORT.replace("**Decision: PROMOTE**", "**Decision: MERGE INTO issue-61-ghost**"))
    assert "no such active spec" in rs.decision_problems(m, SIG_SAME, "x", ["issue-60-double-click-back"])[0]
    rej = REPORT.replace("**Decision: PROMOTE**", "**Decision: REJECT**")
    assert "needs a 'reason'" in rs.decision_problems(rs.parse_report(rej), SIG_SAME, "x", [])[0], "'—' is not a reason"
    dup = rs.parse_report(rej.replace("| reason | — |", "| reason | DUPLICATE of `issue-60-double-click-back` — adds nothing |"))
    assert rs.reject_reason(dup) == ("DUPLICATE", "issue-60-double-click-back") and rs.decision_problems(dup, SIG_SAME, "x", []) == []
    assert "no such spec" in rs.decision_problems(dup, SIG_EMPTY, "x", [])[0], "cannot be a duplicate of something that is not there"
    flaky = rs.parse_report(rej.replace("| reason | — |", "| reason | FAILS ON MAIN: the button does not exist |"))
    assert rs.decision_problems(flaky, SIG_EMPTY, "x", []) == []
    assert rs.decision_problems(rs.parse_report("no decision here"), SIG_EMPTY, "x", [])[0].startswith("no valid")
    short = rs.parse_report(REPORT.replace("One Back press after double-clicking a dashboard CTA returns to the dashboard", "works"))
    assert "'proves'" in rs.decision_problems(short, SIG_EMPTY, "issue-60-double-click-back", [])[0]

def test_only_the_one_spec_file_may_change():
    f = "qa/browser/regression/specs/issue-60-double-click-back.cjs"
    assert rs.tree_problems([f], "PROMOTE", f) == []
    assert "manifest.json" in rs.tree_problems([f, "qa/browser/regression/manifest.json"], "PROMOTE", f)[0], "the runner writes the manifest"
    assert "outside" in rs.tree_problems([f, "frontend/src/App.tsx"], "MERGE", f)[0]
    assert "was not written" in rs.tree_problems([], "PROMOTE", f)[0]
    assert rs.tree_problems([], "REJECT", None) == [] and "must change nothing" in rs.tree_problems([f], "REJECT", None)[0]

def A(name, expected=None): return {"name": name, "expected": expected, "pass": True}

def test_coverage_never_weakened():
    orig = [A("Add Vehicle lands on /customer/vehicles", "/customer/vehicles"), A("one Back returns to the dashboard", "/customer/dashboard")]
    assert rs.coverage_problems(orig, list(orig), {}) == [], "same names, same expected"
    assert "is not guarded" in rs.coverage_problems(orig, orig[:1], {})[0], "an assertion was dropped"
    renamed = [orig[0], A("Back returns to /customer/dashboard", "/customer/dashboard")]
    assert "is not guarded" in rs.coverage_problems(orig, renamed, {})[0], "renamed without declaring it"
    assert rs.coverage_problems(orig, renamed, {"one Back returns to the dashboard": "Back returns to /customer/dashboard"}) == []
    assert "does not assert" in rs.coverage_problems(orig, orig[:1], {"one Back returns to the dashboard": "ghost"})[0], "declared guard must exist at runtime"
    both = {"one Back returns to the dashboard": "Add Vehicle lands on /customer/vehicles"}
    assert any("two original assertions" in b for b in rs.coverage_problems(orig, orig[:1], both)), "one guard cannot stand in for two"
    moved = [orig[0], A("one Back returns to the dashboard", "/customer/vehicles")]
    assert "expected value changed" in rs.coverage_problems(orig, moved, {})[0], "the expected route may not be edited to make it pass"
    assert rs.coverage_problems(orig, orig + [A("extra")], {}) == [], "adding assertions is fine"
    assert "was removed" in rs.coverage_problems(orig[:1], orig[:1], {}, keep=["one Back returns to the dashboard"])[0], "MERGE may not drop what the existing spec guards"
    assert rs.coverage_problems(orig + orig, list(orig), {}) == [], "an original that repeats a name counts once"

if __name__ == "__main__":
    tests = [t for n, t in sorted(globals().items()) if n.startswith("test_")]
    for t in tests: t()
    print(f"all {len(tests)} regression-spec rules pass")
