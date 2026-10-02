#!/usr/bin/env python3
"""Independent check of a deploy-doctor report — the agent's word is not enough.

The runner already KNOWS what happened (summary.json, written by code). The report is accepted only if it agrees
with those facts and every piece of evidence it cites really is in the bundle the agent was given:
  - Outcome and Failing step are copied exactly from summary.json (the agent cannot "report success")
  - Cause is one of the fixed categories; Confidence and Rollback verdict are valid and consistent with the facts
  - every `file:line` citation points at a real line of a bundle file, and the quoted text is on (or next to) that line
  - at least one valid citation unless the cause is UNKNOWN · UNKNOWN requires Confidence LOW · at least one next step
Usage: deploy_report_check.py <report.md> <bundle-dir>      exit 0 valid · 1 invalid (reasons printed)
Tests: python3 qa/lib/test_deploy_report_check.py
"""
import json, os, re, sys

HEADING = "## 🚀 Deploy report"
CAUSES = ["CONFIG_ENV", "MIGRATION_SCHEMA", "DEPENDENCY_DOWN", "PORT_OR_PROCESS", "BUILD_ARTIFACT", "CODE_BUG", "TARGET_INFRA", "UNKNOWN"]
CONFIDENCE = ["HIGH", "MEDIUM", "LOW"]
VERDICTS = ["CORRECT", "QUESTIONABLE", "NOT APPLICABLE"]


def field(text, name):
    m = re.search(r"^\*\*" + re.escape(name) + r":\*\*[ \t]*(.+?)[ \t]*$", text, re.M)
    return m.group(1).strip() if m else None


def _norm(s):
    return re.sub(r"\s+", " ", s).strip().lower()


def citations(text):
    """→ [(file, line, quote or None)] for every `file:line` in backticks; the quote is the first "…" after it on the line."""
    out = []
    for line in text.splitlines():
        for m in re.finditer(r"`([\w./-]+\.(?:log|json|txt)):(\d+)`", line):
            # the quote runs from the first " to the LAST " that is followed by " — " or the end of the line, so log lines
            # that contain quotes themselves (access logs, JSON) can be quoted; \" inside it means a literal "
            qm = re.match(r"\s*(?:[—–-]+\s*)?[\"“](.{6,}?)(?<!\\)[\"”](?=\s+(?:[—–-]\s|and\s|`)|\s*[,;.]?\s*$|[,;])", line[m.end():])
            if not qm:
                qm = re.match(r"\s*(?:[—–-]+\s*)?[\"“](.{6,})[\"”]", line[m.end():])
            out.append((m.group(1), int(m.group(2)), qm.group(1).replace('\\"', '"') if qm else None))
    return out


def check_report(text, summary, bundle_dir):
    bad = []
    if not text.lstrip().startswith(HEADING):
        bad.append(f"report must start with '{HEADING}'")
    outcome, step = field(text, "Outcome"), field(text, "Failing step")
    if outcome != summary["outcome"]:
        bad.append(f"Outcome is '{outcome}' but the pipeline recorded '{summary['outcome']}' — the agent cannot change the outcome")
    if step != str(summary.get("failing_step")):
        bad.append(f"Failing step is '{step}' but the pipeline recorded '{summary.get('failing_step')}'")
    cause, conf, verdict = field(text, "Cause"), field(text, "Confidence"), field(text, "Rollback verdict")
    if cause not in CAUSES:
        bad.append(f"Cause '{cause}' is not one of {', '.join(CAUSES)}")
    if conf not in CONFIDENCE:
        bad.append(f"Confidence '{conf}' is not one of {', '.join(CONFIDENCE)}")
    if cause == "UNKNOWN" and conf != "LOW":
        bad.append("Cause UNKNOWN requires Confidence LOW")
    v = next((x for x in VERDICTS if verdict and verdict.startswith(x)), None)
    rolled = summary.get("decision") == "rollback"
    if v is None:
        bad.append(f"Rollback verdict '{verdict}' must start with one of {', '.join(VERDICTS)}")
    elif rolled and v == "NOT APPLICABLE":
        bad.append("a rollback happened — the verdict must be CORRECT or QUESTIONABLE")
    elif not rolled and v != "NOT APPLICABLE":
        bad.append("no automatic rollback happened — the verdict must be NOT APPLICABLE")

    valid = 0
    for f, n, quote in citations(text):
        f = re.sub(r"^.*?(?:^|/)bundle/", "", f).removeprefix("./")   # ".../bundle/logs/api.log" → "logs/api.log"
        path = os.path.normpath(os.path.join(bundle_dir, f))
        if not path.startswith(os.path.normpath(bundle_dir) + os.sep) or not os.path.isfile(path):
            bad.append(f"cites `{f}:{n}` — no such file in the bundle"); continue
        lines = open(path, errors="replace").read().splitlines()
        if not 1 <= n <= len(lines):
            bad.append(f"cites `{f}:{n}` — the file has {len(lines)} line(s)"); continue
        if quote:
            q, near = _norm(quote).rstrip(".…"), _norm(" ".join(lines[max(0, n - 3):n + 2]))
            if q.replace("...", "…").split("…")[0].strip() not in near:
                bad.append(f"cites `{f}:{n}` with a quote that is not on that line: \"{quote[:60]}\""); continue
        valid += 1
    if cause in CAUSES and cause != "UNKNOWN" and valid == 0:
        bad.append("a named cause needs at least one valid `file:line` citation from the bundle")
    steps = re.search(r"^### Next steps for a human\s*\n(.*?)(?=^### |\Z)", text, re.M | re.S)
    if not steps or not re.search(r"^\s*1\.\s+\S", steps.group(1), re.M):
        bad.append("'### Next steps for a human' needs at least one numbered step")
    for h in ("### Diagnosis", "### Evidence"):
        if h not in text:
            bad.append(f"missing section '{h}'")
    return bad, {"cause": cause, "confidence": conf, "verdict": v, "citations": valid}


if __name__ == "__main__":
    report, bundle = sys.argv[1], sys.argv[2]
    bad, info = check_report(open(report).read(), json.load(open(os.path.join(bundle, "summary.json"))), bundle)
    print(f"report check: cause {info['cause']} · confidence {info['confidence']} · rollback verdict {info['verdict']} · {info['citations']} valid citation(s)")
    for b in bad:
        print(f"  BAD {b}")
    sys.exit(1 if bad else 0)
