#!/usr/bin/env python3
"""Independent check of the pipeline-analyst's "What to tune next" section — the agent's word is not enough.

  python3 qa/lib/pipeline_check.py <recommendations.md> <metrics.json> <runs-dir> <checkout-root>
  → prints "CHECK: PASS · N recommendation(s)" or one "BAD …" line per problem; exit 1 on any problem

Rules (all in code, tested in test_pipeline_check.py):
  format      the section heading; either 1–5 recommendations or the single line NOTHING SIGNIFICANT TO TUNE, never both
  fields      every recommendation has Evidence, Suspected cause, Change, Expected effect, How to measure — none empty
  grounded    a recommendation may only target an agent the anomaly rules flagged (no invented problems)
  numbers     every $ / % / "N runs" / "N s" figure equals a value in metrics.json (rounded to the precision written)
  citations   every cited run directory exists; a flagged agent with sample runs must cite at least one;
              the Change names at least one file that exists in the checkout
"""
import json, os, re, sys

HEADING = "## 🎯 What to tune next"
NOTHING = "NOTHING SIGNIFICANT TO TUNE"
FIELDS = ("Evidence", "Suspected cause", "Change", "Expected effect", "How to measure")
MAX_RECS = 5
RUN_NAME = re.compile(r"^(?:\d{4}-\d{2}-\d{2}T\d{4}-[\w.-]+|[a-z][a-z0-9_]*-[\w.-]+-\d{4}-\d{2}-\d{2}T\d{4})$")


def pools(metrics):
    """Flatten metrics.json into value pools by unit, using the key-suffix convention of pipeline_metrics.py."""
    p = {"usd": set(), "pct": set(), "s": set(), "count": set()}
    def walk(k, v):
        if isinstance(v, dict):
            for kk, vv in v.items(): walk(kk, vv)
        elif isinstance(v, list):
            for x in v: walk(k, x)
        elif isinstance(v, bool) or v is None or isinstance(v, str):
            return
        elif isinstance(v, (int, float)):
            unit = "usd" if k.endswith("_usd") else "pct" if k.endswith("_pct") else "s" if k.endswith("_s") else "count"
            if unit == "count" and not float(v).is_integer(): return
            p[unit].add(abs(float(v)))
    walk("", metrics)
    return p


def _matches(text_num, pool):
    """'0.87' matches any pool value that rounds to 0.87 at two decimals; '40' matches 39.57 … 40.49."""
    v = float(text_num)
    decimals = len(text_num.split(".")[1]) if "." in text_num else 0
    return any(abs(x - v) <= 0.5 * 10 ** -decimals + 1e-9 for x in pool)


def cited_numbers(text):
    """→ [(unit, number-as-written, snippet)]. Code spans are skipped: run names and file:line are not metrics."""
    t = re.sub(r"`[^`\n]*`", " ", text)
    out = []
    for m in re.finditer(r"\$\s?(\d+(?:\.\d+)?)", t): out.append(("usd", m.group(1), m.group(0)))
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s?%", t): out.append(("pct", m.group(1), m.group(0)))
    for m in re.finditer(r"(?<![\w.$])(\d+(?:\.\d+)?)\s?(?:s|sec|secs|seconds)(?![\w])", t): out.append(("s", m.group(1), m.group(0)))
    for m in re.finditer(r"(?<![\w.$])(\d+)\s+of\s+(\d+)\b", t):
        out += [("count", m.group(1), m.group(0)), ("count", m.group(2), m.group(0))]
    for m in re.finditer(r"(?<![\w.$])(\d+)\s+(?:(?:production|eval|failed|blocked|successful|ok)\s+)?(?:runs?|denials?|times|retries|retry)\b", t):
        out.append(("count", m.group(1), m.group(0)))
    return out


def parse(text):
    """→ (nothing_line or None, [ {n, agent, title, fields{}, body} ])"""
    i = text.find(HEADING)
    body = text[i + len(HEADING):] if i >= 0 else ""
    nothing = re.search(rf"^\**{NOTHING}\**\s*[—:-]\s*(\S.*)$", body, re.M)
    recs = []
    parts = re.split(r"(?m)^### +", body)[1:]
    for part in parts:
        head, _, rest = part.partition("\n")
        m = re.match(r"(\d+)[.)]\s+`?([\w-]+)`?\s*[—:–-]+\s*(.+)$", head.strip())
        rec = {"n": int(m.group(1)) if m else None, "agent": m.group(2) if m else None, "title": m.group(3).strip() if m else head.strip(),
               "body": rest, "fields": {}}
        for f in FIELDS:
            fm = re.search(rf"^\s*[-*]\s*\*\*{f}:?\*\*:?[ \t]*(.*?)(?=^\s*[-*]\s*\*\*(?:{'|'.join(FIELDS)}):?\*\*|^---|\Z)", rest, re.M | re.S)
            if fm: rec["fields"][f] = fm.group(1).strip()
        recs.append(rec)
    return (nothing.group(1).strip() if nothing else None), recs


def check(text, metrics, runs_dir, root):
    bad = []
    if HEADING not in text:
        return [f"missing the section heading '{HEADING}'"], 0
    section = text[text.find(HEADING):]
    nothing, recs = parse(text)
    if nothing is None and not recs: bad.append(f"neither a recommendation ('### 1. <agent> — <title>') nor the line '{NOTHING} — <why>'")
    if nothing is not None and recs: bad.append(f"'{NOTHING}' and recommendations together — choose one")
    if len(recs) > MAX_RECS: bad.append(f"{len(recs)} recommendations — at most {MAX_RECS}")
    flagged = {}
    for a in metrics.get("anomalies", []): flagged.setdefault(a["agent"], []).append(a)
    for k, r in enumerate(recs, 1):
        tag = f"recommendation {k}"
        if r["agent"] is None:
            bad.append(f"{tag}: heading must be '### {k}. <agent> — <title>' (got '### {r['title'][:50]}')"); continue
        if r["agent"] not in flagged:
            bad.append(f"{tag}: '{r['agent']}' has no anomaly in metrics.json — recommend only for flagged agents ({', '.join(sorted(flagged)) or 'none flagged'})")
        for f in FIELDS:
            if not r["fields"].get(f): bad.append(f"{tag}: field '**{f}:**' missing or empty")
        cited = [c for c in re.findall(r"`([^`\n]+)`", r["body"]) if RUN_NAME.match(os.path.basename(c.rstrip("/")))]
        for c in cited:
            if not os.path.isdir(os.path.join(runs_dir, os.path.basename(c.rstrip("/")))): bad.append(f"{tag}: cited run `{c}` does not exist in the runs directory")
        if not cited and any(a["sample_runs"] for a in flagged.get(r["agent"], [])):
            bad.append(f"{tag}: cites no run directory — the anomaly lists sample runs; read one and cite it in backticks")
        # a file that exists, or an existing directory written with a trailing / (where a NEW file, e.g. an eval case, goes)
        files = [c.split(":")[0] for c in re.findall(r"`([^`\n]+)`", r["fields"].get("Change", "")) if re.search(r"\.(md|sh|py|json|cjs|ts|tsx)(:\d+)?$|/$", c)]
        exist = [f for f in files if any((os.path.isdir if f.endswith("/") else os.path.isfile)(os.path.join(root, p)) for p in (f, re.sub(r"^web_torque/", "", f)))]
        if r["fields"].get("Change") and not exist:
            bad.append(f"{tag}: Change names no existing file in backticks (found: {', '.join(files) or 'none'})")
    pool = pools(metrics)
    for unit, num, snippet in cited_numbers(section):
        if not _matches(num, pool[unit]):
            bad.append(f"number '{snippet.strip()}' is not a value in metrics.json ({unit}) — copy figures exactly, never compute new ones")
    seen = set()
    bad = [b for b in bad if not (b in seen or seen.add(b))]
    return bad, len(recs)


if __name__ == "__main__":
    rec, met, runs_dir, root = sys.argv[1:5]
    bad, n = check(open(rec).read(), json.load(open(met)), runs_dir, root)
    for b in bad: print(f"BAD {b}")
    if not bad: print(f"CHECK: PASS · {n} recommendation(s)")
    sys.exit(1 if bad else 0)
