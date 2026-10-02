#!/usr/bin/env python3
"""Static facts about ONE harness spec (qa/browser/harness.cjs format) and the checks the curation runner
applies to the regression-curator's output — pure code, no model calls, no browser.

Tested in test_regression_spec.py. Used by qa/lib/regression_suite.py (CLI) and qa/curate_regression.sh.

  routes / selectors / assertion_names   what a spec touches, read from its source
  duplicate_signals                      candidate vs every spec already in the suite (same issue, same page + same selectors/assertions)
  durability_problems                    what makes a spec unfit for a permanent suite (hard waits, own login, hard-coded host, …)
  parse_report / decision_problems       the agent's reply, and whether its decision is allowed given the signals
  coverage_problems                      every assertion the original proved is still guarded — never weakened
"""
import hashlib, re

ACCOUNTS = ("customer", "provider", "driver", "admin")
DECISIONS = ("PROMOTE", "MERGE", "REJECT")
REJECT_REASONS = ("DUPLICATE", "FAILS ON MAIN", "FLAKY", "NOT DURABLE", "NOT A REGRESSION TEST")
HEADING = "## 🧪 Regression curation"
ID_RE = r"[a-z0-9][a-z0-9-]{2,60}"

_STR = r"""(?:'((?:[^'\\]|\\.)*)'|"((?:[^"\\]|\\.)*)"|`((?:[^`\\]|\\.)*)`)"""       # a JS string literal


def sha(src):
    return hashlib.sha256(src.encode()).hexdigest()


def _strings(src):
    return [a or b or c for a, b, c in re.findall(_STR, src)]


def strip_comments(src):
    """Drop // and /* */ comments (not inside strings — good enough for specs, which hold no URLs with //)."""
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    return re.sub(r"(?m)(^|[^:'\"`\\])//[^\n]*", r"\1", src)


def header(src):
    """The leading // comment block — where a regression spec states the bug it guards."""
    lines = []
    for line in src.lstrip().splitlines():
        if not line.strip().startswith("//"):
            break
        lines.append(line.strip()[2:].strip())
    return "\n".join(lines)


def account(src):
    m = re.search(r"\baccount\s*:\s*['\"](\w+)['\"]", strip_comments(src))
    return m.group(1) if m else "customer"            # the harness default


def routes(src):
    """App pages the spec visits or asserts on: string literals that are an absolute app path (never /api/)."""
    out = set()
    for s in _strings(strip_comments(src)):
        if re.fullmatch(r"/[a-z][\w\-]*(?:/[\w\-:]+)*/?", s) and not s.startswith("/api"):
            out.add(s.rstrip("/") or "/")
    return sorted(out)


def selectors(src):
    """Normalised locators: role+name, text, label, placeholder, test id, css. Two specs driving the same
    controls on the same page are duplicate suspects."""
    code, out = strip_comments(src), set()
    norm = lambda s: re.sub(r"\s+", " ", s.strip().strip("/^$ig").lower())
    for role, rest in re.findall(r"getByRole\(\s*['\"](\w+)['\"]\s*(?:,\s*\{([^}]*)\})?", code):
        m = re.search(r"name\s*:\s*(?:" + _STR + r"|/((?:[^/\\]|\\.)+)/\w*|(\w+))", rest or "")
        name = next((g for g in m.groups() if g), "") if m else ""
        out.add(f"role:{role}:{norm(name)}")
    for kind in ("Text", "Label", "Placeholder", "TestId"):
        for m in re.finditer(r"getBy" + kind + r"\(\s*(?:" + _STR + r"|/((?:[^/\\]|\\.)+)/\w*)", code):
            out.add(f"{kind.lower()}:{norm(next(g for g in m.groups() if g))}")
    for m in re.finditer(r"\.locator\(\s*" + _STR, code):
        out.add(f"css:{norm(next(g for g in m.groups() if g))}")
    return sorted(out)


def assertion_names(src):
    """First argument of every t.expect( / t.expectPath( — template placeholders kept as written."""
    return [next(g for g in m.groups() if g) for m in re.finditer(r"\bt\.expect(?:Path)?\(\s*" + _STR, strip_comments(src))]


def _tokens(names):
    words = re.findall(r"[a-z]{3,}", " ".join(re.sub(r"\$\{[^}]*\}", " ", n) for n in names).lower())
    return set(words) - {"the", "and", "for", "not", "when", "after", "with", "from", "that"}


def _jaccard(a, b):
    a, b = set(a), set(b)
    return round(len(a & b) / len(a | b), 2) if a | b else 0.0


def duplicate_signals(cand_src, cand_issue, entries):
    """entries: [{'id', 'issues': [n], 'shas': [sha of every source candidate], 'src': promoted spec source}].
    Returns one signal per entry, strongest first. verdict:
      identical   byte-identical candidate was already curated into this entry → code rejects, no model call
      same-issue  guards the same issue → PROMOTE is not allowed (MERGE INTO it, or REJECT as duplicate)
      likely      same pages AND mostly the same selectors or assertion wording → the agent must justify PROMOTE
      unrelated"""
    c_sha, c_routes, c_sel, c_tok = sha(cand_src), routes(cand_src), selectors(cand_src), _tokens(assertion_names(cand_src))
    out = []
    for e in entries:
        src = e.get("src", "")
        s = {"id": e["id"], "same_issue": cand_issue is not None and cand_issue in (e.get("issues") or []),
             "identical_source": c_sha in (e.get("shas") or []) or (bool(src) and sha(src) == c_sha),
             "routes": _jaccard(c_routes, routes(src)), "selectors": _jaccard(c_sel, selectors(src)),
             "assertions": _jaccard(c_tok, _tokens(assertion_names(src)))}
        s["verdict"] = ("identical" if s["identical_source"] else "same-issue" if s["same_issue"]
                        else "likely" if s["routes"] >= 0.5 and max(s["selectors"], s["assertions"]) >= 0.5 else "unrelated")
        out.append(s)
    rank = {"identical": 0, "same-issue": 1, "likely": 2, "unrelated": 3}
    return sorted(out, key=lambda s: (rank[s["verdict"]], -s["selectors"], s["id"]))


FORBIDDEN = [   # (regex on comment-stripped source, why it is not durable)
    (r"waitForTimeout\s*\(", "hard-coded wait (waitForTimeout) — wait for a condition instead"),
    (r"localhost|127\.0\.0\.1|https?://", "hard-coded host/URL — the harness supplies the base URL (use t.goto(path))"),
    (r"storageState|type=password|\[name=.?password|@test\.com|torqe\.in|123!", "does its own login / embeds credentials — use the harness's shared login (account: '<role>')"),
    (r"\brequire\s*\(|\bimport\s*\(|\bprocess\.|child_process|\bfs\.", "reaches outside the browser (require/process/fs) — a suite spec only drives the page through `t`"),
    (r"nth-child\(|xpath=|\.nth\(\s*[1-9]", "position-based locator (nth-child / xpath / nth) — use role, label or text"),
    (r"\bt\.expect\(\s*" + _STR + r"\s*,\s*(?:true|1|!0)\s*[,)]", "assertion that can never fail (literal true)"),
    (r"\.(?:skip|only)\s*\(", "skip/only marker"),
]


def durability_problems(src, issue=None):
    """Why this spec may NOT enter the permanent suite. Empty list = fit."""
    code, head, bad = strip_comments(src), header(src), []
    for pat, why in FORBIDDEN:
        if re.search(pat, code):
            bad.append(why)
    if not head:
        bad.append("no header comment stating the bug this spec guards")
    elif issue is not None and not re.search(rf"#{issue}\b", head):
        bad.append(f"header comment does not name the issue it guards (#{issue})")
    if not re.search(r"module\.exports\s*=", code) or not re.search(r"\bname\s*:", code) or not re.search(r"\brun\s*\(", code):
        bad.append("not a harness spec (module.exports = { name, account, async run(t) })")
    if account(src) not in ACCOUNTS:
        bad.append(f"account '{account(src)}' is not a harness account ({', '.join(ACCOUNTS)})")
    if not assertion_names(src):
        bad.append("no t.expect / t.expectPath assertion")
    return bad


# ---------- the agent's reply ----------
def _cell(s):
    return s.strip().strip("`").strip().strip("\"'“”").strip()


def unquote(text):
    """The relaying session sometimes returns the report as a > blockquote — read it as plain markdown."""
    lines = text.splitlines()
    if lines and sum(l.startswith(">") for l in lines if l.strip()) > len([l for l in lines if l.strip()]) / 2:
        return "\n".join(re.sub(r"^> ?", "", l) for l in lines)
    return text


def parse_report(text):
    """→ {'decision': PROMOTE|MERGE|REJECT|None, 'target': id|None, 'fields': {lower-case key: value}, 'renames': {original: promoted}}"""
    text = unquote(text)
    m = re.search(r"\*\*Decision:\s*(PROMOTE|MERGE INTO\s+`?(" + ID_RE + r")`?|REJECT)\*\*", text)
    rep = {"decision": None, "target": None, "fields": {}, "renames": {}}
    if m:
        rep["decision"] = "MERGE" if m.group(1).startswith("MERGE") else m.group(1)
        rep["target"] = m.group(2)
    for k, v in re.findall(r"^\|\s*(id|proves|reason)\s*\|\s*(.*?)\s*\|\s*$", text, re.M | re.I):
        rep["fields"][k.lower()] = _cell(v)
    sec = re.search(r"### Assertions\s*\n(.*?)(?=\n### |\n---|\Z)", text, re.S)
    for row in re.findall(r"^\|(.+)\|\s*$", sec.group(1) if sec else "", re.M):
        cells = [_cell(c) for c in re.split(r"(?<!\\)\|", row)]
        if len(cells) != 2 or set(cells[0]) <= set("-: ") or cells[0].lower().startswith("original"):
            continue
        rep["renames"][cells[0]] = cells[0] if cells[1].lower() in ("same", "=", "unchanged", "") else cells[1]
    return rep


def reject_reason(rep):
    """→ (REASON, duplicate-of-id | None) or (None, None) if the reason is not one of REJECT_REASONS."""
    r = rep["fields"].get("reason", "")
    for code in REJECT_REASONS:
        if r.upper().startswith(code):
            m = re.match(r"DUPLICATE\s+of\s+`?(" + ID_RE + r")`?", r, re.I)
            return code, (m.group(1) if m else None)
    return None, None


def decision_problems(rep, signals, new_id, active_ids):
    """Is the decision well-formed and allowed given what code already knows? (signals from duplicate_signals)"""
    bad = []
    if rep["decision"] not in DECISIONS:
        return ["no valid '**Decision: PROMOTE | MERGE INTO <id> | REJECT**' line"]
    same_issue = [s["id"] for s in signals if s["verdict"] in ("identical", "same-issue")]
    if rep["decision"] == "PROMOTE":
        if same_issue:
            bad.append(f"PROMOTE not allowed: the suite already guards this issue in {', '.join(same_issue)} — MERGE INTO it or REJECT as DUPLICATE")
        if rep["fields"].get("id") != new_id:
            bad.append(f"id must be the one the runner assigned ({new_id}), got '{rep['fields'].get('id')}'")
    if rep["decision"] == "MERGE" and rep["target"] not in active_ids:
        bad.append(f"MERGE INTO '{rep['target']}': no such active spec in the suite")
    if rep["decision"] in ("PROMOTE", "MERGE") and len(rep["fields"].get("proves", "")) < 15:
        bad.append("'proves' row missing or too short — say what user-visible behaviour the spec guards")
    if rep["decision"] == "REJECT":
        code, dup = reject_reason(rep)
        if not code:
            bad.append(f"REJECT needs a 'reason' row starting with one of: {', '.join(REJECT_REASONS)}")
        elif code == "DUPLICATE" and dup not in [s["id"] for s in signals]:
            bad.append(f"DUPLICATE of '{dup}': no such spec in the suite")
    return bad


def tree_problems(changed, decision, expect_file):
    """changed: paths (relative to web_torque/) the agent created/modified/deleted. Only the ONE spec file the
    decision names may change; REJECT changes nothing. The manifest is written by the runner, never the agent."""
    changed = sorted(set(changed))
    if decision == "REJECT":
        return [f"REJECT must change nothing, but changed: {', '.join(changed)}"] if changed else []
    bad = [f"changed outside the allowed spec file: {p}" for p in changed if p != expect_file]
    if expect_file not in changed:
        bad.append(f"{decision} but {expect_file} was not written")
    return bad


def coverage_problems(original, promoted, renames, keep=()):
    """original / promoted: runtime assertions [{'name', 'expected', 'pass'}] as recorded by the harness.
    Every original assertion must be guarded by a DISTINCT promoted assertion (same name, or the agent's
    declared rename); an expected value that is a route must be unchanged. `keep`: names an existing spec
    already guards (MERGE) — none may disappear."""
    by_name = {a["name"]: a for a in promoted}
    bad, used = [], {}
    for o in {a["name"]: a for a in original}.values():
        target = renames.get(o["name"], o["name"])
        p = by_name.get(target)
        if p is None:
            bad.append(f"original assertion '{o['name']}' is not guarded" + (f" (declared as '{target}', which the spec does not assert)" if target != o["name"] else ""))
            continue
        if target in used:
            bad.append(f"'{target}' is claimed as the guard for two original assertions ('{used[target]}' and '{o['name']}')")
        used[target] = o["name"]
        exp = o.get("expected")
        if isinstance(exp, str) and exp.startswith("/") and p.get("expected") != exp:
            bad.append(f"'{target}': expected value changed from {exp} to {p.get('expected')}")
    bad += [f"assertion '{n}' of the existing spec was removed" for n in keep if n not in by_name]
    return bad
