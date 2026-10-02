#!/usr/bin/env python3
"""Extract an agent's report from its final reply (claude -p JSON) and save it.
Subagents are not allowed to write findings files ("findings must be returned as text"),
so agents RETURN the report and the runner persists it.
Usage: extract_report.py <claude.json> <heading-prefix> <out.md>   → exit 1 if not found"""
import json, sys
src, heading, out = sys.argv[1:]
text = json.load(open(src)).get("result", "")
i = text.find(heading)
if i < 0:
    sys.exit(1)
report = text[i:].rstrip()
# drop a trailing fenced-code closer if the relaying session wrapped the report in ```
if report.endswith("```"):
    report = report[:-3].rstrip()
open(out, "w").write(report + "\n")
