#!/usr/bin/env python3
"""Convert a trusted .claude/agents/<name>.md into the JSON that `claude --agents` accepts,
under a new name, so a runner can inject the TRUSTED definition into an untrusted worktree.
Usage: agent_def.py <agent.md> <new-name> > agents.json"""
import json, re, sys
src, name = sys.argv[1], sys.argv[2]
fm, body = re.match(r"---\n(.*?)\n---\n(.*)", open(src).read(), re.S).groups()
meta = dict(re.findall(r"^(\w+):\s*(.*)$", fm, re.M))
d = {"description": meta["description"], "prompt": body.strip()}
if "tools" in meta: d["tools"] = [t.strip() for t in meta["tools"].split(",")]
if "model" in meta: d["model"] = meta["model"]
json.dump({name: d}, sys.stdout)
