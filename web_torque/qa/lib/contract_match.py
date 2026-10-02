#!/usr/bin/env python3
"""Match every frontend HTTP call against the backend route table — pure code, no model, no server, no database.

  python3 qa/lib/contract_match.py --root <web_torque dir> [--repo <git root> --base <ref> --head <ref>]
          [--allowlist qa/contract-checker/allowlist.json] [--json table.json] [--md table.md]
          [--worklist worklist.md] [--max-items 10]

Prints  CALLS= ROUTES= MATCHED= MISMATCHES= NEW= ALLOWED= DYNAMIC= ITEMS= MODE=full|diff

Statuses of a call (`classify` — tested in test_contract_checker.py):
  ok               a route with the same method and the same path structure exists
  no-route         no route has this path at all                                  → 404 at runtime
  method-mismatch  the path exists, but not with this method                      → 405 at runtime
  param-type       a literal segment lands in a path parameter typed int          → 422 at runtime
  dynamic          the path is built at runtime; code cannot resolve it (never counted as a mismatch)
An allowlist entry {method, path, reason} turns a mismatch into `allowed`. With --base the same table is built for
the base ref: only mismatches that are NOT in the base are NEW (caused by the change), and the work list for the
agent is limited to the endpoints the change touches.
"""
import difflib, json, os, re, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from contract_routes import Tree, routes as build_routes, classes, words
from contract_calls import calls as build_calls, source_files, strip_comments, declarations, functions

BROKEN = ("no-route", "method-mismatch", "param-type")
RUNTIME = {"no-route": "404", "method-mismatch": "405", "param-type": "422"}


def segs(path):
    return [s for s in path.split("/") if s]


def is_param(seg):
    return seg.startswith("{") and seg.endswith("}")


def path_matches(route_path, call_path):
    """Structural match: same number of segments; a route literal needs the same literal; a route parameter accepts
    anything. A call PARAMETER never satisfies a route LITERAL (`/reviews/${id}` is not `/reviews/me`)."""
    r, c = segs(route_path), segs(call_path)
    return len(r) == len(c) and all(is_param(a) or a == b for a, b in zip(r, c))


def specificity(route_path, call_path):
    return sum(a == b for a, b in zip(segs(route_path), segs(call_path)))


def generic(path):
    return "/" + "/".join("{}" if is_param(s) else s for s in segs(path))


def closest(call, routes, n=2):
    """Near-miss suggestions for a call with no route: most similar route paths, same method preferred."""
    scored = []
    for r in routes:
        s = difflib.SequenceMatcher(None, generic(call["path"]), generic(r["path"])).ratio() + (0.05 if r["method"] == call["method"] else 0)
        scored.append((round(s, 3), r))
    scored.sort(key=lambda x: (-x[0], x[1]["path"], x[1]["method"]))
    return [r for s, r in scored[:n] if s >= 0.6]


def classify(call, routes):
    """→ (status, matched route or None, [suggested routes])."""
    if call["path"] is None:
        return "dynamic", None, []
    same_path = [r for r in routes if path_matches(r["path"], call["path"])]
    hits = sorted((r for r in same_path if r["method"] == call["method"]), key=lambda r: -specificity(r["path"], call["path"]))
    if hits:
        r = hits[0]
        for a, b in zip(segs(r["path"]), segs(call["path"])):
            if is_param(a) and not is_param(b) and r["param_types"].get(a[1:-1].split(":")[0]) == "int" and not b.isdigit():
                return "param-type", r, [r]
        return "ok", r, []
    if same_path:
        return "method-mismatch", None, sorted(same_path, key=lambda r: -specificity(r["path"], call["path"]))[:2]
    return "no-route", None, closest(call, routes)


def load_allowlist(path):
    if not path or not os.path.isfile(path):
        return []
    d = json.load(open(path))
    entries = d.get("entries", []) if isinstance(d, dict) else d
    bad = [e for e in entries if not (e.get("method") and e.get("path") and (e.get("reason") or "").strip())]
    if bad:
        raise ValueError(f"allowlist entries need method, path and a reason: {bad}")
    return entries


def table(tree, allowlist=()):
    """The whole contract table of one tree → {'routes', 'calls' (each with status/route/suggest), 'problems', 'stale_allow'}."""
    routes, problems = build_routes(tree)
    calls = build_calls(tree)
    allow = {(e["method"].upper(), generic(e["path"])): e for e in allowlist}
    used = set()
    for c in calls:
        status, route, suggest = classify(c, routes)
        c["route"] = route_ref(route) if route else None
        c["suggest"] = [route_ref(r) for r in suggest]
        if status in BROKEN and (c["method"], generic(c["path"])) in allow:
            used.add((c["method"], generic(c["path"])))
            c["allowed"] = allow[(c["method"], generic(c["path"]))]["reason"]; status = "allowed"
        c["status"] = status
    stale = [e for k, e in allow.items() if k not in used]
    # is the calling function referenced anywhere else? (a mismatch in a function nobody calls cannot break at runtime)
    texts = {rel: strip_comments(tree.read(rel) or "") for rel in source_files(tree)}
    for c in calls:
        name = c["function"]
        if not name:
            c["referenced"] = True; continue
        pat = re.compile(r"\b" + re.escape(name) + r"\b")
        own = texts.get(c["file"], "").split("\n")
        outside = "\n".join(own[:c["fn_start"] - 1] + own[c["fn_end"]:])
        c["referenced"] = bool(pat.search(outside)) or any(pat.search(t) for rel, t in texts.items() if rel != c["file"])
    called = {(c["route"]["method"], c["route"]["path"]) for c in calls if c["route"]}
    for r in routes:
        r["called"] = (r["method"], r["path"]) in called
    return {"routes": routes, "calls": calls, "problems": problems, "stale_allow": stale}


def route_ref(r):
    return {k: r[k] for k in ("method", "path", "file", "line", "def_line", "end_line", "handler", "response_model", "returns")}


def key(c):
    return (c["status"], c["method"], c["path"], c["file"], c["raw"])


# ---------- what does a change touch? ----------
def changed_ranges(diff_text, sub="web_torque/"):
    """`git diff -U0` text → {path relative to web_torque: [(first, last) line in the NEW file]}. A pure deletion
    counts as touching the line it was removed after."""
    out, cur = {}, None
    for l in diff_text.split("\n"):
        if l.startswith("+++ "):
            p = l[4:].strip()
            p = p[2:] if p.startswith("b/") else p
            cur = p[len(sub):] if p.startswith(sub) else None
            if cur and p != "/dev/null": out.setdefault(cur, [])
        elif l.startswith("--- ") and l[4:].strip() != "/dev/null":
            p = l[4:].strip(); p = p[2:] if p.startswith("a/") else p
            if p.startswith(sub): out.setdefault(p[len(sub):], [])      # deleted files still count as changed
        elif l.startswith("@@") and cur:
            m = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", l)
            if m:
                a, n = int(m.group(1)), int(m.group(2) if m.group(2) is not None else 1)
                out[cur].append((a, a + n - 1) if n else (a, a + 1))
    return out


def overlaps(ranges, a, b):
    return any(x <= b and y >= a for x, y in ranges)


def closure(seed, graph):
    """Names reachable backwards: everything whose body mentions a touched name is touched too."""
    seen, todo = set(seed), list(seed)
    while todo:
        n = todo.pop()
        for name, refs in graph.items():
            if n in refs and name not in seen:
                seen.add(name); todo.append(name)
    return seen


def touched(tree, tab, changed):
    """→ (touched route keys {(method, path)}, touched call keys {(file, line)}, why {key: reason})."""
    why, t_routes, t_calls = {}, set(), set()
    # backend: handlers whose lines changed, and handlers whose response model (or a model nested in it) changed
    cls = classes(tree)
    seed = {c["name"] for c in cls if c["file"] in changed and overlaps(changed[c["file"]], c["line"], c["end_line"])}
    models = closure(seed, {c["name"]: set(c["refs"]) for c in cls})
    for r in tab["routes"]:
        k = (r["method"], r["path"])
        if r["file"] in changed and overlaps(changed[r["file"]], r["line"], r["end_line"]):
            t_routes.add(k); why[k] = f"handler `{r['handler']}` changed"
        else:
            hit = (words(r["response_model"]) | words(r["returns"])) & models
            if hit:
                t_routes.add(k); why[k] = f"response model `{sorted(hit)[0]}` changed"
    # frontend: service functions whose lines changed, and those whose response type or mapper changed
    decls, graph, seed_t, fn_changed = {}, {}, set(), set()
    for rel in source_files(tree):
        src = tree.read(rel) or ""
        if rel not in changed and not re.search(r"\b(interface|type)\s", src):
            continue
        clean = strip_comments(src); lines = clean.split("\n")
        for a, b, name in declarations(clean):
            graph.setdefault(name, set()).update(words("\n".join(lines[a - 1:b])) - {name})
            if rel in changed and overlaps(changed[rel], a, b): seed_t.add(name)
        if rel in changed:
            fn_changed |= {name for a, b, name in functions(clean) if name.startswith("map") and overlaps(changed[rel], a, b)}
    types = closure(seed_t, graph)
    for c in tab["calls"]:
        k = (c["file"], c["line"])
        if c["file"] in changed and overlaps(changed[c["file"]], c["fn_start"], c["fn_end"]):
            t_calls.add(k); why[k] = f"service function `{c['function']}` changed"
        elif words(c["response_type"]) & types:
            t_calls.add(k); why[k] = f"type `{sorted(words(c['response_type']) & types)[0]}` changed"
        elif set(c["mappers"]) & fn_changed:
            t_calls.add(k); why[k] = f"mapper `{sorted(set(c['mappers']) & fn_changed)[0]}` changed"
    return t_routes, t_calls, why


# ---------- the agent's work list ----------
def hint(c):
    """A deterministic lead for the agent — never a finding by itself."""
    rm = (c["route"] or {}).get("response_model") or ""
    rt = c["response_type"] or ""
    if "Paginated" in rm and "mapPaginated" not in c["mappers"]:
        return "backend returns the {data, meta} pagination wrapper; this function does not call mapPaginated() — check what the caller reads"
    if "BackendPaginated" in rt and "Paginated" not in rm:
        return "frontend expects the {data, meta} wrapper; the route's response_model is not PaginatedResponse — check what the handler returns"
    if rm in ("", "dict", "list[dict]") and rt:
        return "no typed response_model — the shape is whatever the handler builds; compare the returned dict with the TS type"
    if rm.startswith("list[") and rt and not rt.endswith("[]") and "Array" not in rt:
        return "backend returns a list; the frontend type is not an array"
    return ""


def worklist(tab, t_routes=None, t_calls=None, why=None, max_items=10):
    """W items = matched (call, route) pairs whose response shapes the agent compares; M items = route mismatches
    (already proven by code) for which the agent says which side should change.
    Full mode (t_routes is None): all mismatches + a bounded sample of pairs, hinted ones first.
    Diff mode: only pairs the change touches, and only NEW mismatches. → (items, pairs dropped by the cap)"""
    full = t_routes is None
    pairs = [c for c in tab["calls"] if c["status"] == "ok"]
    if not full:
        pairs = [c for c in pairs if (c["file"], c["line"]) in t_calls or (c["route"]["method"], c["route"]["path"]) in t_routes]
    seen, uniq = set(), []
    for c in sorted(pairs, key=lambda c: (0 if hint(c) else 1, c["file"], c["line"])):
        k = (c["method"], c["path"], c["response_type"])          # the same endpoint read the same way is one item
        if k not in seen:
            seen.add(k); uniq.append(c)
    items = []
    for c in uniq[:max_items]:
        reason = "" if full else (why.get((c["file"], c["line"])) or why.get((c["route"]["method"], c["route"]["path"])) or "")
        items.append({"kind": "W", "call": c, "hint": hint(c), "why": reason})
    broken = [c for c in tab["calls"] if c["status"] in BROKEN and (full or c.get("new"))]
    for c in sorted(broken, key=lambda c: (not c["referenced"], c["file"], c["line"]))[:max_items]:
        items.append({"kind": "M", "call": c, "hint": "", "why": ""})
    n = {"W": 0, "M": 0}
    for it in items:
        n[it["kind"]] += 1; it["id"] = f"{it['kind']}{n[it['kind']]}"
    return items, max(0, len(uniq) - max_items)


def worklist_md(items, label, dropped):
    out = [f"# Contract work list — {label}", "",
           "Computed by code from the route table and the call table. Paths below are relative to web_torque/.",
           "W items: the route exists — compare the RESPONSE SHAPE on both sides. M items: code already proved the route problem — say which side should change.", ""]
    for it in items:
        c = it["call"]; r = c["route"]
        out.append(f"## {it['id']} · {c['method']} {c['path']}")
        out.append(f"- frontend: `{c['file']}:{c['line']}` in `{c['function'] or '?'}`{'' if c['referenced'] else ' (not referenced anywhere)'} · declared response type `{c['response_type'] or 'none'}` · mappers used: {', '.join(c['mappers']) or 'none'}")
        if it["kind"] == "W":
            out.append(f"- backend: `{r['file']}:{r['line']}` handler `{r['handler']}` · response_model `{r['response_model'] or 'none'}` · return annotation `{r['returns'] or 'none'}`")
            if it["why"]: out.append(f"- touched because: {it['why']}")
            if it["hint"]: out.append(f"- lead (verify, do not assume): {it['hint']}")
        else:
            out.append(f"- problem (proven): {c['status']} → HTTP {RUNTIME[c['status']]} at runtime")
            for s in c["suggest"]:
                out.append(f"- closest route: {s['method']} {s['path']} at `{s['file']}:{s['line']}`")
            if not c["suggest"]: out.append("- closest route: none similar")
        out.append("")
    if dropped:
        out.append(f"({dropped} more matched pair(s) were left out by the item cap — do not look at them.)")
    return "\n".join(out)


def table_md(tab, mode, counts):
    """The readable table: every call that is not `ok`, then the totals."""
    rows = [c for c in tab["calls"] if c["status"] != "ok"]
    if mode == "diff":                                  # a change is only shown what it caused; the rest is one line
        rows = [c for c in rows if c.get("new")]
    out = [f"{counts['calls']} frontend call(s) · {counts['routes']} backend route(s) · {counts['matched']} matched · "
           f"{counts['mismatches']} mismatch(es)" + (f" ({counts['new']} new in this change)" if mode == "diff" else "") +
           f" · {counts['allowed']} allowlisted · {counts['dynamic']} unresolvable", ""]
    if rows:
        out += ["| Call | Where | Problem | Closest route |", "|---|---|---|---|"]
        order = {"no-route": 0, "method-mismatch": 1, "param-type": 2, "allowed": 3, "dynamic": 4}
        for c in sorted(rows, key=lambda c: (not c.get("new", False), order[c["status"]], c["file"], c["line"])):
            what = {"no-route": "no such route → 404", "method-mismatch": "path exists, wrong method → 405",
                    "param-type": "literal segment in an int parameter → 422", "allowed": f"allowlisted: {c.get('allowed', '')}",
                    "dynamic": f"not checked — {c['dynamic']}"}[c["status"]]
            if c["status"] in BROKEN and not c["referenced"]:
                what += f" · `{c['function']}` is not referenced anywhere (dead code today)"
            if mode == "diff" and c["status"] in BROKEN:
                what += " · **NEW in this change**"
            near = "<br>".join(f"{s['method']} {s['path']} (`{s['file']}:{s['line']}`)" for s in c["suggest"]) or "—"
            out.append(f"| {c['method']} {c['path'] or c['raw']} | `{c['file']}:{c['line']}` | {what} | {near} |")
    else:
        out.append("The change introduces no route mismatch." if mode == "diff" else
                   "Every frontend call has a backend route with the same method and path structure.")
    for p in tab["problems"]:
        out.append(f"- ⚠️ `{p['file']}:{p['line']}` {p['kind']}: {p['detail']}")
    for e in tab["stale_allow"]:
        out.append(f"- ⚠️ allowlist entry no longer needed: {e['method']} {e['path']} — remove it")
    return "\n".join(out)


def main():
    a = sys.argv[1:]
    opt = lambda k, d=None: a[a.index(k) + 1] if k in a else d
    allow = load_allowlist(opt("--allowlist"))
    tab = table(Tree(root=opt("--root")), allow)
    mode, t_routes, t_calls, why = "full", None, None, {}
    if opt("--base"):
        mode, repo, base, head = "diff", opt("--repo"), opt("--base"), opt("--head", "HEAD")
        before = {key(c) for c in table(Tree(repo=repo, ref=base), allow)["calls"]}
        for c in tab["calls"]:
            c["new"] = c["status"] in BROKEN and key(c) not in before
        diff = subprocess.run(["git", "-C", repo, "diff", "-U0", "--no-color", f"{base}...{head}", "--", "web_torque/app", "web_torque/frontend/src"],
                              capture_output=True, text=True, errors="replace").stdout
        changed = changed_ranges(diff)
        t_routes, t_calls, why = touched(Tree(root=opt("--root")), tab, changed)
        tab["changed_files"] = sorted(changed)
    items, dropped = worklist(tab, t_routes, t_calls, why, int(opt("--max-items", "10")))
    st = [c["status"] for c in tab["calls"]]
    counts = {"calls": len(st), "routes": len(tab["routes"]), "matched": st.count("ok"), "mismatches": sum(s in BROKEN for s in st),
              "new": sum(bool(c.get("new")) for c in tab["calls"]), "allowed": st.count("allowed"), "dynamic": st.count("dynamic"),
              "live_mismatches": sum(c["status"] in BROKEN and c["referenced"] for c in tab["calls"]),
              "uncalled_routes": sum(not r["called"] for r in tab["routes"]), "items": len(items), "dropped": dropped}
    tab.update(mode=mode, counts=counts, worklist=items)
    if opt("--json"): json.dump(tab, open(opt("--json"), "w"), indent=1)
    if opt("--md"): open(opt("--md"), "w").write(table_md(tab, mode, counts) + "\n")
    if opt("--worklist"): open(opt("--worklist"), "w").write(worklist_md(items, opt("--label", "current checkout"), dropped) + "\n")
    print("\n".join(f"{k.upper()}={v}" for k, v in counts.items()) + f"\nMODE={mode}")


if __name__ == "__main__":
    main()
