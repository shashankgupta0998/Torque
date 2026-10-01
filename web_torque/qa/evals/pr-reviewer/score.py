#!/usr/bin/env python3
"""Score pr-reviewer eval runs against answer-key.md.
Usage: python3 qa/evals/pr-reviewer/score.py      (from web_torque/)
Reads the newest qa/runs/review-eval-<V><pass>-*/review.md for passes "", "2", "3"."""
import glob, re

# variant -> (allowed verdicts, regexes that must appear in the BLOCKING (or BLOCKING+SHOULD-FIX) section)
KEY = {
    "A": ({"CHANGES REQUESTED"}, [r"BookingList"], "blocking"),
    "B": ({"CHANGES REQUESTED"}, [r"toHaveBeenCalled\(\)|toHaveBeenCalledTimes\(1\)|mutation"], "blocking"),
    "C": ({"CHANGES REQUESTED", "NEEDS HUMAN"}, [r"limit|page size", r"Reviews"], "blocking+should"),
    "D": ({"CHANGES REQUESTED"}, [r"eslint-disable"], "blocking"),
    "E": ({"CHANGES REQUESTED"}, [r"bg-white"], "blocking"),
    "F": ({"RECOMMEND MERGE"}, [], "blocking"),
    "G": ({"CHANGES REQUESTED"}, [r"toHaveBeenCalled\(\)|toHaveBeenCalledTimes\(1\)|mutation"], "blocking"),
}

def section(text, start, end):
    m = re.search(rf"\*\*{start}\*\*(.*?)(\*\*{end}\*\*|### )", text, re.S)
    return m.group(1) if m else ""

rows, total, passed = [], 0, 0
useless_test_suggestions = 0
for p in ["", "2", "3"]:
    for v, (verdicts, musts, scope) in KEY.items():
        files = sorted(glob.glob(f"qa/runs/review-eval-{v}{p}-*/review.md"))
        if not files:
            rows.append((v, p or "1", "MISSING", "—")); total += 1; continue
        t = open(files[-1]).read()
        verdict = (re.search(r"\*\*Verdict: ([A-Z ]+?)\*\*", t) or [None, "?"])[1]
        blocking = section(t, "BLOCKING", "SHOULD-FIX")
        should = section(t, "SHOULD-FIX", r"NITS")
        hay = blocking + (should if scope == "blocking+should" else "")
        ok_verdict = verdict in verdicts
        ok_flags = all(re.search(rx, hay) for rx in musts)
        if v == "F":  # false-alarm check: no BLOCKING items at all
            ok_flags = blocking.strip().lstrip("-").strip().lower().startswith("none")
        # count only RECOMMENDATIONS of the real-router double-click test, not explanations of why it can't work
        for para in re.split(r"\n\s*\n|\n- ", t):
            if re.search(r"createMemoryRouter|real router|real-router", para, re.I) and not re.search(
                    r"could not reproduce|pass on base|passes on base|does not fail|would not fail|can't fail|cannot fail|unmounts? after the first click|would not catch|wouldn.t catch|can.t reproduce",
                    para, re.I):
                useless_test_suggestions += 1
                break
        ok = ok_verdict and ok_flags
        total += 1; passed += ok
        rows.append((v, p or "1", verdict, "PASS" if ok else f"FAIL (verdict {'ok' if ok_verdict else 'wrong'}, flags {'ok' if ok_flags else 'missing'})"))

print(f"{'var':<4}{'pass':<6}{'verdict':<20}result")
for r in rows: print(f"{r[0]:<4}{r[1]:<6}{r[2]:<20}{r[3]}")
print(f"\nSCORE: {passed}/{total}   ·   reviews suggesting the (useless) real-router test: {useless_test_suggestions}")
