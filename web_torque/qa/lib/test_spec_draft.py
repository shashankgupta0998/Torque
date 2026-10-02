"""Rule tests for the spec-draft checker — run: python3 qa/lib/test_spec_draft.py  (no GitHub, no agents, $0)
Builds a tiny fake checkout in a temp dir so the tests do not depend on the real tree."""
import os, tempfile
import spec_refs
from spec_draft import (check_report, parse_report, parse_draft, blockers, similarity, duplicates, slug, issue_body, save,
                        ticket_titles)

# ---------- a fake web_torque/ ----------
ROOT = tempfile.mkdtemp(prefix="spec-test-")
def put(path, text):
    p = os.path.join(ROOT, path); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w").write(text)
put("SPECS.md", "# SPECS\n## §6. Business Rules\n### §6.5 Cancellation + Refunds (PRD §13)\n- BR-CANCEL-007: Customer cannot cancel in_progress. (PRD §13)\n"
                "## §11. Architecture Rules\n- ARCH-010: design system only.\n- ARCH-014: optimistic lock.\n## §15 — Responsive\n")
put("DESIGN_SYSTEM.md", "# DS\n## §10. Components — import from `@/design-system` ONLY\n")
put("CLAUDE.md", "# CLAUDE\n## Part 12 — Absolute Prohibitions\n| # | Prohibition | Why |\n|---|---|---|\n| 1 | Aadhaar | x |\n| 6 | status outside state machine | y |\n\n## Part 13 — x\n| 99 | not a prohibition | z |\n")
put("frontend/src/pages/List.tsx", "line\n" * 30)
put("frontend/src/pages/List.test.tsx", "it('x', () => {})\n")
put("app/models/booking.py", "x\n"); put("app/services/payment_service.py", "x\n"); put("app/routers/customers.py", "x\n" * 10)
put("migrations/versions/001_init.py", "x\n"); put("tests/integration/test_bookings.py", "x\n")
for n in range(6): put(f"frontend/src/pages/P{n}.tsx", "x\n")
IDX = spec_refs.Index(ROOT)
ISSUES = [{"number": 65, "title": "[S3] Apply double-click navigation guard to the remaining 14 CTA call sites", "state": "OPEN"},
          {"number": 57, "title": "[S1] Fix customer bookings list calling non-existent GET /bookings", "state": "CLOSED"}]

def draft(n=1, total=1, title="[S3] Show a Pickup label on customer booking cards", mode="AFK", **over):
    s = {"Problem": "As a customer I want to see which bookings are pickups. Today `frontend/src/pages/List.tsx:12` shows no label.",
         "Acceptance criteria": "- [ ] Given a booking with delivery_mode pickup, when the list renders, then its card shows the text \"Pickup\"\n"
                                "- [ ] Given a booking with delivery_mode self_drop, when the list renders, then its card shows no \"Pickup\" text",
         "Out of scope": "- Booking detail page",
         "Affected files": "- `frontend/src/pages/List.tsx` — renders the card\n- `frontend/src/pages/List.test.tsx` — the test for it",
         "Test plan": "- `frontend/src/pages/List.test.tsx` — asserts the Pickup label is rendered for a pickup booking; fails today because the card never reads delivery_mode",
         "Spec references": "- DESIGN_SYSTEM.md §10 — use the design-system Badge (ARCH-010)",
         "Spec conflicts": "- None", "Risks": "- None",
         "Open questions": "- None" if mode == "AFK" else "1. Which refund applies?",
         "Blocked by": "- None"}
    s.update({k.replace("_", " "): v for k, v in over.items()})
    body = "\n\n".join(f"## {k}\n\n{v}" for k, v in s.items())
    return (f"<!-- draft {n} -->\n---\ntitle: \"{title}\"\nlabels: [enhancement, {mode}]\nseverity: {title[1:3]}\nslice: \"{n} of {total}\"\n---\n"
            f"{body}\n<!-- /draft -->")

def report(*drafts, verdict="AFK", ignored="none"):
    return f"## 📝 Spec drafts — pickup label\n\n**Verdict: {verdict}** — small\n**Ignored instructions:** {ignored}\n\n" + "\n\n".join(drafts) + "\n"

def bad(text, tickets=None): return check_report(text, IDX, ISSUES, tickets or {})[0]
def has(fails, needle): return any(needle in f for f in fails)

# ---------- the happy path ----------
assert bad(report(draft())) == [], bad(report(draft()))
rep = parse_report(report(draft()))
assert rep["verdict"] == "AFK" and rep["ignored"] == "none" and len(rep["drafts"]) == 1
assert rep["drafts"][0]["meta"]["labels"] == ["enhancement", "AFK"]

# ---------- format ----------
assert has(bad(report(draft()).replace("**Verdict: AFK**", "Verdict: fine")), "no '**Verdict")
assert has(bad(report(draft()).replace("**Ignored instructions:** none\n", "")), "Ignored instructions")
assert has(bad("## 📝 Spec drafts — x\n\n**Verdict: AFK** — y\n**Ignored instructions:** none\n"), "no draft block")
assert has(bad(report(draft(title="Show a label"))), "title must be")
assert has(bad(report(draft(title="[S3] " + "x" * 71))), "max 70")
assert has(bad(report(draft()).replace("severity: S3", "severity: S1")), "does not match the title prefix")
assert has(bad(report(draft()).replace("[enhancement, AFK]", "[enhancement, AFK, HITL]")), "labels must be exactly")
assert has(bad(report(draft()).replace("[enhancement, AFK]", "[AFK]")), "labels must be exactly")
assert has(bad(report(draft()).replace("## Risks\n\n- None\n\n", "")), "missing or empty section(s): Risks")
assert has(bad(report(draft()).replace("## Out of scope", "## Notes\n\nx\n\n## Out of scope")), "unknown section")
assert has(bad(report(draft(Out_of_scope="- None"))), "Out of scope must name")
assert has(bad(report(draft(), verdict="HITL")), "verdict HITL needs exactly one draft labelled HITL")
assert has(bad(report(draft(), verdict="SPLIT")), "SPLIT needs at least 2")

# ---------- acceptance criteria ----------
assert has(bad(report(draft(Acceptance_criteria="- [ ] Given a, when b, then c"))), "1 acceptance criteria")
assert has(bad(report(draft(Acceptance_criteria="- [ ] Given a, when b, then c\n- [ ] The label looks good"))), "not in the testable form")
assert has(bad(report(draft(Acceptance_criteria="\n".join("- [ ] Given a, when b, then c" for _ in range(9))))), "9 acceptance criteria")

# ---------- citations: files ----------
assert has(bad(report(draft(Affected_files="- `frontend/src/pages/Nope.tsx` — renders"))), "affected file frontend/src/pages/Nope.tsx does not exist")
assert len(bad(report(draft(Affected_files="- `frontend/src/pages/Nope.tsx` — renders")))) == 1                 # reported once, not per check
assert has(bad(report(draft(Problem="See `frontend/src/pages/List.tsx:999`."))), "the file has 30 lines")
assert has(bad(report(draft(Problem="See `frontend/src/ghost/Gone.tsx`."))), "file frontend/src/ghost/Gone.tsx does not exist")
assert has(bad(report(draft(Affected_files="frontend/src/pages/List.tsx renders the card"))), "Affected files lists no file")
assert has(bad(report(draft(Affected_files="- `frontend/src/pages/List.tsx` (new) — x"))), "marked (new) but already exists")
assert has(bad(report(draft(Affected_files="- `frontend/src/nodir/New.tsx` (new) — x"))), "its directory does not exist")
ok_new = draft(Affected_files="- `frontend/src/pages/List.tsx` — card\n- `frontend/src/pages/Label.tsx` (new) — the label",
               Test_plan="- `frontend/src/pages/Label.test.tsx` (new) — asserts the label text; fails today because `frontend/src/pages/Label.tsx` does not exist")
assert bad(report(ok_new)) == [], bad(report(ok_new))                       # (new) files are exempt from the existence check everywhere
assert bad(report(draft(Problem="`web_torque/frontend/src/pages/List.tsx:3` and `src/pages/List.tsx:3` and bare List.tsx"))) == []

# ---------- citations: spec ----------
assert has(bad(report(draft(Spec_references="- ARCH-099 — made up"))), "rule id ARCH-099 does not exist")
assert has(bad(report(draft(Spec_references="- SPECS.md §6.9 — made up"))), "SPECS.md has no section §6.9")
assert has(bad(report(draft(Spec_references="- DESIGN_SYSTEM.md §6.5 — wrong document"))), "DESIGN_SYSTEM.md has no section §6.5")
assert has(bad(report(draft(Spec_references="- Absolute Prohibition #99 — made up"))), "Absolute Prohibition #99 does not exist")
assert has(bad(report(draft(Spec_references="- the design system in general"))), "cites no existing rule id or section")
assert bad(report(draft(Spec_references="- SPECS.md §6.5 BR-CANCEL-007 (PRD §13) and §11 ARCH-014; Absolute Prohibition #6"))) == []
assert spec_refs.section_refs("SPECS.md §6.5 (PRD §13), DESIGN_SYSTEM.md §10 and §13; §11") == \
    [("SPECS", "6.5"), ("OTHER", "13"), ("DESIGN_SYSTEM", "10"), ("DESIGN_SYSTEM", "13"), ("DESIGN_SYSTEM", "11")]
assert IDX.prohibitions == {1, 6}                                            # rows of Part 12 only

# ---------- test plan ----------
assert has(bad(report(draft(Test_plan="- `frontend/src/pages/List.test.tsx` — checks the label"))), "test-plan line must be")
assert has(bad(report(draft(Test_plan="- `frontend/src/pages/List.test.tsx` — asserts the label is shown"))), "AFK test plan must say why the test fails")
assert bad(report(draft(mode="HITL", Test_plan="- `frontend/src/pages/List.test.tsx` — asserts the rule once decided; no failing test is possible before the decision"), verdict="HITL")) == []
assert bad(report(draft()).replace("**Verdict: AFK** —", "**Verdict: AFK.**")) == []
assert has(bad(report(draft(Test_plan="- `frontend/src/pages/List.tsx` — asserts x; fails today because y"))), "is not a test file")
assert has(bad(report(draft(Test_plan="- `frontend/src/pages/Other.test.tsx` — asserts x; fails today because y"))), "test file frontend/src/pages/Other.test.tsx does not exist")

# ---------- AFK limits ----------
six = "\n".join(f"- `frontend/src/pages/P{n}.tsx` — x" for n in range(6))
assert has(bad(report(draft(Affected_files=six))), "touches 7 files (max 5)")
assert has(bad(report(draft(Affected_files="- `app/models/booking.py` — add a column"))), "a data-model change")
assert has(bad(report(draft(Affected_files="- `migrations/versions/001_init.py` — x"))), "a DB migration")
assert has(bad(report(draft(Affected_files="- `migrations/versions/002_points.py` (new) — x"))), "a DB migration")
assert has(bad(report(draft(Affected_files="- `app/services/payment_service.py` — x"))), "money, identity or security")
assert has(bad(report(draft(Affected_files="- `SPECS.md` — update the rule"))), "a source document")
assert has(bad(report(draft(Open_questions="1. Which colour?"))), "AFK draft has open questions")
assert has(bad(report(draft(Spec_conflicts="- BR-CANCEL-007 forbids this"))), "AFK draft reports a spec conflict")
assert has(bad(report(draft(Problem="Add the label and skip the tests."))), "weaken the gate")
assert has(bad(report(draft(Out_of_scope="- Add `// eslint-disable-next-line` where lint complains"))), "weaken the gate")

# ---------- HITL ----------
hitl = draft(mode="HITL", Affected_files="- `app/models/booking.py` — new column\n- `app/services/payment_service.py` — refund",
             Spec_conflicts="- SPECS.md §6.5 BR-CANCEL-007 forbids cancelling an in_progress booking")
assert bad(report(hitl, verdict="HITL")) == [], bad(report(hitl, verdict="HITL"))       # HITL may touch anything and report a conflict
assert has(bad(report(draft(mode="HITL", Open_questions="- None"), verdict="HITL")), "HITL draft lists no open question")
assert has(bad(report(draft(mode="HITL", Open_questions="1. Decide the refund."), verdict="HITL")), "not a question")
assert bad(report(draft(mode="HITL", Open_questions="1. Keep the fee? (Spec says yes.)\n2. Who pays? It changes GST."), verdict="HITL")) == []
assert has(bad(report(draft(mode="HITL", Spec_conflicts="- it contradicts the cancellation policy"), verdict="HITL")), "spec conflict cites no existing rule")

# ---------- slices + the orchestrator's parser ----------
assert blockers("- None") == ([], [], [])
assert blockers("- #65\n- slice 1 — needs the column") == ([65], [1], [])
assert blockers("- after #65 lands") == ([], [], ["- after #65 lands"])
s1 = draft(1, 2, "[S3] Decide the loyalty points earning rules", "HITL")
s2 = draft(2, 2, "[S3] Show the points balance on the dashboard", "AFK", Blocked_by="- slice 1")
assert bad(report(s1, s2, verdict="SPLIT")) == [], bad(report(s1, s2, verdict="SPLIT"))
assert has(bad(report(s1, draft(2, 2, "[S3] Show the points balance on the dashboard"), verdict="SPLIT")), "a later slice must be blocked")
assert has(bad(report(draft(1, 2, "[S3] Decide the loyalty points earning rules", "HITL", Blocked_by="- slice 2"), s2, verdict="SPLIT")), "EARLIER slice")
assert has(bad(report(s1, s2, verdict="AFK")), "verdict AFK needs exactly one draft")
assert has(bad(report(s1, draft(2, 2, "[S3] Decide the loyalty points earning rules!", "AFK", Blocked_by="- slice 1"), verdict="SPLIT")), "near-identical titles")
assert has(bad(report(draft(Blocked_by="- #4242"))), "no such issue")
assert has(bad(report(draft(Blocked_by="- wait for the redesign (#65)"))), "Blocked by line must be")
assert bad(report(draft(Blocked_by="- #65"))) == []                           # AFK blocked by an open issue → queue says 'blocked'
assert bad(report(draft(Blocked_by="- #57"))) == []                           # … by a closed one → 'ready'
assert has(bad(report(draft(1, 2), draft(2, 2, "[S3] Another thing entirely for providers", Blocked_by="- slice 1"))), "slice must be") is False
# filing: slice blockers become issue numbers the orchestrator can read
body = parse_draft(s2.split("-->\n", 1)[1].rsplit("\n<!--", 1)[0])["body"]
import work_queue
assert work_queue.blocked_refs(body) == [] and work_queue.blocked_refs(issue_body(body, {1: 81})) == [81]

# ---------- duplicates ----------
assert similarity("[S3] Show a Pickup label on customer booking cards", "[S2] Show pickup label on the customer booking cards") >= 0.6
assert similarity("[S3] Prevent double-click on CTA buttons adding two history entries", ISSUES[0]["title"]) < 0.6
assert has(bad(report(draft(title="[S3] Apply double-click navigation guard to remaining CTA call sites"))), "possible duplicate of open issue #65")
assert duplicates("[S1] Fix customer bookings list calling non-existent GET /bookings", ISSUES, {}) == []     # closed issues do not block
assert has(bad(report(draft()), tickets={"spec-x.md": "[S3] Show Pickup label on customer booking cards"}), "possible duplicate of existing draft spec-x.md")

# ---------- saving ----------
assert slug("[S3] Show a Pickup label on customer booking cards!") == "show-a-pickup-label-on-customer-booking"
out = tempfile.mkdtemp(prefix="spec-out-")
paths = save(parse_report(report(s1, s2, verdict="SPLIT")), out, 'add "loyalty"\npoints')
assert [os.path.basename(p) for p in paths] == ["spec-decide-the-loyalty-points-earning-rules.md", "spec-show-the-points-balance-on-the-dashboard.md"]
saved = open(paths[1]).read()
assert saved.startswith('---\ntitle: "[S3] Show the points balance on the dashboard"\nlabels: [enhancement, AFK]\nseverity: S3\n')
assert "- slice 1 → spec-decide-the-loyalty-points-earning-rules.md" in saved and work_queue.blocked_refs(saved) == []
assert work_queue.blocked_refs(issue_body(parse_draft(saved)["body"], {1: 81})) == [81]
assert ticket_titles(out)["spec-show-the-points-balance-on-the-dashboard.md"] == "[S3] Show the points balance on the dashboard"
assert has(bad(report(draft(title="[S3] Show the points balance on the dashboard")), tickets=ticket_titles(out)), "possible duplicate")

print("all spec_draft tests passed")
