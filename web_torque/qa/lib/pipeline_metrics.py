#!/usr/bin/env python3
"""Agent-pipeline performance metrics over a time window — deterministic, $0, no model calls.

  python3 qa/lib/pipeline_metrics.py --runs-dir qa/runs [--days 7 | --since 2026-10-01] [--now 2026-10-02T23:59]
          [--prs prs.json] [--history qa/orchestrator/history.jsonl] [--config qa/orchestrator/config.json]
          [--thresholds qa/lib/pipeline_thresholds.json] [--json metrics.json] [--md tables.md]

Input: run records from pipeline_runs.scan(). Output: metrics.json (every number the report may quote) and a
markdown table section. The window is [now - days, now); the trend compares it with the equal window before.

Unit convention in metrics.json (qa/lib/pipeline_check.py relies on it to verify the analyst's numbers):
  key ends _usd → dollars · _pct → percent · _s → seconds · every other integer → a count ("N runs").
`compute()` and `find_anomalies()` are pure (tested in test_pipeline_metrics.py); main() does the I/O.
"""
import argparse, datetime as dt, json, os, statistics, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pipeline_runs  # noqa: E402

FIX_PIPELINE = ("fix", "review", "verify", "resolve", "respond")   # kinds whose cost counts toward "cost per merged fix"


def pct(n, d):
    return round(100.0 * n / d, 1) if d else None

def usd(x):
    return None if x is None else round(x, 2)

def _when(ts):
    return dt.datetime.fromisoformat(ts)

def _med(xs):
    return statistics.median(xs) if xs else None

def _in(ts, a, b):
    return a <= _when(ts) < b

def _local(ts):
    """GitHub timestamps are UTC ('…Z'); run names are local time. → naive local ISO string (minutes)."""
    if not ts: return None
    d = dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))
    return (d.astimezone().replace(tzinfo=None) if d.tzinfo else d).isoformat(timespec="minutes")


# ---------- per agent ----------
def agent_stats(rs):
    """rs: the records of ONE agent inside ONE window."""
    n = len(rs)
    by = lambda o, sub=rs: sum(r["outcome"] == o for r in sub)
    prod = [r for r in rs if not r["eval"]]
    costs = [r["cost_usd"] for r in rs if r["cost_usd"] > 0]
    walls = [r["wall_s"] for r in rs if r["wall_s"] and r["cost_usd"] > 0]
    total = sum(r["cost_usd"] for r in rs)
    costliest = max(rs, key=lambda r: r["cost_usd"]) if costs else None
    reasons = {}
    for r in rs:
        if r["reason"]:
            e = reasons.setdefault((r["reason"], r["outcome"]), {"reason": r["reason"], "outcome": r["outcome"], "runs": 0, "sample_runs": []})
            e["runs"] += 1; e["sample_runs"].append(r["dir"])
    sigs = {}
    for r in rs:
        for s in r["denials"]:
            e = sigs.setdefault(s, {"signature": s, "denials": 0, "in_runs": set()})
            e["denials"] += 1; e["in_runs"].add(r["dir"])
    all_den = [s for r in rs for s in r["denials"]]
    targets = {}
    for r in prod:
        if r["kind"] != "qa":   # a QA charter is scheduled, not re-run
            targets[r["target"].split("-rev")[0]] = targets.get(r["target"].split("-rev")[0], 0) + 1
    most = max(targets.items(), key=lambda kv: kv[1]) if targets else (None, 0)
    stages = {}
    for r in rs:
        for s in r["stages"]:
            e = stages.setdefault(s["name"], {"calls": 0, "cost": 0.0})
            e["calls"] += 1; e["cost"] += s["cost_usd"]
    verdicts = {}
    for r in rs:
        if r["verdict"]: verdicts[r["verdict"]] = verdicts.get(r["verdict"], 0) + 1
    with_den = sum(bool(r["denials"]) for r in rs)
    return {
        "runs": n, "prod_runs": len(prod), "eval_runs": n - len(prod),
        "ok": by("ok"), "failed": by("failed"), "blocked": by("blocked"), "incomplete": by("incomplete"),
        "ok_pct": pct(by("ok"), n), "failure_rate_pct": pct(by("failed") + by("incomplete"), n), "blocked_pct": pct(by("blocked"), n),
        "prod_ok": by("ok", prod), "prod_failed": by("failed", prod) + by("incomplete", prod), "prod_blocked": by("blocked", prod),
        "prod_failure_rate_pct": pct(by("failed", prod) + by("incomplete", prod), len(prod)),
        "top_failure_reasons": sorted(reasons.values(), key=lambda e: (-e["runs"], e["reason"]))[:5],
        "cost_usd": usd(total), "cost_mean_usd": usd(statistics.mean(costs)) if costs else None,
        "cost_p50_usd": usd(_med(costs)), "cost_max_usd": usd(max(costs)) if costs else None,
        "cost_max_run": costliest["dir"] if costliest else None,
        "cost_per_ok_usd": usd(total / by("ok")) if by("ok") else None,
        "wasted_usd": usd(sum(r["cost_usd"] for r in rs if r["outcome"] in ("failed", "incomplete"))),
        "wall_p50_s": round(_med(walls)) if walls else None, "wall_max_s": round(max(walls)) if walls else None,
        "agent_p50_s": round(_med([r["agent_s"] for r in rs if r["agent_s"]])) if any(r["agent_s"] for r in rs) else None,
        "turns_mean": round(statistics.mean([r["turns"] for r in rs if r["turns"]]), 1) if any(r["turns"] for r in rs) else None,
        "out_tokens_mean": round(statistics.mean([r["out_tokens"] for r in rs if r["out_tokens"]])) if any(r["out_tokens"] for r in rs) else None,
        "denials": {"total": len(all_den), "runs_with_denials": with_den, "runs_with_denials_pct": pct(with_den, n),
                    "compound": sum(s.endswith("(compound)") for s in all_den), "plain": sum(not s.endswith("(compound)") for s in all_den),
                    "by_signature": [{"signature": e["signature"], "denials": e["denials"], "runs": len(e["in_runs"]),
                                      "share_of_runs_pct": pct(len(e["in_runs"]), n), "sample_runs": sorted(e["in_runs"])[:3]}
                                     for e in sorted(sigs.values(), key=lambda e: (-len(e["in_runs"]), -e["denials"], e["signature"]))[:8]]},
        "retries": {"total": sum(r["retries"] for r in rs), "runs_with_retry": sum(r["retries"] > 0 for r in rs)},
        "reruns": {"targets": len(targets), "max_runs_per_target": most[1], "most_rerun_target": most[0]},
        "stages": {k: {"calls": v["calls"], "cost_usd": usd(v["cost"]), "cost_mean_usd": usd(v["cost"] / v["calls"])} for k, v in sorted(stages.items())},
        "verdicts": dict(sorted(verdicts.items())),
    }


def trend(cur, prev):
    """Current vs previous window for one agent. None where the previous window has nothing to compare."""
    if not prev or not prev["runs"]:
        return {"prev_runs": 0, "prev_cost_usd": 0.0, "prev_cost_mean_usd": None, "prev_failure_rate_pct": None,
                "cost_mean_change_pct": None, "failure_rate_change_pct": None, "runs_change": cur["runs"]}
    cm = None
    if cur["cost_mean_usd"] and prev["cost_mean_usd"]:
        cm = round(100.0 * (cur["cost_mean_usd"] - prev["cost_mean_usd"]) / prev["cost_mean_usd"], 1)
    fr = None
    if cur["failure_rate_pct"] is not None and prev["failure_rate_pct"] is not None:
        fr = round(cur["failure_rate_pct"] - prev["failure_rate_pct"], 1)
    return {"prev_runs": prev["runs"], "prev_cost_usd": prev["cost_usd"], "prev_cost_mean_usd": prev["cost_mean_usd"],
            "prev_failure_rate_pct": prev["failure_rate_pct"], "cost_mean_change_pct": cm, "failure_rate_change_pct": fr,
            "runs_change": cur["runs"] - prev["runs"]}


# ---------- pipeline level ----------
def _key(r, pr_issue):
    """One identity per unit of work: the issue when known (directly, or through its PR), else the PR, else the eval label."""
    if r["issue"] is not None: return f"issue:{r['issue']}"
    if r["pr"] is not None: return f"issue:{pr_issue[r['pr']]}" if r["pr"] in pr_issue else f"pr:{r['pr']}"
    return f"eval:{r['target']}"


def pipeline_stats(rs, loops, orch, history, prs, a, b, cap):
    prod = [r for r in rs if not r["eval"]]
    pr_issue = {}
    for p in prs or []:
        import re
        m = re.match(r"fix/(\d+)-", p.get("headRefName") or "") or re.search(r"(?:Fixes|Closes|Resolves)\s+#(\d+)", p.get("body") or "", re.I)
        if m: pr_issue[p["number"]] = int(m.group(1))
    for l in loops:
        if l["pr"] and l["issue"]: pr_issue.setdefault(l["pr"], l["issue"])
    for r in rs:
        if r["pr"] and r["issue"]: pr_issue.setdefault(r["pr"], r["issue"])
    latest = lambda kind, sub: {k: v for k, v in sorted(((_key(r, pr_issue), r) for r in sub if r["kind"] == kind and r["verdict"]),
                                                         key=lambda kv: kv[1]["ts"])}
    ex = [r for r in prod if r["agent"] == "app-explorer"]
    tri = [r for r in prod if r["agent"] == "ticket-triager"]
    fixes = [r for r in prod if r["kind"] == "fix"]
    attempted = {r["issue"] for r in fixes}
    committed = {r["issue"] for r in fixes if r["outcome"] == "ok" and r["verdict"] == "COMMITTED"}
    rev, ver = latest("review", prod), latest("verify", prod)
    wloops = [l for l in loops if _in(l["ts"], a, b)]
    opened = {l["pr"] for l in wloops if l["pr"]}
    merged = None
    if prs is not None:
        agent_prs = [p for p in prs if (p.get("headRefName") or "").startswith("fix/")]
        opened |= {p["number"] for p in agent_prs if p.get("createdAt") and _in(_local(p["createdAt"]), a, b)}
        merged = sum(1 for p in agent_prs if p.get("mergedAt") and _in(_local(p["mergedAt"]), a, b))
    funnel = {
        "explorations_ok": sum(r["outcome"] == "ok" for r in ex), "findings": sum(r["extra"].get("findings", 0) for r in ex),
        "ticket_drafts": sum(r["extra"].get("drafts", 0) for r in tri),
        "fix_issues_attempted": len(attempted), "fix_issues_committed": len(committed),
        "reviewed": len(rev), "review_recommend_merge": sum(r["verdict"] == "RECOMMEND MERGE" for r in rev.values()),
        "browser_checked": len(ver), "browser_verified": sum(r["verdict"] == "VERIFIED" for r in ver.values()),
        "prs_opened": len(opened), "merged": merged,
    }
    funnel["conversion"] = {
        "drafts_per_finding_pct": pct(funnel["ticket_drafts"], funnel["findings"]),
        "committed_of_attempted_pct": pct(len(committed), len(attempted)),
        "recommend_of_reviewed_pct": pct(funnel["review_recommend_merge"], len(rev)),
        "verified_of_checked_pct": pct(funnel["browser_verified"], len(ver)),
        "merged_of_opened_pct": pct(merged, len(opened)) if merged is not None else None,
    }
    fix_cost = sum(r["cost_usd"] for r in prod if r["kind"] in FIX_PIPELINE)
    # reviewer vs verifier on the same unit of work (all runs, evals included): latest verdict of each
    arev, aver = latest("review", rs), latest("verify", rs)
    cases = []
    for k in sorted(set(arev) & set(aver)):
        rv, vv = arev[k]["verdict"], aver[k]["verdict"]
        if (rv == "RECOMMEND MERGE") != (vv == "VERIFIED"):
            cases.append({"target": k, "review": rv, "review_run": arev[k]["dir"], "browser": vv, "browser_run": aver[k]["dir"]})
    pairs = len(set(arev) & set(aver))
    vd = lambda kind: (lambda d: dict(sorted(d.items())))({v: sum(r["verdict"] == v for r in rs if r["kind"] == kind)
                                                          for v in {r["verdict"] for r in rs if r["kind"] == kind and r["verdict"]}})
    proofs = [r for r in rs if r["kind"] == "verify" and r["extra"].get("proof")]
    days = {}
    for r in rs: days[r["ts"][:10]] = days.get(r["ts"][:10], 0.0) + r["cost_usd"]
    daily = [{"date": d, "cost_usd": usd(c), "pct_of_cap_pct": pct(c, cap) if cap else None} for d, c in sorted(days.items())]
    worch = [o for o in orch if _in(o["ts"], a, b)]
    stops = {}
    for o in worch:
        if o["stop"] and not o["dry_run"]: stops[o["stop"]] = stops.get(o["stop"], 0) + 1
    whist = [h for h in history if _in(h["ts"], a, b) and not h["dry_run"]]
    revs = [r["extra"].get("revision", 0) for r in fixes if r["extra"].get("revision")]
    return {
        "runs": len(rs), "prod_runs": len(prod), "eval_runs": len(rs) - len(prod),
        "ok": sum(r["outcome"] == "ok" for r in rs), "failed": sum(r["outcome"] == "failed" for r in rs),
        "blocked": sum(r["outcome"] == "blocked" for r in rs), "incomplete": sum(r["outcome"] == "incomplete" for r in rs),
        "cost_usd": usd(sum(r["cost_usd"] for r in rs)), "prod_cost_usd": usd(sum(r["cost_usd"] for r in prod)),
        "eval_cost_usd": usd(sum(r["cost_usd"] for r in rs if r["eval"])),
        "wasted_usd": usd(sum(r["cost_usd"] for r in rs if r["outcome"] in ("failed", "incomplete"))),
        "funnel": funnel,
        "fix_pipeline_cost_usd": usd(fix_cost),
        "cost_per_merged_fix_usd": usd(fix_cost / merged) if merged else None,
        "cost_per_committed_fix_usd": usd(fix_cost / len(committed)) if committed else None,
        "verdicts": {"reviewer": vd("review"), "verifier": vd("verify")},
        "verifier_proof": {"runs_with_proof": len(proofs), "agent_downgraded": sum(bool(r["extra"].get("downgraded")) for r in proofs),
                           "agent_contradicted_proof": sum("contradicts" in (r["reason"] or "") for r in rs if r["kind"] == "verify")},
        "reviewer_vs_verifier": {"pairs": pairs, "disagreements": len(cases), "disagreement_pct": pct(len(cases), pairs), "cases": cases},
        "revisions": {"revision_runs": len(revs), "issues_revised": len({r["issue"] for r in fixes if r["extra"].get("revision")}),
                      "max_round": max(revs) if revs else 0,
                      "loops": len(wloops), "loops_ok": sum(l["outcome"] == "ok" for l in wloops),
                      "loops_with_revision": sum((l["revisions"] or 0) > 0 for l in wloops)},
        "daily_cap_usd": cap, "daily_spend": daily,
        "max_day_usd": usd(max(days.values())) if days else None, "max_day": max(days, key=days.get) if days else None,
        "max_day_pct_of_cap_pct": pct(max(days.values()), cap) if days and cap else None,
        "days_over_cap": sum(c > cap for c in days.values()) if cap else None,
        "orchestrator": {"sessions": sum(not o["dry_run"] for o in worch), "dry_runs": sum(o["dry_run"] for o in worch),
                         "stops": dict(sorted(stops.items())), "items": len(whist), "items_ok": sum(h["ok"] for h in whist),
                         "items_cost_usd": usd(sum(h["cost_usd"] for h in whist))},
    }


# ---------- anomalies ----------
def find_anomalies(m, cfg):
    """Explicit rules, explicit thresholds (pipeline_thresholds.json). Each anomaly carries the numbers and the runs to sample."""
    out, mn = [], cfg["min_runs"]
    def add(rule, agent, score, message, evidence, runs):
        out.append({"rule": rule, "agent": agent, "score": round(score, 2), "message": message, "evidence": evidence, "sample_runs": runs[:3]})
    agents = m["agents"]
    for name, a in agents.items():
        t = a["trend"]
        # failure-rate spike: production runs only — eval runs include deliberate negative cases
        fr = a["prod_failure_rate_pct"]
        if a["prod_runs"] >= mn and fr is not None and fr >= cfg["failure_rate_pct"]:
            top = next((r for r in a["top_failure_reasons"] if r["outcome"] == "failed"), None)
            add("failure_rate", name, 100 + fr,
                f"{a['prod_failed']} of {a['prod_runs']} production runs failed ({fr}%)" + (f"; top reason: {top['reason']} ({top['runs']} runs)" if top else ""),
                {"prod_failed": a["prod_failed"], "prod_runs": a["prod_runs"], "prod_failure_rate_pct": fr, "wasted_usd": a["wasted_usd"],
                 "top_reason": top["reason"] if top else None, "top_reason_runs": top["runs"] if top else 0},
                (top or {}).get("sample_runs", []))
        elif a["runs"] >= mn and t["prev_runs"] >= mn and (t["failure_rate_change_pct"] or 0) >= cfg["failure_rate_rise_pct"]:
            add("failure_rate_rise", name, 80 + t["failure_rate_change_pct"],
                f"failure rate rose from {t['prev_failure_rate_pct']}% to {a['failure_rate_pct']}%",
                {"failure_rate_pct": a["failure_rate_pct"], "prev_failure_rate_pct": t["prev_failure_rate_pct"],
                 "failure_rate_change_pct": t["failure_rate_change_pct"]},
                [x for r in a["top_failure_reasons"] for x in r["sample_runs"]])
        # the same denied command in many runs: an allowlist gap (plain) or a prompt problem (compound)
        for s in a["denials"]["by_signature"]:
            if s["runs"] >= cfg["repeated_denial_runs"] and (s["share_of_runs_pct"] or 0) >= cfg["repeated_denial_share_pct"]:
                kind = "prompt (agent chains commands the allowlist denies)" if s["signature"].endswith("(compound)") else "allowlist (a plain command is not allowed)"
                add("repeated_denial", name, 60 + s["share_of_runs_pct"] / 2,
                    f"`{s['signature']}` denied in {s['runs']} of {a['runs']} runs ({s['share_of_runs_pct']}%) — likely {kind}",
                    {"signature": s["signature"], "runs": s["runs"], "denials": s["denials"], "share_of_runs_pct": s["share_of_runs_pct"]},
                    s["sample_runs"])
                break   # one per agent: the most widespread
        # cost: mean jumped vs the previous window, or one run far above this agent's median
        if a["runs"] >= mn and t["prev_runs"] >= mn and t["prev_cost_mean_usd"] and a["cost_mean_usd"] \
                and a["cost_mean_usd"] >= cfg["cost_spike_ratio"] * t["prev_cost_mean_usd"]:
            add("cost_spike", name, 70 + min(t["cost_mean_change_pct"], 200) / 4,
                f"mean cost per run rose from ${t['prev_cost_mean_usd']:.2f} to ${a['cost_mean_usd']:.2f} (+{t['cost_mean_change_pct']}%)",
                {"cost_mean_usd": a["cost_mean_usd"], "prev_cost_mean_usd": t["prev_cost_mean_usd"], "cost_mean_change_pct": t["cost_mean_change_pct"]},
                [a["cost_max_run"]] if a["cost_max_run"] else [])
        elif a["runs"] >= mn and a["cost_p50_usd"] and a["cost_max_usd"] >= cfg["cost_outlier_ratio"] * a["cost_p50_usd"]:
            add("cost_outlier", name, 40,
                f"one run cost ${a['cost_max_usd']:.2f} against a median of ${a['cost_p50_usd']:.2f}",
                {"cost_max_usd": a["cost_max_usd"], "cost_p50_usd": a["cost_p50_usd"]}, [a["cost_max_run"]])
        if a["reruns"]["max_runs_per_target"] >= cfg["rerun_target_runs"]:
            add("reruns", name, 45 + a["reruns"]["max_runs_per_target"],
                f"target {a['reruns']['most_rerun_target']} was run {a['reruns']['max_runs_per_target']} times in the window",
                {"most_rerun_target": a["reruns"]["most_rerun_target"], "max_runs_per_target": a["reruns"]["max_runs_per_target"]}, [])
    for name in cfg["expected_agents"]:
        if name not in agents:
            add("zero_runs", name, 20, "no runs in the window", {"runs": 0}, [])
    # the step that is consistently slowest: highest median wall time, by a clear margin over the rest
    timed = {n: a["wall_p50_s"] for n, a in agents.items() if a["wall_p50_s"] and a["runs"] >= mn}
    if len(timed) >= 2:
        slow = max(timed, key=timed.get)
        rest = statistics.median([v for n, v in timed.items() if n != slow])
        if rest and timed[slow] >= cfg["slowest_ratio"] * rest:
            add("slowest_step", slow, 30, f"median wall time {timed[slow]} s — the slowest step ({agents[slow]['wall_max_s']} s at worst)",
                {"wall_p50_s": timed[slow], "wall_max_s": agents[slow]["wall_max_s"], "others_median_wall_s": round(rest)}, [])
    p = m["pipeline"]
    if p["daily_cap_usd"] and p["max_day_pct_of_cap_pct"] is not None and p["max_day_pct_of_cap_pct"] >= cfg["budget_warn_pct"]:
        add("budget", "pipeline", 50 + min(p["max_day_pct_of_cap_pct"], 200) / 10,
            f"${p['max_day_usd']:.2f} spent on {p['max_day']} — {p['max_day_pct_of_cap_pct']}% of the ${p['daily_cap_usd']:.2f} daily cap",
            {"max_day_usd": p["max_day_usd"], "max_day_pct_of_cap_pct": p["max_day_pct_of_cap_pct"], "daily_cap_usd": p["daily_cap_usd"],
             "days_over_cap": p["days_over_cap"], "eval_cost_usd": p["eval_cost_usd"]}, [])
    out.sort(key=lambda x: (-x["score"], x["agent"], x["rule"]))
    return out


# ---------- the whole thing ----------
def compute(scan, now, days, cfg, cap=None, prs=None, since=None):
    b = now
    a = since if since else now - dt.timedelta(days=days)
    pa = a - (b - a)
    cur = [r for r in scan["runs"] if _in(r["ts"], a, b)]
    prev = [r for r in scan["runs"] if _in(r["ts"], pa, a)]
    names = sorted({r["agent"] for r in cur})
    agents = {}
    for n in names:
        agents[n] = agent_stats([r for r in cur if r["agent"] == n])
        pv = [r for r in prev if r["agent"] == n]
        agents[n]["trend"] = trend(agents[n], agent_stats(pv) if pv else None)
    pcost = sum(r["cost_usd"] for r in prev)
    ccost = sum(r["cost_usd"] for r in cur)
    m = {
        "window": {"start": a.isoformat(timespec="minutes"), "end": b.isoformat(timespec="minutes"),
                   "prev_start": pa.isoformat(timespec="minutes"), "days": round((b - a).total_seconds() / 86400, 1)},
        "parse": {"dirs_seen": scan["dirs_seen"], "records": len(scan["runs"]), "records_in_window": len(cur),
                  "unparsed_dirs": len(scan["unparsed"]), "unparsed": scan["unparsed"][:20],
                  "broken_result_files": sum(len(r["extra"].get("broken_files", [])) for r in cur if r["agent"] != "ticket-triager"),
                  "logs_seen": scan["logs_seen"]},
        "pipeline": pipeline_stats(cur, scan["loops"], scan["orchestrator"], scan["history"], prs, a, b, cap),
        "agents": agents,
        "trend": {"prev_runs": len(prev), "prev_cost_usd": usd(pcost), "cost_change_pct": round(100.0 * (ccost - pcost) / pcost, 1) if pcost else None},
    }
    m["anomalies"] = find_anomalies(m, cfg)
    return m


# ---------- markdown ----------
def _d(x, f="{}"):
    return "—" if x is None else f.format(x)

def render_md(m, runs_dir=""):
    p, w = m["pipeline"], m["window"]
    L = [f"## 📊 Agent pipeline analysis — {w['start'][:10]} → {w['end'][:10]} ({_d(w['days'])} days)", "",
         f"**{p['runs']} runs** ({p['prod_runs']} production, {p['eval_runs']} eval) · **${p['cost_usd']:.2f}** spent "
         f"(${p['prod_cost_usd']:.2f} production, ${p['eval_cost_usd']:.2f} eval) · ${p['wasted_usd']:.2f} on runs that failed · "
         f"{len(m['anomalies'])} anomal{'y' if len(m['anomalies']) == 1 else 'ies'}", "",
         "### Per agent", "",
         "| Agent | Runs (prod/eval) | ok | failed | blocked | Cost | Mean | p50 | Max | $/ok | Wall p50 | Denials (runs) | Retries |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for n, a in m["agents"].items():
        L.append(f"| {n} | {a['runs']} ({a['prod_runs']}/{a['eval_runs']}) | {a['ok']} | {a['failed'] + a['incomplete']} | {a['blocked']} | "
                 f"${a['cost_usd']:.2f} | {_d(a['cost_mean_usd'], '${:.2f}')} | {_d(a['cost_p50_usd'], '${:.2f}')} | {_d(a['cost_max_usd'], '${:.2f}')} | "
                 f"{_d(a['cost_per_ok_usd'], '${:.2f}')} | {_d(a['wall_p50_s'], '{} s')} | {a['denials']['total']} ({a['denials']['runs_with_denials']}) | {a['retries']['total']} |")
    L += ["", "_failed = an agent ran and the result was rejected, or the run died · blocked = a preflight check stopped it before any agent ran ($0)._", "",
          "### Where runs die", "", "| Agent | Outcome | Reason | Runs | Example |", "|---|---|---|---|---|"]
    rows = [(n, r) for n, a in m["agents"].items() for r in a["top_failure_reasons"]]
    for n, r in sorted(rows, key=lambda x: -x[1]["runs"]):
        L.append(f"| {n} | {r['outcome']} | {r['reason']} | {r['runs']} | `{r['sample_runs'][-1]}` |")
    if not rows: L.append("| — | — | no failed or blocked run in the window | 0 | — |")
    L += ["", "### Permission denials (same command denied again and again = allowlist gap or prompt problem)", "",
          "| Agent | Denied command | Denials | In runs | Share of runs |", "|---|---|---|---|---|"]
    drows = [(n, s) for n, a in m["agents"].items() for s in a["denials"]["by_signature"][:3]]
    for n, s in sorted(drows, key=lambda x: -x[1]["runs"])[:12]:
        L.append(f"| {n} | `{s['signature']}` | {s['denials']} | {s['runs']} | {_d(s['share_of_runs_pct'], '{}%')} |")
    if not drows: L.append("| — | no denials | 0 | 0 | — |")
    f, c = p["funnel"], p["funnel"]["conversion"]
    L += ["", "### Funnel (production runs)", "",
          "| Stage | Count | Conversion |", "|---|---|---|",
          f"| Explorations completed | {f['explorations_ok']} | |",
          f"| Findings reported | {f['findings']} | |",
          f"| Ticket drafts | {f['ticket_drafts']} | {_d(c['drafts_per_finding_pct'], '{}% of findings')} |",
          f"| Issues a fix was attempted on | {f['fix_issues_attempted']} | |",
          f"| Issues with a committed fix | {f['fix_issues_committed']} | {_d(c['committed_of_attempted_pct'], '{}% of attempted')} |",
          f"| Reviewed (latest verdict per issue) | {f['reviewed']} | |",
          f"| → RECOMMEND MERGE | {f['review_recommend_merge']} | {_d(c['recommend_of_reviewed_pct'], '{}% of reviewed')} |",
          f"| Browser-checked | {f['browser_checked']} | |",
          f"| → VERIFIED | {f['browser_verified']} | {_d(c['verified_of_checked_pct'], '{}% of checked')} |",
          f"| Agent PRs opened | {f['prs_opened']} | |",
          f"| Merged | {_d(f['merged'])} | {_d(c['merged_of_opened_pct'], '{}% of opened')} |", "",
          f"- Fix-pipeline cost (fix + review + verify + resolve + respond, production): **${p['fix_pipeline_cost_usd']:.2f}** · "
          f"per committed fix {_d(p['cost_per_committed_fix_usd'], '${:.2f}')} · per merged fix {_d(p['cost_per_merged_fix_usd'], '${:.2f}')}",
          f"- Reviewer verdicts: {', '.join(f'{k} {v}' for k, v in p['verdicts']['reviewer'].items()) or '—'}",
          f"- Verifier verdicts: {', '.join(f'{k} {v}' for k, v in p['verdicts']['verifier'].items()) or '—'}",
          f"- Reviewer vs verifier on the same work: {p['reviewer_vs_verifier']['disagreements']} disagreement(s) in {p['reviewer_vs_verifier']['pairs']} pair(s)"
          + "".join(f"\n  - `{x['review_run']}` {x['review']} vs `{x['browser_run']}` {x['browser']}" for x in p["reviewer_vs_verifier"]["cases"][:5]),
          f"- Revisions: {p['revisions']['revision_runs']} revision run(s) on {p['revisions']['issues_revised']} issue(s), max round {p['revisions']['max_round']} · "
          f"{p['revisions']['loops_ok']} of {p['revisions']['loops']} fix loops reached a PR",
          f"- Orchestrator: {p['orchestrator']['sessions']} session(s), stops: {', '.join(f'{k} {v}' for k, v in p['orchestrator']['stops'].items()) or '—'} · "
          f"{p['orchestrator']['items_ok']} of {p['orchestrator']['items']} item(s) ok",
          "", f"### Daily spend (cap {_d(p['daily_cap_usd'], '${:.2f}')}; dated by run start)", "", "| Day | Spend | Of cap |", "|---|---|---|"]
    for d in p["daily_spend"]:
        L.append(f"| {d['date']} | ${d['cost_usd']:.2f} | {_d(d['pct_of_cap_pct'], '{}%')}{' ⛔' if p['daily_cap_usd'] and d['cost_usd'] > p['daily_cap_usd'] else ''} |")
    t = m["trend"]
    L += ["", f"### Trend vs the previous {_d(w['days'])} days", "",
          f"Previous window: {t['prev_runs']} runs, ${t['prev_cost_usd']:.2f}" + (f" → spend change {t['cost_change_pct']:+}%" if t["cost_change_pct"] is not None else " — nothing to compare against"), ""]
    if t["prev_runs"]:
        L += ["| Agent | Runs (prev → now) | Mean cost (prev → now) | Failure rate (prev → now) |", "|---|---|---|---|"]
        for n, a in m["agents"].items():
            tr = a["trend"]
            L.append(f"| {n} | {tr['prev_runs']} → {a['runs']} | {_d(tr['prev_cost_mean_usd'], '${:.2f}')} → {_d(a['cost_mean_usd'], '${:.2f}')} | "
                     f"{_d(tr['prev_failure_rate_pct'], '{}%')} → {_d(a['failure_rate_pct'], '{}%')} |")
        L.append("")
    L += ["### Anomalies (rules in `qa/lib/pipeline_thresholds.json`)", ""]
    L += [f"{i}. **{x['agent']}** · `{x['rule']}` — {x['message']}" + (f" · e.g. `{x['sample_runs'][0]}`" if x["sample_runs"] else "")
          for i, x in enumerate(m["anomalies"], 1)] or ["None — no rule fired."]
    ps = m["parse"]
    L += ["", f"_Parsed {ps['records_in_window']} run record(s) in the window from {ps['dirs_seen']} director{'y' if ps['dirs_seen'] == 1 else 'ies'}"
              f"{' in `' + runs_dir + '`' if runs_dir else ''} · {ps['unparsed_dirs']} unparsed"
              + (f" ({', '.join(u['dir'] for u in ps['unparsed'][:4])})" if ps["unparsed"] else "")
              + f" · {ps['broken_result_files']} unreadable result file(s). Generated by `qa/lib/pipeline_metrics.py` — code only, no model calls._"]
    return "\n".join(L)


def render_brief(m):
    """What the analyst agent is pointed at: the ranked anomalies, their numbers, and the run directories to sample."""
    L = ["# Anomalies to investigate (ranked by the rules — most severe first)", "",
         f"Runs directory: {m['runs_dir']}", ""]
    for i, x in enumerate(m["anomalies"], 1):
        L += [f"## {i}. {x['agent']} — {x['rule']}", f"- {x['message']}", f"- numbers (from metrics.json): {json.dumps(x['evidence'], ensure_ascii=False)}"]
        L += [f"- sample run: {os.path.join(m['runs_dir'], d)}" for d in x["sample_runs"]] or ["- sample runs: none for this rule"]
        L.append("")
    if not m["anomalies"]: L.append("No anomaly rule fired in this window.")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs-dir", required=True); ap.add_argument("--days", type=float, default=7); ap.add_argument("--since")
    ap.add_argument("--now"); ap.add_argument("--prs"); ap.add_argument("--history"); ap.add_argument("--config")
    ap.add_argument("--thresholds", default=os.path.join(HERE, "pipeline_thresholds.json"))
    ap.add_argument("--json"); ap.add_argument("--md"); ap.add_argument("--brief"); ap.add_argument("--exclude", action="append", default=[])
    a = ap.parse_args()
    now = dt.datetime.fromisoformat(a.now) if a.now else dt.datetime.now()
    since = dt.datetime.fromisoformat(a.since) if a.since else None
    cfg = json.load(open(a.thresholds))
    cap = json.load(open(a.config)).get("daily_cap_usd") if a.config and os.path.exists(a.config) else None
    prs = None
    if a.prs and os.path.exists(a.prs):
        try: prs = json.load(open(a.prs))
        except Exception: prs = None
    scan = pipeline_runs.scan(a.runs_dir, a.history if a.history and os.path.exists(a.history) else None, exclude=a.exclude)
    m = compute(scan, now, a.days, cfg, cap=cap, prs=prs if isinstance(prs, list) else None, since=since)
    m["runs_dir"] = os.path.abspath(a.runs_dir)
    md = render_md(m, m["runs_dir"])
    if a.json: json.dump(m, open(a.json, "w"), indent=1, ensure_ascii=False)
    if a.md: open(a.md, "w").write(md + "\n")
    if a.brief: open(a.brief, "w").write(render_brief(m) + "\n")
    if not a.md: print(md)
    print(f"RUNS={m['pipeline']['runs']}"); print(f"ANOMALIES={len(m['anomalies'])}"); print(f"UNPARSED={m['parse']['unparsed_dirs']}")


if __name__ == "__main__":
    main()
