#!/usr/bin/env python3
"""Orchestrator run loop: guards → resolve conflicting agent PRs → answer review feedback → queue → fix_and_review → record → repeat.

  python3 qa/orchestrator/run.py --dry-run          walk the loop, start nothing
  python3 qa/orchestrator/run.py [--max-items 3]    real run (one lock, budget-guarded)

The loop (`orchestrate`) takes its queue, fixer and guards as functions, so tests drive every path
with fakes (test_run.py) — no GitHub, no agents, no money.
"""
import datetime as dt, json, os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
QA = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import guards, work_queue  # noqa: E402

HISTORY = os.path.join(HERE, "history.jsonl")


def orchestrate(queue_fn, fixer_fn, guard_fn, state, max_items, dry_run, log,
                conflicts_fn=lambda: [], resolver_fn=None, responses_fn=lambda: [], responder_fn=None):
    """Process ready issues until the queue is empty, a guard blocks, or max_items is reached.
    queue_fn() -> rows (work_queue format) · fixer_fn(issue) -> {'ok', 'pr', 'verdict', 'cost'}
    guard_fn() -> [(ok, reason)] · state: dict mutated via guards.record_attempt
    Returns a list of per-item results (for the digest)."""
    results, tried = [], set()
    while len(results) < max_items:
        blocked = [why for ok, why in guard_fn() if not ok]
        if blocked:
            log(f"stop: {blocked[0]}")
            break
        # 1) unblock existing agent PRs first: a conflicting PR is finished work nobody can merge
        conflicts = [n for n in conflicts_fn() if f"pr-{n}" not in tried
                     and state.get("issues", {}).get(f"pr-{n}", {}).get("failed_attempts", 0) < guards.CONFIG["max_attempts"]]
        if conflicts and resolver_fn:
            n = conflicts[0]; tried.add(f"pr-{n}")
            if dry_run:
                log(f"would resolve conflicts on PR #{n}")
                results.append({"pr": n, "dry_run": True}); continue
            log(f"resolving conflicts on PR #{n}")
            out = resolver_fn(n)
            fails = guards.record_attempt(state, f"pr-{n}", out["ok"])
            log(f"PR #{n}: {'conflicts resolved' if out['ok'] else f'resolution FAILED (attempt {fails})'} · ${out.get('cost', 0):.2f}")
            results.append({"pr": n, **out, "failed_attempts": fails}); continue
        # 2) then answer review feedback: an agent PR with open change requests is unfinished work
        waiting = [n for n in (responses_fn() if responder_fn else []) if f"resp-{n}" not in tried
                   and state.get("issues", {}).get(f"resp-{n}", {}).get("failed_attempts", 0) < guards.CONFIG["max_attempts"]]
        if waiting:
            n = waiting[0]; tried.add(f"resp-{n}")
            if dry_run:
                log(f"would answer review feedback on PR #{n}")
                results.append({"pr": n, "action": "respond", "dry_run": True}); continue
            log(f"answering review feedback on PR #{n}")
            out = responder_fn(n)
            fails = guards.record_attempt(state, f"resp-{n}", out["ok"])
            log(f"PR #{n}: " + (f"feedback answered · re-review {out.get('verdict') or '—'}" if out["ok"] else f"response FAILED (attempt {fails})")
                + f" · ${out.get('cost', 0):.2f}")
            results.append({"pr": n, "action": "respond", **out, "failed_attempts": fails}); continue
        # 3) then new work from the queue
        ready = [r for r in queue_fn() if r["status"] == "ready" and r["issue"] not in tried]
        if not ready:
            log("stop: queue empty — nothing an agent may work on now")
            break
        item = ready[0]; tried.add(item["issue"])
        if dry_run:
            log(f"would run fix_and_review on #{item['issue']} ({item['why']}) — {item['title'][:60]}")
            results.append({"issue": item["issue"], "dry_run": True})
            continue
        log(f"running #{item['issue']} — {item['title'][:60]}")
        out = fixer_fn(item["issue"])
        fails = guards.record_attempt(state, item["issue"], out["ok"])
        res = {"issue": item["issue"], **out, "failed_attempts": fails}
        if out["ok"]:
            log(f"#{item['issue']}: PR {out.get('pr')} · verdict {out.get('verdict')} · ${out.get('cost', 0):.2f}")
        else:
            log(f"#{item['issue']}: FAILED (attempt {fails} of {guards.CONFIG['max_attempts']})"
                + (" → now needs a human" if fails >= guards.CONFIG["max_attempts"] else ""))
        results.append(res)
    else:
        log(f"stop: reached max {max_items} item(s) for this run")
    return results


# ---------- real implementations ----------
def real_fixer(issue):
    spent_before = guards.sum_costs(guards.cost_records(), dt.date.today())
    p = subprocess.run([os.path.join(QA, "fix_and_review.sh"), str(issue)], capture_output=True, text=True)
    kv = dict(re.findall(r"^(PR|VERDICT)=(.*)$", p.stdout, re.M))
    cost = guards.sum_costs(guards.cost_records(), dt.date.today()) - spent_before
    return {"ok": p.returncode == 0 and "PR" in kv, "pr": kv.get("PR"), "verdict": kv.get("VERDICT"),
            "cost": round(cost, 2), "tail": p.stdout.strip().splitlines()[-3:]}


def real_conflicts():
    prs = json.loads(subprocess.run(["gh", "pr", "list", "--state", "open", "--limit", "200", "--json",
                                     "number,headRefName,mergeable"], capture_output=True, text=True, check=True).stdout)
    return [p["number"] for p in prs if p["headRefName"].startswith("fix/") and p["mergeable"] == "CONFLICTING"]


def real_resolver(pr):
    spent_before = guards.sum_costs(guards.cost_records(), dt.date.today())
    p = subprocess.run([os.path.join(QA, "resolve_conflicts.sh"), str(pr)], capture_output=True, text=True)
    cost = guards.sum_costs(guards.cost_records(), dt.date.today()) - spent_before
    return {"ok": p.returncode == 0 and f"RESOLVED={pr}" in p.stdout, "cost": round(cost, 2),
            "tail": p.stdout.strip().splitlines()[-3:]}


def real_responses():
    """Open agent PRs (not conflicting — those are resolved first) with unanswered review feedback."""
    prs = json.loads(subprocess.run(["gh", "pr", "list", "--state", "open", "--limit", "200", "--json",
                                     "number,headRefName,mergeable"], capture_output=True, text=True, check=True).stdout)
    out = []
    for p in prs:
        if p["headRefName"].startswith("fix/") and p["mergeable"] != "CONFLICTING":
            r = subprocess.run([sys.executable, os.path.join(QA, "lib", "pr_feedback.py"), str(p["number"])], capture_output=True, text=True)
            if "STATUS=respond" in r.stdout: out.append(p["number"])
    return out


def real_responder(pr):
    spent_before = guards.sum_costs(guards.cost_records(), dt.date.today())
    p = subprocess.run([os.path.join(QA, "respond_to_review.sh"), str(pr)], capture_output=True, text=True)
    kv = dict(re.findall(r"^(RESPONDED|VERDICT)=(.*)$", p.stdout, re.M))
    cost = guards.sum_costs(guards.cost_records(), dt.date.today()) - spent_before
    return {"ok": p.returncode in (0, 3) and kv.get("RESPONDED") == str(pr), "verdict": kv.get("VERDICT"),   # 3 = answered, no code change
            "cost": round(cost, 2), "tail": p.stdout.strip().splitlines()[-3:]}


def real_guards():
    return [g for g in guards.check_all(take_lock=False) if not g[1].startswith("lock:")]   # lock is held by us


def main():
    dry = "--dry-run" in sys.argv
    max_items = int(sys.argv[sys.argv.index("--max-items") + 1]) if "--max-items" in sys.argv else 3
    ts = dt.datetime.now().strftime("%Y-%m-%dT%H%M")
    os.makedirs(os.path.join(QA, "runs"), exist_ok=True)
    logf = open(os.path.join(QA, "runs", f"orchestrator-{ts}.log"), "a")
    def log(msg):
        line = f"[{dt.datetime.now():%H:%M:%S}] {msg}"; print(line, flush=True); logf.write(line + "\n"); logf.flush()

    got, why = (True, "lock: not taken (dry run)") if dry else guards.acquire_lock()
    log(why)
    if not got:
        return 2
    try:
        state = json.load(open(guards.STATE)) if os.path.exists(guards.STATE) else {"issues": {}}
        results = orchestrate(lambda: work_queue.classify(*work_queue.fetch(), state), real_fixer, real_guards,
                              state, max_items, dry, log, conflicts_fn=real_conflicts, resolver_fn=real_resolver,
                              responses_fn=real_responses, responder_fn=real_responder)
        if not dry:
            json.dump(state, open(guards.STATE, "w"), indent=1)
            with open(HISTORY, "a") as h:
                for r in results: h.write(json.dumps({"at": ts, **r}) + "\n")
        log(f"done: {len(results)} item(s) · {sum(r.get('ok', False) for r in results)} ok · "
            f"${sum(r.get('cost', 0) for r in results):.2f}")
        return 0
    finally:
        if not dry:
            guards.release_lock()


if __name__ == "__main__":
    sys.exit(main())
