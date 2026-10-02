#!/usr/bin/env python3
"""Parse a qa/runs directory into flat run records — the input of pipeline_metrics.py. Pure reading, no model calls.

One record per AGENT run (a QA run directory yields two: app-explorer and ticket-triager). Tolerant by design:
old runs have other shapes, so a directory that cannot be read is COUNTED as unparsed, never a crash.

  python3 qa/lib/pipeline_runs.py <runs-dir>      → one line per record (debug view)

Record: dir, path, kind, agent, target, issue, pr, eval, ts, outcome (ok|failed|blocked|incomplete), reason,
        cost_usd, agent_s, wall_s, turns, out_tokens, denials [signature], retries, verdict, stages, extra
Outcomes:  ok          the runner reached its success marker
           failed      an agent ran (money was spent) and the runner rejected the result or the agent errored
           blocked     a preflight check stopped the run before any agent ran ($0)
           incomplete  no FAILED line and no success marker (killed, crashed, still running)
"""
import datetime as dt, glob, json, os, re, sys

TS = r"\d{4}-\d{2}-\d{2}T\d{4}"
AGENT_OF = {"fix": "issue-fixer", "review": "pr-reviewer", "verify": "pr-verifier", "resolve": "conflict-resolver",
            "respond": "review-responder", "analysis": "pipeline-analyst"}
QA_STAGE = {"explorer": "app-explorer", "triager": "ticket-triager"}
STAMP = re.compile(r"^\[(\d\d):(\d\d):(\d\d)\]", re.M)
FAIL = re.compile(r"^\[\d\d:\d\d:\d\d\] (?:FAILED:|\[FAILED\]) (.*)$", re.M)
REVIEW_V = r"(RECOMMEND MERGE|CHANGES REQUESTED|NEEDS HUMAN)"
VERIFY_V = r"(VERIFIED|NOT FIXED|REGRESSION|COULD NOT REPRODUCE|NEEDS HUMAN)"


# ---------- pure helpers ----------
def norm_reason(msg):
    """Normalise a FAILED message so identical causes group: drop paths, parentheses, numbers, quoted values."""
    s = re.sub(r"\([^)]*\)", "", msg or "")
    s = re.sub(r"\s+—\s+.*$", "", s)                                   # trailing detail after an em dash
    s = re.sub(r"\s+after (a|\d+) (retry|retries|tries|attempts)\b", "", s)
    s = re.sub(r"(?<![\w.])/[\w./@-]+", "<path>", s)
    s = re.sub(r"(?<![A-Za-z])'[^']*'(?![A-Za-z])", "'…'", s)          # quoted values, not apostrophes (runner's, won't)
    s = re.sub(r"#[\w-]+", "#N", s)
    s = re.sub(r"\b\d+\b", "N", s)
    return re.sub(r"\s+", " ", s).strip(" .:—-")[:110]


def _head(seg):
    """Command head of one shell segment: the program (+ subcommand for git/npx/npm/gh/…), paths shortened."""
    toks = seg.strip().lstrip("(").split()
    if not toks: return ""
    def short(t):
        if "/" not in t: return t
        parts = [p for p in t.split("/") if p not in ("", ".")]
        return "/".join(parts[-2:]) if t.endswith(".sh") or t.endswith(".cjs") or t.endswith(".py") else parts[-1]
    t0 = short(toks[0])
    if toks[0] in ("git", "npx", "npm", "gh", "node", "bash", "sh", "python3", "python") and len(toks) > 1:
        rest = toks[1:]
        if toks[0] == "git" and rest[0] == "-C" and len(rest) > 2: rest = rest[2:]
        t1 = rest[0]
        if t1.startswith("-"): return f"{t0} {t1}" if toks[0].startswith("python") else t0
        if toks[0] == "gh" and len(rest) > 1: return f"gh {t1} {rest[1]}"
        return f"{t0} {short(t1)}"
    return t0


def denial_signature(tool, tool_input):
    """Group key for a permission denial. Bash: command head + '(compound)' when it chains/pipes/redirects
    (the allowlist denies those → a PROMPT problem); a plain head denied → an ALLOWLIST gap."""
    ti = tool_input if isinstance(tool_input, dict) else {}
    if tool != "Bash":
        p = str(ti.get("file_path") or ti.get("path") or "")
        if not p: return tool
        parts = [x for x in p.split("/") if x]
        return f"{tool}: " + re.sub(r"\d+", "N", "/".join(parts[-3:-1]) + "/*" if len(parts) > 1 else parts[-1])
    cmd = str(ti.get("command", "")).strip()
    compound = bool(re.search(r"&&|\|\||;|\||>|<<|\$\(|`|\n", cmd)) or cmd.startswith(("for ", "("))
    segs = [s for s in re.split(r"\s*(?:&&|\|\||;|\||\n)\s*", cmd) if s.strip()]
    skip = lambda s: s.strip().startswith("cd ") or re.match(r"^\s*[A-Za-z_]+=\S*\s*$", s)
    cd_first = bool(segs) and segs[0].strip().startswith("cd ")
    rest = [s for s in segs if not skip(s)]
    head = _head(rest[0]) if rest else "cd"
    return "Bash: " + ("cd && " if cd_first and rest else "") + head + (" (compound)" if compound else "")


def parse_name(name):
    """Run directory / log name → (kind, target, ts) or None. `<ts>-<charter>` is a QA run."""
    m = re.match(rf"^({TS})-(.+)$", name)
    if m: return "qa", m.group(2), m.group(1)
    m = re.match(rf"^([a-z][a-z0-9_]*)-(.+)-({TS})$", name)
    if m: return m.group(1), m.group(2), m.group(3)
    return None


def target_ids(kind, target):
    """→ (issue, pr, is_eval). Production ids are a number (issue for fix, PR otherwise) or the loop's fix-N-rK / fix-N-vK."""
    if kind == "qa": return None, None, False
    if kind == "analysis": return None, None, target.startswith("eval")
    if kind == "fix":
        m = re.match(r"^(\d+)(?:-rev\d+)?$", target)
        return (int(m.group(1)), None, False) if m else (None, None, True)
    m = re.match(r"^fix-(\d+)-[rv]\d+$", target)
    if m: return int(m.group(1)), None, False
    if target.isdigit(): return None, int(target), False
    return None, None, True


def wall_seconds(log):
    """Seconds between the first and last [HH:MM:SS] stamp of a log (midnight-safe); None with < 2 stamps."""
    st = [int(h) * 3600 + int(m) * 60 + int(s) for h, m, s in STAMP.findall(log)]
    if len(st) < 2: return None
    d = st[-1] - st[0]
    return d + 86400 if d < 0 else d


def iso(ts):
    return f"{ts[:13]}:{ts[13:]}"


# ---------- reading one directory ----------
def _read(path):
    try: return open(path, errors="replace").read()
    except OSError: return ""


def read_stages(d):
    """Every claude -p result JSON in the directory (anything with a numeric total_cost_usd). → (stages, broken_files)"""
    stages, broken = [], []
    for f in sorted(glob.glob(os.path.join(d, "*.json"))):
        try: j = json.load(open(f))
        except Exception:
            if os.path.basename(f) not in ("agents.json",): broken.append(os.path.basename(f))
            continue
        if not isinstance(j, dict) or not isinstance(j.get("total_cost_usd"), (int, float)): continue
        den = [x for x in (j.get("permission_denials") or []) if isinstance(x, dict)]
        usage = j.get("usage") if isinstance(j.get("usage"), dict) else {}
        stages.append({"name": os.path.basename(f)[:-5], "cost_usd": float(j["total_cost_usd"]),
                       "agent_s": (j.get("duration_ms") or 0) / 1000, "turns": j.get("num_turns") or 0,
                       "out_tokens": sum(v.get("outputTokens", 0) for v in (j.get("modelUsage") or {}).values() if isinstance(v, dict))
                                     or usage.get("output_tokens", 0),
                       "is_error": bool(j.get("is_error")),
                       "denials": [denial_signature(x.get("tool_name", "?"), x.get("tool_input")) for x in den],
                       "result": j.get("result") if isinstance(j.get("result"), str) else ""})
    return stages, broken


def _base(name, d, kind, target, ts, agent, stages, log):
    issue, pr, ev = target_ids(kind, target)
    return {"dir": name, "path": d, "kind": kind, "agent": agent, "target": target, "issue": issue, "pr": pr, "eval": ev,
            "ts": iso(ts), "outcome": "incomplete", "reason": None, "reason_raw": None,
            "cost_usd": round(sum(s["cost_usd"] for s in stages), 4), "agent_s": round(sum(s["agent_s"] for s in stages), 1),
            "wall_s": wall_seconds(log), "turns": sum(s["turns"] for s in stages), "out_tokens": sum(s["out_tokens"] for s in stages),
            "denials": [x for s in stages for x in s["denials"]], "retries": 0, "verdict": None,
            "stages": [{k: s[k] for k in ("name", "cost_usd", "agent_s")} | {"denials": len(s["denials"])} for s in stages],
            "extra": {}}


def _settle(r, log, stages, ok):
    """Shared outcome rule: last FAILED line wins; no agent ran → blocked; agent error → failed; marker → ok."""
    fails = FAIL.findall(log)
    if fails:
        r["outcome"] = "failed" if stages else "blocked"
        r["reason_raw"], r["reason"] = fails[-1].strip(), norm_reason(fails[-1])
    elif any(s["is_error"] for s in stages):
        r["outcome"], r["reason"], r["reason_raw"] = "failed", "agent error", "agent error (is_error=true in the result JSON)"
    elif ok:
        r["outcome"] = "ok"
    return r


def parse_dir(d):
    """One run directory → list of records (usually one). Raises on shapes it cannot read — the caller counts those."""
    name = os.path.basename(d.rstrip("/"))
    parsed = parse_name(name)
    if not parsed: raise ValueError("name is not <kind>-<id>-<timestamp>")
    kind, target, ts = parsed
    log = _read(os.path.join(d, "run.log"))
    stages, broken = read_stages(d)
    if not log and not stages: raise ValueError("no run.log and no result JSON")

    if kind == "qa":
        out, fails = [], FAIL.findall(log)
        done = re.search(r"^\[\d\d:\d\d:\d\d\] \[done\] (.*)$", log, re.M)
        by = {s["name"]: s for s in stages}
        retries = len(re.findall(r"not connected \(attempt \d+/\d+\)", log))
        ex = _base(name, d, kind, target, ts, "app-explorer", [by["explorer"]] if "explorer" in by else [], log)
        ex["retries"] = retries
        tri_failed = bool(fails) and fails[-1].startswith("Triager")
        if fails and not tri_failed:
            ex["outcome"] = "failed" if "explorer" in by else "blocked"
            ex["reason_raw"], ex["reason"] = fails[-1].strip(), norm_reason(fails[-1])
        elif "explorer" in by:
            ex["outcome"] = "failed" if by["explorer"]["is_error"] else "ok"
            sev = re.findall(r"\b(?:S\d|FEAT): (\d+)", by["explorer"]["result"])
            if sev: ex["extra"]["findings"] = sum(map(int, sev))
        ex["wall_s"] = by["explorer"]["agent_s"] if "explorer" in by else ex["wall_s"]
        out.append(ex)
        if "triager" in by or tri_failed:
            tr = _base(name, d, kind, target, ts, "ticket-triager", [by["triager"]] if "triager" in by else [], log)
            tr["wall_s"] = by["triager"]["agent_s"] if "triager" in by else None
            if tri_failed:
                tr["outcome"], tr["reason_raw"], tr["reason"] = "failed", fails[-1].strip(), norm_reason(fails[-1])
            elif done:
                tr["outcome"] = "ok"
                m = re.match(r"(\d+) new draft", done.group(1))
                tr["extra"]["drafts"] = int(m.group(1)) if m else 0
            out.append(tr)
        for r in out: r["extra"]["broken_files"] = broken
        return out

    agent = AGENT_OF.get(kind)
    if not agent:   # generic fallback: a runner added later — the injected definition names the agent
        try: agent = re.sub(r"-trusted$", "", next(iter(json.load(open(os.path.join(d, "agents.json"))))))
        except Exception: agent = kind
    r = _base(name, d, kind, target, ts, agent, stages, log)
    r["extra"]["broken_files"] = broken
    r["retries"] = sum(s["name"].endswith("-retry") for s in stages)

    if kind == "fix":
        m = re.search(r"-rev(\d+)$", target)
        r["extra"]["revision"] = int(m.group(1)) if m else 0
        nochange = "revision made no code change" in log
        _settle(r, log, stages, bool(re.search(r"\] committed \w+", log)) or nochange)
        if r["outcome"] == "ok": r["verdict"] = "NO CHANGE" if nochange else "COMMITTED"
    elif kind == "review":
        rev = _read(os.path.join(d, "review.md"))
        m = re.search(rf"^\*\*Verdict: {REVIEW_V}\*\*", rev, re.M)
        _settle(r, log, stages, bool(m))
        if m and r["outcome"] == "ok": r["verdict"] = m.group(1)
        r["retries"] = max(r["retries"], len(re.findall(r"INVALID citations — retrying", log)))
        mm = re.search(r"mutation check: (PASS|FAIL|WEAK|NO TESTS|NOT APPLICABLE)", log)
        if mm: r["extra"]["mutation"] = mm.group(1)
    elif kind == "verify":
        m = re.findall(rf"\] DONE: {VERIFY_V}", log)
        _settle(r, log, stages, bool(m))
        if m and r["outcome"] == "ok": r["verdict"] = m[-1]
        p = re.findall(rf"proof verdict: {VERIFY_V}", log)
        if p: r["extra"]["proof"] = p[-1]
        r["extra"]["downgraded"] = "agent downgraded" in log
    elif kind == "resolve":
        _settle(r, log, stages, "merge commit" in log)
        if r["outcome"] == "ok": r["verdict"] = "RESOLVED"
    elif kind == "respond":
        nochange = "no code change" in log
        _settle(r, log, stages, bool(re.search(r"\] committed \w+", log)) or nochange)
        if not FAIL.search(log) and "nothing to respond to" in log: r["outcome"], r["verdict"] = "ok", "NOTHING TO DO"
        elif r["outcome"] == "ok": r["verdict"] = "NO CHANGE" if nochange else "COMMITTED"
        m = re.search(r"· round (\d+)", log)
        if m: r["extra"]["round"] = int(m.group(1))
    elif kind == "analysis":
        _settle(r, log, stages, "] report written" in log)
    else:   # generic: any FAILED line fails it; otherwise an error-free agent result is a success
        _settle(r, log, stages, bool(stages))
        m = re.findall(r"\] DONE: ([A-Z][A-Z ]+)", log)
        if m and r["outcome"] == "ok": r["verdict"] = m[-1].strip()
    if kind in ("review", "verify", "resolve", "respond") and r["pr"] and r["issue"] is None:
        try:   # the runner saved the PR facts: branch fix/<issue>-… or "Fixes #N" links the PR to its issue
            pj = json.load(open(os.path.join(d, "pr.json")))
            m = re.match(r"fix/(\d+)-", pj.get("headRefName") or "") or re.search(r"(?:Fixes|Closes|Resolves)\s+#(\d+)", pj.get("body") or "", re.I)
            if m: r["issue"] = int(m.group(1))
        except Exception: pass
    return [r]


# ---------- top-level logs (no cost of their own: the money is in the run directories) ----------
def parse_loop_log(path):
    name = os.path.basename(path)[:-4]
    kind, target, ts = parse_name(name)
    log = _read(path)
    fin = re.search(r"final: (.+?) after (\d+) revision\(s\)(?:; browser: (.+))?$", log, re.M)
    done = re.search(r"\] DONE: (\S+/pull/(\d+)) — (.+)$", log, re.M)
    bad = re.findall(r"\] (fixer did not produce a commit|review \w+ failed|push failed|gh pr create failed|revision failed)[^\n]*", log)
    return {"file": name, "ts": iso(ts), "issue": int(target) if target.isdigit() else None,
            "final": (done.group(3) if done else fin.group(1) if fin else None), "revisions": int(fin.group(2)) if fin else None,
            "browser": fin.group(3).strip() if fin and fin.group(3) else None, "pr": int(done.group(2)) if done else None,
            "outcome": "ok" if done else "local" if "NO_PUSH=1" in log else "failed", "reason": bad[-1] if bad and not done else None,
            "wall_s": wall_seconds(log)}


def parse_orchestrator_log(path):
    """One file can hold several sessions (same minute); each starts at a 'lock:' line."""
    name = os.path.basename(path)[:-4]
    ts = re.search(TS, name).group(0)
    out = []
    for chunk in re.split(r"(?m)^(?=\[\d\d:\d\d:\d\d\] lock:)", _read(path)):
        if not chunk.strip(): continue
        stop = re.search(r"\] stop: ([^\n]*)", chunk)
        done = re.search(r"done: (\d+) item\(s\) · (\d+) ok · \$([\d.]+)", chunk)
        why = stop.group(1) if stop else None
        cls = None if not why else "budget" if why.startswith("budget") else "queue empty" if why.startswith("queue empty") \
            else "pr cap" if why.startswith("pr cap") else "max items" if why.startswith("reached max") \
            else "kill switch" if why.startswith("kill switch") else "lock" if why.startswith("lock") else "other"
        out.append({"file": name, "ts": iso(ts), "dry_run": "dry run" in chunk, "stop": cls,
                    "items": int(done.group(1)) if done else None, "ok": int(done.group(2)) if done else None,
                    "refused": bool(re.search(r"lock: another run", chunk))})
    return out


def read_history(path):
    out = []
    for line in _read(path).splitlines():
        try:
            h = json.loads(line)
            out.append({"ts": iso(h["at"]), "ok": bool(h.get("ok")), "dry_run": bool(h.get("dry_run")), "cost_usd": float(h.get("cost") or 0),
                        "what": h.get("action") or ("resolve" if "pr" in h and "issue" not in h else "fix"), "verdict": h.get("verdict")})
        except Exception: continue
    return out


def scan(runs_dir, history=None, exclude=()):
    """→ {'runs': [...], 'loops': [...], 'orchestrator': [...], 'history': [...], 'unparsed': [{'dir','why'}], 'dirs_seen', 'logs_seen', 'other_logs'}"""
    runs, unparsed, loops, orch, other, seen, logs = [], [], [], [], [], 0, 0
    for p in sorted(glob.glob(os.path.join(runs_dir, "*"))):
        name = os.path.basename(p)
        if name in exclude: continue
        if os.path.isdir(p):
            seen += 1
            try: runs += parse_dir(p)
            except Exception as e: unparsed.append({"dir": name, "why": str(e)[:80]})
        elif name.endswith(".log"):
            logs += 1
            try:
                if name.startswith("loop-"): loops.append(parse_loop_log(p))
                elif name.startswith("orchestrator-"): orch += parse_orchestrator_log(p)
                else: other.append(name)
            except Exception: other.append(name)
    return {"runs": runs, "loops": loops, "orchestrator": orch, "history": read_history(history) if history else [],
            "unparsed": unparsed, "dirs_seen": seen, "logs_seen": logs, "other_logs": other}


if __name__ == "__main__":
    s = scan(sys.argv[1])
    for r in s["runs"]:
        print(f"{r['dir']:42s} {r['agent']:18s} {'eval' if r['eval'] else 'prod'} {r['outcome']:10s} ${r['cost_usd']:.2f} "
              f"{r['wall_s'] or 0:>5.0f}s den {len(r['denials'])} {r['verdict'] or ''} {('· ' + r['reason']) if r['reason'] else ''}")
    for u in s["unparsed"]: print(f"UNPARSED {u['dir']}: {u['why']}")
    print(f"{len(s['runs'])} records from {s['dirs_seen']} dirs · {len(s['unparsed'])} unparsed · {len(s['loops'])} loop logs · {len(s['orchestrator'])} orchestrator sessions")
