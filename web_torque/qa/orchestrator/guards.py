#!/usr/bin/env python3
"""Orchestrator guardrails. Pure decision functions (tested in test_guards.py) + thin I/O wrappers.

  python3 qa/orchestrator/guards.py --check     → evaluate every guard against real data, exit 1 if any blocks

Guards:  kill switch (qa/STOP) · lock (one run at a time, stale-lock recovery) · daily budget
         (actual spend from every agent run's JSON) · open agent PR cap · per-issue attempt cap
"""
import datetime as dt, glob, json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
QA = os.path.dirname(HERE)
CONFIG = json.load(open(os.path.join(HERE, "config.json")))
LOCK = os.path.join(HERE, "orchestrator.lock")
STOP = os.path.join(QA, "STOP")
STATE = os.path.join(HERE, "state.json")

# ---------- pure decisions ----------
def budget_decision(spent_today, est_item, cap):
    """Start a new item only if a typical item still fits under today's cap."""
    if spent_today + est_item > cap:
        return False, f"budget: ${spent_today:.2f} spent today + ~${est_item:.2f} for the next item > ${cap:.2f} cap"
    return True, f"budget: ${spent_today:.2f} of ${cap:.2f} spent today (room for ~{int((cap - spent_today) // est_item)} more item(s))"

def lock_decision(existing, now, pid_alive, max_age_min):
    """existing: None or {'pid': int, 'started': iso}. Returns (action, reason): acquire | refuse | steal."""
    if not existing:
        return "acquire", "lock: free"
    age = (now - dt.datetime.fromisoformat(existing["started"])).total_seconds() / 60
    if not pid_alive:
        return "steal", f"lock: previous run (pid {existing['pid']}) is dead — stale lock taken over"
    if age > max_age_min:
        return "steal", f"lock: held {age:.0f} min (> {max_age_min}) — treated as hung, taken over"
    return "refuse", f"lock: another run (pid {existing['pid']}) active for {age:.0f} min"

def pr_cap_decision(open_agent_prs, cap):
    if open_agent_prs >= cap:
        return False, f"pr cap: {open_agent_prs} open agent PRs ≥ {cap} — review some before agents open more"
    return True, f"pr cap: {open_agent_prs} of {cap} open agent PRs"

def api_decision(api_ok, web_ok):
    """Agents need the app: the fixer's browser verification logs in through the API."""
    if not api_ok:
        return False, "app: API on :8000 is down — start it before agents run"
    return True, "app: API up" + ("" if web_ok else " (dev frontend :5173 down — previews still work)")

def record_attempt(state, issue, ok):
    """Success resets the counter; failure increments it. Returns the new failed_attempts."""
    s = state.setdefault("issues", {}).setdefault(str(issue), {"failed_attempts": 0})
    s["failed_attempts"] = 0 if ok else s.get("failed_attempts", 0) + 1
    s["last_result"] = "ok" if ok else "failed"
    return s["failed_attempts"]

def sum_costs(records, day):
    """records: [(date, cost_usd)] → total for `day`."""
    return round(sum(c for d, c in records if d == day), 2)

# ---------- I/O wrappers ----------
def cost_records():
    """Every claude -p JSON under qa/runs/** that reports total_cost_usd, dated by file mtime (local)."""
    out = []
    for f in glob.glob(os.path.join(QA, "runs", "**", "*.json"), recursive=True):
        try:
            c = json.load(open(f)).get("total_cost_usd")
        except Exception:
            continue
        if isinstance(c, (int, float)):
            out.append((dt.date.fromtimestamp(os.path.getmtime(f)), float(c)))
    return out

def pid_alive(pid):
    try:
        os.kill(pid, 0); return True
    except OSError:
        return False

def acquire_lock():
    existing = json.load(open(LOCK)) if os.path.exists(LOCK) else None
    action, why = lock_decision(existing, dt.datetime.now(), existing and pid_alive(existing["pid"]), CONFIG["lock_max_age_min"])
    if action in ("acquire", "steal"):
        json.dump({"pid": os.getpid(),   # the orchestrator process itself holds the lock
                   "started": dt.datetime.now().isoformat(timespec="seconds")}, open(LOCK, "w"))
    return action != "refuse", why

def release_lock():
    if os.path.exists(LOCK): os.remove(LOCK)

def open_agent_prs():
    prs = json.loads(subprocess.run(["gh", "pr", "list", "--state", "open", "--limit", "200", "--json", "headRefName"],
                                    capture_output=True, text=True, check=True).stdout)
    return sum(p["headRefName"].startswith("fix/") for p in prs)

def check_all(take_lock=False):
    results = []
    results.append((not os.path.exists(STOP), "kill switch: " + ("qa/STOP exists — orchestrator halted" if os.path.exists(STOP) else "off")))
    if take_lock:
        results.append(acquire_lock())
    else:
        existing = json.load(open(LOCK)) if os.path.exists(LOCK) else None
        a, w = lock_decision(existing, dt.datetime.now(), existing and pid_alive(existing["pid"]), CONFIG["lock_max_age_min"])
        results.append((a != "refuse", w))
    results.append(budget_decision(sum_costs(cost_records(), dt.date.today()), CONFIG["est_item_usd"], CONFIG["daily_cap_usd"]))
    results.append(pr_cap_decision(open_agent_prs(), CONFIG["max_open_agent_prs"]))
    results.append(api_decision(http_ok("http://localhost:8000/docs"), http_ok("http://localhost:5173")))
    return results

def http_ok(url):
    import urllib.request
    try:
        return urllib.request.urlopen(url, timeout=5).status == 200
    except Exception:
        return False

if __name__ == "__main__":
    if "--check" in sys.argv:
        res = check_all()
        for ok, why in res: print(("✅ " if ok else "⛔ ") + why)
        sys.exit(0 if all(ok for ok, _ in res) else 1)
