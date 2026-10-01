---
description: Run the QA pipeline (app-explorer → ticket-triager) for a charter and show the drafts for review
argument-hint: "[charter-name]  (files in qa/charters/, default: customer-bookings)"
allowed-tools: Bash(qa/run_qa.sh:*), Read, Glob
---
Run `qa/run_qa.sh $ARGUMENTS` with the Bash tool from the web_torque directory, with a 600000 ms timeout.

- If it fails, show me the last 20 lines of the run.log it names and stop.
- If it succeeds, read the INDEX.md path it prints last and show me its table, plus its "Already on GitHub" and "Dropped" sections.

Do NOT file, edit, or comment on any GitHub issue. Filing happens only after I review the drafts and say so.
