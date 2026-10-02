#!/usr/bin/env python3
"""Decide whether a migration-reviewer report is acceptable — pure code. The agent's word is not enough.

  python3 qa/lib/migration_gate.py <report.md> <findings.json> [--wt <PR worktree>]     exit 0 = acceptable, 1 = rejected

Rules (`check_report`, tested in test_migration_gate.py):
  · starts with the heading "## 🗄️ Migration review" and has exactly one valid verdict line
  · the "Deterministic findings" table has exactly one row per deterministic finding id (D1 …), each with a ruling:
      deterministic BLOCKING → ruling must be BLOCKING (the agent may not drop or soften it)
      deterministic REVIEW   → BLOCKING | SHOULD-FIX | SAFE, with a reason
      deterministic NOTE     → BLOCKING | SHOULD-FIX | SAFE | NOTED
  · every id ruled BLOCKING is also listed under **BLOCKING** in "### Findings" (that is what a fixer reads)
  · SAFE TO MIGRATE is impossible while anything is BLOCKING; CHANGES REQUESTED needs at least one BLOCKING item
  · every `file:line` the report cites exists in the PR's code (`bad_citations`, needs --wt)
"""
import json, os, re, sys

HEADING = "## 🗄️ Migration review"
VERDICTS = ("SAFE TO MIGRATE", "CHANGES REQUESTED", "NEEDS HUMAN")
RULINGS = ("BLOCKING", "SHOULD-FIX", "SAFE", "NOTED")
ALLOWED = {"BLOCKING": ("BLOCKING",), "REVIEW": ("BLOCKING", "SHOULD-FIX", "SAFE"), "NOTE": RULINGS}


def verdict(text):
    v = re.findall(r"^\*\*Verdict: (" + "|".join(VERDICTS) + r")\*\*", text, re.M)
    return v[0] if len(v) == 1 else None


def rulings(text):
    """Rows of the deterministic table → {id: [(ruling or None, reason)]} (a list, so duplicates are visible)."""
    out = {}
    for line in text.splitlines():
        m = re.match(r"^\|\s*(D\d+)\s*\|(.*)\|\s*$", line)
        if not m:
            continue
        cells = [c.strip().strip("*`").strip() for c in re.split(r"(?<!\\)\|", m.group(2))]
        r = next((c for c in cells if c in RULINGS), None)
        after = cells[cells.index(r) + 1:] if r else []
        out.setdefault(m.group(1), []).append((r, " ".join(after).strip()))
    return out


def blocking_section(text):
    m = re.search(r"\*\*BLOCKING\*\*[^\n]*\n(.*?)(?=\n\*\*[A-Z]|\n###|\n---|\Z)", text, re.S)
    body = m.group(1).strip() if m else ""
    bullets = [b.strip() for b in re.split(r"\n(?=- )", body) if b.strip().startswith("- ")]
    return [b for b in bullets if b[2:].strip().rstrip(".").lower() not in ("none", "…", "...")]


def check_report(text, findings):
    """→ list of problems (empty = acceptable). findings: [{'id', 'severity', 'rule', 'file', 'line'}]"""
    bad = []
    if not text.lstrip().startswith(HEADING):
        bad.append(f"report does not start with '{HEADING}'")
    v = verdict(text)
    if v is None:
        bad.append("no single valid verdict line (**Verdict: SAFE TO MIGRATE | CHANGES REQUESTED | NEEDS HUMAN**)")
    rows, ids = rulings(text), {f["id"]: f for f in findings}
    ruled_blocking = []
    for i, f in ids.items():
        got = rows.get(i, [])
        if not got:
            bad.append(f"{i} ({f['severity']} {f['rule']} at {f['file']}:{f['line']}) has no row in the Deterministic findings table")
            continue
        if len(got) > 1:
            bad.append(f"{i} has {len(got)} rows — exactly one ruling per finding")
        ruling, reason = got[0]
        if ruling not in ALLOWED[f["severity"]]:
            bad.append(f"{i} is a deterministic {f['severity']} — ruling must be {' / '.join(ALLOWED[f['severity']])}, got {ruling or 'none'}")
        elif f["severity"] == "REVIEW" and len(reason) < 8:
            bad.append(f"{i} is ruled {ruling} without a reason")
        if ruling == "BLOCKING" or f["severity"] == "BLOCKING":
            ruled_blocking.append(i)
    for i in sorted(set(rows) - set(ids)):
        bad.append(f"{i} is not a deterministic finding — do not invent ids")
    bullets = blocking_section(text)
    listed = " ".join(bullets)
    for i in ruled_blocking:
        if not re.search(rf"\b{i}\b", listed):
            bad.append(f"{i} is BLOCKING but is not listed under **BLOCKING** in the Findings section")
    if v == "SAFE TO MIGRATE" and (ruled_blocking or bullets):
        bad.append(f"verdict is SAFE TO MIGRATE but {len(set(ruled_blocking)) or len(bullets)} BLOCKING item(s) exist")
    if v == "CHANGES REQUESTED" and not bullets:
        bad.append("verdict is CHANGES REQUESTED but the **BLOCKING** list is empty")
    return bad


def bad_citations(text, wt, prefix="web_torque"):
    """Every `path:line` in the report must exist in the PR worktree."""
    bad = []
    for path, a, b in sorted(set(re.findall(r"\x60?([\w./-]+\.(?:py|ini|mako|sql|md|tsx?|json)):(\d+)(?:-(\d+))?", text))):
        cands = [os.path.join(wt, path), os.path.join(wt, prefix, path)]
        found = [c for c in cands if os.path.isfile(c)]
        if not found:
            top = os.path.join(wt, prefix)          # skip node_modules / dot-dirs INSIDE the tree (the tree itself may live under .claude/)
            found = [os.path.join(r, f) for r, _, fs in os.walk(top) if not re.search(r"(^|/)(node_modules|\.[^/]+)(/|$)", os.path.relpath(r, top))
                     for f in fs if os.path.join(r, f).endswith("/" + path)][:1]
        if not found:
            bad.append(f"{path}:{a} (file not found)"); continue
        n = sum(1 for _ in open(found[0], errors="ignore"))
        if int(b or a) > n or int(a) < 1:
            bad.append(f"{path}:{b or a} (file has {n} lines)")
    return bad


def main():
    a = sys.argv[1:]
    text, findings = open(a[0]).read(), json.load(open(a[1]))["findings"]
    bad = check_report(text, findings)
    if "--wt" in a:
        bad += [f"citation {c}" for c in bad_citations(text, a[a.index("--wt") + 1])]
    print(f"gate: verdict {verdict(text) or 'INVALID'} · {len(findings)} deterministic finding(s) · {len(bad)} problem(s)")
    for b in bad: print(f"  BAD {b}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
