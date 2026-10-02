#!/usr/bin/env python3
"""Orchestrator run loop: guards → queue → fix_and_review → record → repeat.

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


def orchestrate(queue_fn, fixer_fn, guard_fn, state, max_items, dry_run, log):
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
                              state, max_items, dry, log)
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
