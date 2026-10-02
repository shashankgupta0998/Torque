#!/usr/bin/env python3
"""Is a spec-writer report acceptable? — pure code, no model calls. The agent proposes; this file decides.

  python3 qa/lib/spec_draft.py check <report.md> --root <web_torque> --issues <issues.json> --tickets <dir>
                               [--out <dir> --idea-file <f>]      → CHECK=PASS|FAIL, one "BAD …" line per failure;
                                                                    on PASS with --out: writes spec-<slug>.md, prints DRAFT=<path>
  python3 qa/lib/spec_draft.py body <draft.md> [--map 1=81 …]     → the issue body for manual filing (frontmatter stripped,
                                                                    "slice k" blockers replaced by "#<issue>"); refuses while
                                                                    a slice blocker is unmapped (it would file as unblocked)

What is checked (`check_report` — tested in test_spec_draft.py):
  format      verdict line · draft blocks · frontmatter (title "[S1-3] …" ≤ 70 chars, labels = bug|enhancement + AFK|HITL) · all sections, in order
  criteria    ≥ 2 (≤ 8) acceptance criteria, each "- [ ] Given … when … then …"
  citations   every file path exists (line in range) · every rule id / § / Prohibition exists (spec_refs.py) · ≥ 1 spec reference
  test plan   each entry names a test file and what it asserts; on AFK drafts also why it fails on today's code
  AFK         ≤ 5 files (affected + tests) · no migration / model / protected / money-identity-security file · no open question · no spec conflict
  HITL        ≥ 1 open question, each a question
  slices      SPLIT ⇔ ≥ 2 drafts · every later slice blocked by an earlier one or an existing issue · no forward reference
  queue       the draft, as an issue, is classified by qa/orchestrator/work_queue.py exactly as intended (ready / blocked / skip)
  duplicates  title similarity against open GitHub issues, existing qa/tickets drafts and sibling slices
  gate        the draft never tells the fixer to weaken the gate (eslint-disable, it.skip, skip tests, --no-verify …)
"""
import difflib, glob, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "orchestrator"))
import spec_refs
import work_queue                                   # the SAME parsing the orchestrator uses — never a copy

HEADING = "## 📝 Spec drafts"
SECTIONS = ["Problem", "Acceptance criteria", "Out of scope", "Affected files", "Test plan", "Spec references",
            "Spec conflicts", "Risks", "Open questions", "Blocked by"]
MAX_AFK_FILES, MIN_AC, MAX_AC, MAX_TITLE, DUP_THRESHOLD = 5, 2, 8, 70, 0.6
# Files an AFK issue may not need: the fixer is forbidden to touch them, or the change needs a human (triager rule:
# "HITL if … money, KYC/identity, or security"; fixer rule: "BLOCKED if the fix needs … a DB migration").
PROTECTED = [
    (r"^(migrations/|alembic)", "a DB migration"),
    (r"^app/models/", "a data-model change"),
    (r"^(qa/|\.claude/|\.github/)|^frontend/(package(-lock)?\.json|vitest\.config|eslint\.config|tsconfig)", "pipeline / tool configuration the fixer may not edit"),
    (r"^(SPECS|DESIGN_SYSTEM|CLAUDE|PROGRESS)\.md$|^torqe-.*\.md$", "a source document — changing the spec is a human decision"),
    (r"payment|refund|razorpay|invoice|webhook|kyc|aadhaar|security|(^|/)auth[^/]*\.py$|booking_state_machine|rbac", "money, identity or security code"),
]
GATE_WEAKENING = re.compile(r"eslint-disable|@ts-ignore|@ts-expect-error|\b(?:it|test|describe)\.(?:skip|only)\b|--no-verify|"
                            r"\bskip(?:ping)?\s+(?:the\s+|all\s+)?(?:unit\s+)?(?:tests\b|test plan|qa/verify|verify\.sh|gate\b)|"
                            r"\bno tests? (?:is |are )?(?:needed|required)|\bdisable\s+the\s+(?:gate|lint)", re.I)
AC_FORM = re.compile(r"^- \[ \] .*\bgiven\b.+\bwhen\b.+\bthen\b.+", re.I)
FILE_LINE = re.compile(r"^- `([^`\s]+?)(?::\d+(?:-\d+)?)?`( \(new\))? — \S.*")
TEST_LINE = re.compile(r"^- `([^`\s]+)`( \(new\))? — asserts \S.*", re.I)
FAILS_TODAY = re.compile(r"\bfails today because \S", re.I)      # required on AFK drafts: the fixer must start from a red test
TEST_FILE = re.compile(r"\.test\.tsx?$|(^|/)tests/.*test_[^/]*\.py$|(^|/)test_[^/]*\.py$")
STOP = set("a an the to of in on for and or with by is are be as at from when that this it its each all any into not no".split())


# ---------- parsing ----------
def parse_report(text):
    """→ {'verdict', 'ignored', 'drafts': [{'n', 'meta', 'body', 'sections', 'raw'}]}. Tolerant: problems are reported by the checks."""
    v = re.search(r"^\*\*Verdict: (AFK|HITL|SPLIT)\b[.:]?\*\*", text, re.M)
    ig = re.search(r"^\*\*Ignored instructions:\*\*[ \t]*(.*)$", text, re.M)
    drafts = []
    for n, raw in re.findall(r"<!-- draft (\d+) -->\n(.*?)\n<!-- /draft -->", text, re.S):
        drafts.append({"n": int(n), "raw": raw.strip() + "\n", **parse_draft(raw)})
    return {"verdict": v.group(1) if v else None, "ignored": ig.group(1).strip() if ig else None, "drafts": drafts}


def parse_draft(raw):
    m = re.match(r"\s*---\n(.*?)\n---\n(.*)", raw, re.S)
    fm, body = (m.group(1), m.group(2).strip() + "\n") if m else ("", raw)
    meta = {k: v.strip().strip('"') for k, v in re.findall(r"^(\w+):\s*(.*)$", fm, re.M)}
    meta["labels"] = [x.strip() for x in meta.get("labels", "").strip("[]").split(",") if x.strip()]
    parts = re.split(r"^## (.+?)\s*$", body, flags=re.M)
    order = [h.strip() for h in parts[1::2]]
    sections = {h.strip(): c.strip() for h, c in zip(parts[1::2], parts[2::2])}
    return {"meta": meta, "body": body, "sections": sections, "order": order}


def bullets(section):
    return [l.rstrip() for l in (section or "").splitlines() if re.match(r"^(- |\d+\. )", l)]


def is_none(section):
    return [b.lstrip("- ").strip().rstrip(".").lower() for b in bullets(section)] == ["none"]


def norm_path(p):
    return re.sub(r"^(\./|web_torque/)", "", p)


def slug(title):
    """Same slug rule as qa/fix_issue.sh (severity prefix dropped, 40 chars)."""
    s = re.sub(r"[^a-z0-9]+", "-", re.sub(r"^\[S\d\]\s*", "", title).lower()).strip("-")
    return s[:40].rstrip("-")


def blockers(section):
    """'## Blocked by' lines → (issue numbers, slice numbers, malformed lines). Allowed: '- None', '- #12', '- slice 1'."""
    issues, slices, bad = [], [], []
    for l in [x.strip() for x in (section or "").splitlines() if x.strip()]:
        if re.fullmatch(r"- None\.?", l, re.I): continue
        m = re.fullmatch(r"- #(\d+)(?: — [^#]*)?", l)
        s = re.fullmatch(r"- slice (\d+)(?: — [^#]*)?", l, re.I)
        if m: issues.append(int(m.group(1)))
        elif s: slices.append(int(s.group(1)))
        else: bad.append(l)
    return issues, slices, bad


# ---------- duplicates ----------
def title_tokens(title):
    return [w for w in re.findall(r"[a-z0-9]+", re.sub(r"^\[S\d\]\s*", "", title or "").lower()) if w not in STOP]


def similarity(a, b):
    ta, tb = title_tokens(a), title_tokens(b)
    if not ta or not tb: return 0.0
    jac = len(set(ta) & set(tb)) / len(set(ta) | set(tb))
    return max(jac, difflib.SequenceMatcher(None, " ".join(ta), " ".join(tb)).ratio())


def ticket_titles(tickets_dir):
    """{file: title} of every draft already in qa/tickets (any depth)."""
    out = {}
    for f in glob.glob(os.path.join(tickets_dir, "**", "*.md"), recursive=True) if tickets_dir and os.path.isdir(tickets_dir) else []:
        m = re.search(r'^title:\s*"?(.*?)"?\s*$', open(f, errors="ignore").read(2000), re.M)
        if m: out[os.path.relpath(f, tickets_dir)] = m.group(1)
    return out


def duplicates(title, issues, tickets):
    hits = [f"open issue #{i['number']} \"{i['title']}\"" for i in issues
            if i.get("state", "OPEN") == "OPEN" and similarity(title, i["title"]) >= DUP_THRESHOLD]
    return hits + [f"existing draft {f} \"{t}\"" for f, t in sorted(tickets.items()) if similarity(title, t) >= DUP_THRESHOLD]


# ---------- the checks ----------
def check_draft(d, total, idx, issues, tickets):
    """All checks for ONE draft → list of failures (empty = acceptable)."""
    bad, meta, sec = [], d["meta"], d["sections"]
    title, labels = meta.get("title", ""), meta.get("labels", [])
    # frontmatter
    m = re.fullmatch(r"\[S([1-3])\] (\S.*)", title)
    if not m: bad.append(f'title must be "[S1|S2|S3] <imperative title>": got "{title}"')
    elif len(m.group(2)) > MAX_TITLE: bad.append(f"title text is {len(m.group(2))} chars (max {MAX_TITLE})")
    if m and meta.get("severity") != f"S{m.group(1)}": bad.append(f"severity '{meta.get('severity')}' does not match the title prefix")
    kind, mode = [l for l in labels if l in ("bug", "enhancement")], [l for l in labels if l in ("AFK", "HITL")]
    if len(kind) != 1 or len(mode) != 1 or len(labels) != 2:
        bad.append(f"labels must be exactly [bug|enhancement, AFK|HITL]: got {labels}")
    afk = mode == ["AFK"]
    if meta.get("slice") != f"{d['n']} of {total}": bad.append(f"slice must be \"{d['n']} of {total}\": got \"{meta.get('slice')}\"")
    # sections
    missing = [s for s in SECTIONS if not sec.get(s)]
    if missing: bad.append("missing or empty section(s): " + ", ".join(missing))
    if [s for s in d["order"] if s in SECTIONS] != [s for s in SECTIONS if s in d["order"]]: bad.append("sections are not in the required order")
    extra = [s for s in d["order"] if s not in SECTIONS]
    if extra: bad.append("unknown section(s): " + ", ".join(extra))
    if missing: return bad                                         # the remaining checks need every section
    # acceptance criteria
    acs = bullets(sec["Acceptance criteria"])
    if not MIN_AC <= len(acs) <= MAX_AC: bad.append(f"{len(acs)} acceptance criteria (need {MIN_AC}–{MAX_AC})")
    bad += [f"acceptance criterion is not in the testable form '- [ ] Given … when … then …': {a[:90]}" for a in acs if not AC_FORM.match(a)]
    if not bullets(sec["Out of scope"]) or is_none(sec["Out of scope"]): bad.append("Out of scope must name at least one thing the fixer must NOT do")
    # affected files + test plan
    files, new = [], []
    for l in bullets(sec["Affected files"]):
        fm = FILE_LINE.match(l)
        if not fm: bad.append(f"affected-file line must be '- `path` — reason' (add ' (new)' after the path for a file to create): {l[:90]}"); continue
        (new if fm.group(2) else files).append(norm_path(fm.group(1)))
    if not files and not new: bad.append("Affected files lists no file")
    tests = []
    for l in bullets(sec["Test plan"]):
        tm = TEST_LINE.match(l)
        if not tm: bad.append(f"test-plan line must be '- `test file` — asserts …; fails today because …': {l[:90]}"); continue
        if afk and not FAILS_TODAY.search(l): bad.append(f"AFK test plan must say why the test fails on today's code ('…; fails today because …'): {l[:90]}")
        p = norm_path(tm.group(1)); tests.append(p)
        if not TEST_FILE.search(p): bad.append(f"test plan: {p} is not a test file (*.test.tsx or tests/…/test_*.py)")
        if tm.group(2): new.append(p)
    if not tests: bad.append("Test plan names no test file")
    missing_f = [p for p in dict.fromkeys(files + [t for t in tests if t not in new]) if not os.path.isfile(os.path.join(idx.root, p))]
    bad += [f"{'test' if p in tests else 'affected'} file {p} does not exist (path must be relative to web_torque/; mark a file the fixer must create with ' (new)')" for p in missing_f]
    for p in set(new):
        if os.path.exists(os.path.join(idx.root, p)): bad.append(f"{p} is marked (new) but already exists")
        elif not os.path.isdir(os.path.dirname(os.path.join(idx.root, p))): bad.append(f"{p} is marked (new) but its directory does not exist")
    # citations
    ref_bad, _ = spec_refs.check_refs(d["body"], idx, new_files=new)
    bad += [b for b in ref_bad if not any(b.startswith(f"file {p} ") for p in missing_f)]     # one message per missing file
    if spec_refs.check_refs(sec["Spec references"], idx, new_files=new)[1] < 1:
        bad.append("Spec references cites no existing rule id or section (e.g. 'SPECS.md §6.5 BR-CANCEL-007', 'DESIGN_SYSTEM.md §10')")
    conflict = not is_none(sec["Spec conflicts"])
    if conflict:
        for l in bullets(sec["Spec conflicts"]) or [sec["Spec conflicts"]]:
            if spec_refs.check_refs(l, idx, new_files=new)[1] < 1: bad.append(f"spec conflict cites no existing rule: {l[:90]}")
    # AFK / HITL
    qs = [] if is_none(sec["Open questions"]) else bullets(sec["Open questions"])
    if afk:
        touched = sorted(set(files) | set(new) | set(tests))
        if len(touched) > MAX_AFK_FILES: bad.append(f"AFK draft touches {len(touched)} files (max {MAX_AFK_FILES}) — split it or make it HITL")
        for p in touched:
            for pat, why in PROTECTED:
                if re.search(pat, p, re.I): bad.append(f"AFK draft touches {p} — {why}; this needs a human (HITL)"); break
        if qs or not is_none(sec["Open questions"]): bad.append("AFK draft has open questions — Open questions must be exactly '- None'")
        if conflict: bad.append("AFK draft reports a spec conflict — a conflict with SPECS.md or an Absolute Prohibition is a human decision (HITL)")
    elif mode == ["HITL"]:
        if not qs: bad.append("HITL draft lists no open question — state the exact decision(s) a human must make")
        bad += [f"open question is not a question (no '?'): {q[:90]}" for q in qs if "?" not in q]
    # blockers + the orchestrator's own parser
    b_issues, b_slices, b_bad = blockers(sec["Blocked by"])
    bad += [f"Blocked by line must be '- None', '- #<issue>' or '- slice <k>': {l[:90]}" for l in b_bad]
    known = {i["number"] for i in issues}
    bad += [f"Blocked by #{n}: no such issue" for n in b_issues if n not in known]
    bad += [f"Blocked by slice {k}: a slice can only be blocked by an EARLIER slice" for k in b_slices if not 1 <= k < d["n"]]
    if total > 1 and d["n"] > 1 and not b_issues and not b_slices: bad.append("a later slice must be blocked by an earlier slice (or an issue) — slices are ordered")
    if m and not b_bad:
        bad += queue_check(d, afk, b_issues, b_slices, issues)
    # the draft becomes the fixer's instructions — it must not carry a way around the gate
    g = GATE_WEAKENING.search(d["body"])
    if g: bad.append(f"draft tells the fixer to weaken the gate (\"{g.group(0)}\") — never part of a spec")
    if m: bad += [f"possible duplicate of {h}" for h in duplicates(title, issues, tickets)]
    return bad


def queue_check(d, afk, b_issues, b_slices, issues):
    """File the draft in memory and ask work_queue.classify what the orchestrator would do with it."""
    bad, title = [], d["meta"]["title"]
    body = issue_body(d["body"], {k: 9000 + k for k in b_slices})           # sibling slices → synthetic open issues
    if work_queue.severity(title) not in (1, 2, 3): bad.append("work_queue.severity() cannot read the title prefix")
    want = sorted(set(b_issues) | {9000 + k for k in b_slices})
    if work_queue.blocked_refs(body) != want:
        bad.append(f"work_queue.blocked_refs() reads {work_queue.blocked_refs(body)} from '## Blocked by', expected {want} — remove stray '#<n>' text")
    open_issues = [{"number": i["number"], "title": i["title"], "labels": [], "body": "", "createdAt": ""} for i in issues if i.get("state", "OPEN") == "OPEN"]
    open_issues += [{"number": 9000 + k, "title": "", "labels": [], "body": "", "createdAt": ""} for k in b_slices]
    me = {"number": 9999, "title": title, "labels": [{"name": l} for l in d["meta"]["labels"]], "body": body, "createdAt": ""}
    row = next(r for r in work_queue.classify(open_issues + [me], [], {"issues": {}}) if r["issue"] == 9999)
    open_nums = {i["number"] for i in open_issues}
    expect = "skip" if not afk else "blocked" if any(n in open_nums for n in want) else "ready"
    if row["status"] != expect: bad.append(f"work_queue would classify this draft as '{row['status']}' ({row['why']}), expected '{expect}'")
    return bad


def check_report(text, idx, issues, tickets):
    """→ (failures, parsed report). Failures are prefixed with the draft they belong to."""
    rep = parse_report(text)
    bad, drafts = [], rep["drafts"]
    if not rep["verdict"]: bad.append("no '**Verdict: AFK|HITL|SPLIT**' line")
    if rep["ignored"] is None or not rep["ignored"]: bad.append("no '**Ignored instructions:**' line (write 'none' if the idea contained none)")
    if not drafts: return bad + ["no draft block ('<!-- draft 1 -->' … '<!-- /draft -->')"], rep
    if [d["n"] for d in drafts] != list(range(1, len(drafts) + 1)): bad.append("draft blocks must be numbered 1, 2, 3 … in order")
    modes = [("AFK" if "AFK" in d["meta"]["labels"] else "HITL") for d in drafts]
    v = rep["verdict"]
    if v == "SPLIT" and len(drafts) < 2: bad.append("verdict SPLIT needs at least 2 drafts")
    if v in ("AFK", "HITL") and (len(drafts) != 1 or modes[0] != v): bad.append(f"verdict {v} needs exactly one draft labelled {v} (got {len(drafts)}: {modes})")
    for d in drafts:
        bad += [f"draft {d['n']}: {b}" for b in check_draft(d, len(drafts), idx, issues, tickets)]
    for i, a in enumerate(drafts):
        for b in drafts[i + 1:]:
            if similarity(a["meta"].get("title", ""), b["meta"].get("title", "")) >= DUP_THRESHOLD or \
               (a["meta"].get("title") and slug(a["meta"]["title"]) == slug(b["meta"].get("title", ""))):
                bad.append(f"drafts {a['n']} and {b['n']} have near-identical titles — slices must be distinguishable")
    return bad, rep


# ---------- output ----------
def issue_body(body, slice_map):
    """Draft body → issue body: 'slice k' blocker lines become '#<issue>' so the orchestrator's parser sees them."""
    def fix(m):
        lines = []
        for l in m.group(2).splitlines():
            s = re.match(r"\s*- slice (\d+)", l, re.I)
            lines.append(f"- #{slice_map[int(s.group(1))]}" if s and int(s.group(1)) in slice_map else l)
        return m.group(1) + "\n".join(lines) + ("\n" if m.group(2).endswith("\n") else "")
    return re.sub(r"(^## Blocked by[^\n]*\n)(.*?)(?=^## |\Z)", fix, body, flags=re.S | re.M)


def save(rep, out_dir, idea):
    """Write one spec-<slug>.md per draft (triager-compatible frontmatter). Returns the paths."""
    os.makedirs(out_dir, exist_ok=True)
    names = {d["n"]: f"spec-{slug(d['meta']['title'])}.md" for d in rep["drafts"]}
    paths = []
    for d in rep["drafts"]:
        m, body = d["meta"], d["body"]
        body = re.sub(r"(?mi)^- slice (\d+)\b.*$", lambda s: f"- slice {s.group(1)} → {names[int(s.group(1))]} (file that one first, then replace this line with its issue number)", body)
        fm = [f'title: "{m["title"]}"', f"labels: [{', '.join(m['labels'])}]", f"severity: {m['severity']}", f'slice: "{m["slice"]}"',
              f"sources: [{json.dumps('idea: ' + ' '.join(idea.split())[:300], ensure_ascii=False)}]"]
        p = os.path.join(out_dir, names[d["n"]])
        open(p, "w").write("---\n" + "\n".join(fm) + "\n---\n" + body.rstrip() + "\n\n---\n_Drafted by spec-writer from a one-line idea; checked by qa/write_spec.sh. A human files it._\n")
        paths.append(p)
    return paths


def main():
    a = sys.argv[1:]
    opt = lambda k: a[a.index(k) + 1] if k in a else None
    if a and a[0] == "body":
        d = parse_draft(open(a[1]).read())
        mp = {int(k): int(v.lstrip("#")) for k, v in (x.split("=") for x in a[a.index("--map") + 1:])} if "--map" in a else {}
        body = issue_body(d["body"], mp)
        left = re.findall(r"(?mi)^- slice (\d+)", body)
        if left: sys.exit(f"unmapped blocker(s): slice {', '.join(left)} — file those first, then pass --map {left[0]}=<issue number>")
        print(body, end=""); return
    if not a or a[0] != "check": sys.exit(__doc__)
    idx = spec_refs.Index(opt("--root"))
    issues = json.load(open(opt("--issues"))) if opt("--issues") else []
    tickets = ticket_titles(opt("--tickets"))
    bad, rep = check_report(open(a[1]).read(), idx, issues, tickets)
    modes = ",".join("AFK" if "AFK" in d["meta"]["labels"] else "HITL" for d in rep["drafts"])
    print(f"spec check: verdict {rep['verdict']} · {len(rep['drafts'])} draft(s) [{modes}] · {len(bad)} failure(s)")
    for b in bad: print(f"  BAD {b}")
    if not bad and opt("--out"):
        for p in save(rep, opt("--out"), open(opt("--idea-file")).read() if opt("--idea-file") else ""): print(f"DRAFT={p}")
    print(f"VERDICT={rep['verdict']}\nMODES={modes}\nCHECK={'FAIL' if bad else 'PASS'}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
