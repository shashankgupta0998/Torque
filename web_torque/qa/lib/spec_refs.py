#!/usr/bin/env python3
"""Do the things a spec draft cites actually exist? — pure code, no model calls.

Three kinds of citation are checked against the checkout (`root` = web_torque/):
  · rule ids      ARCH-014, BR-CANCEL-007, AC-BOOK-004, RULE-DB-001, MOD-022 → must occur in SPECS.md / DESIGN_SYSTEM.md / CLAUDE.md
  · sections      "SPECS.md §6.5", "DESIGN_SYSTEM.md §10" → must be a heading of THAT document ("§" with no document named
                  on the line means SPECS.md; PRD / Impl Plan sections are not checked — their headings are not §-numbered)
  · prohibitions  "Absolute Prohibition #11" / "Prohibition 11" → must be a row of the table in CLAUDE.md Part 12
  · files         `frontend/src/x.tsx:42` → file exists (from web_torque/, from frontend/, or as a unique path suffix), line in range

  python3 qa/lib/spec_refs.py <root> <text-file>     → prints every bad citation, exit 1 if any
"""
import os, re, sys

RULE_ID = re.compile(r"\b((?:ARCH|RULE-DB|MOD|BR-[A-Z]{2,10}|AC-[A-Z]{2,10})-\d{3}[A-Z]?)\b")
DOC = re.compile(r"(SPECS(?:\.md)?|DESIGN_SYSTEM(?:\.md)?|CLAUDE\.md|PRD|torqe-prd\.md|Impl(?:ementation)? Plan|torqe-impl-plan\.md)|§\s?(\d+(?:\.\d+)*)")
PROHIBITION = re.compile(r"Prohibitions?\s*(?:#|no\.?\s*)?(\d+)", re.I)
FILE = re.compile(r"(?<![\w/@.-])((?:[\w@.-]+/)*[\w@.-]+\.(?:tsx?|jsx?|py|css|json|md|sh|ini|toml|ya?ml))(?::(\d+)(?:-(\d+))?)?(?![\w/])")
SKIP_DIRS = {"node_modules", ".venv", "venv", "__pycache__", ".git", "dist", "runs", ".vite", ".pytest_cache"}


class Index:
    """Everything citable in one checkout. Built once per check."""

    def __init__(self, root):
        self.root = root
        read = lambda f: open(os.path.join(root, f), errors="ignore").read() if os.path.isfile(os.path.join(root, f)) else ""
        specs, design, claude = read("SPECS.md"), read("DESIGN_SYSTEM.md"), read("CLAUDE.md")
        self.rule_ids = set(RULE_ID.findall(specs + design + claude))
        heads = lambda t: set(re.findall(r"^#{1,4} §(\d+(?:\.\d+)*)", t, re.M))
        self.sections = {"SPECS": heads(specs), "DESIGN_SYSTEM": heads(design)}
        m = re.search(r"^## Part 12\b.*?(?=^## Part 13\b|\Z)", claude, re.S | re.M)
        self.prohibitions = set(int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|", m.group(0), re.M)) if m else set()
        self._files = None

    def files(self):
        if self._files is None:
            self._files = []
            for d, dirs, fs in os.walk(self.root):
                dirs[:] = [x for x in dirs if x not in SKIP_DIRS]
                self._files += [os.path.relpath(os.path.join(d, f), self.root) for f in fs]
        return self._files

    def resolve(self, path):
        """Cited path → path relative to root, or None. Accepts web_torque/-prefixed, frontend-relative and suffix forms."""
        path = re.sub(r"^(\./|web_torque/)", "", path)
        for cand in (path, os.path.join("frontend", path)):
            if os.path.isfile(os.path.join(self.root, cand)):
                return cand
        hits = [f for f in self.files() if f.endswith("/" + path)]
        return hits[0] if len(hits) == 1 else None


def section_refs(text):
    """[(document, '6.5')] — a § belongs to the nearest document named before it on the same line, else SPECS."""
    out = []
    for line in text.splitlines():
        doc = "SPECS"
        for name, sec in DOC.findall(line):
            if name:
                doc = "SPECS" if name.startswith("SPECS") else "DESIGN_SYSTEM" if name.startswith("DESIGN") else "OTHER"
            else:
                out.append((doc, sec))
    return out


def file_refs(text):
    """[(path, first_line|None, last_line|None)] — only tokens that look like a citation: a path with '/' or a ':line'."""
    return [(p, int(a) if a else None, int(b or a) if a else None) for p, a, b in FILE.findall(text) if "/" in p or a]


def check_refs(text, idx, new_files=()):
    """→ (bad: [str], valid_spec_refs: int). `new_files` are paths the draft declares it will create."""
    bad, ok = [], 0
    for rid in sorted(set(RULE_ID.findall(text))):
        if rid in idx.rule_ids: ok += 1
        else: bad.append(f"rule id {rid} does not exist in SPECS.md / DESIGN_SYSTEM.md / CLAUDE.md")
    for doc, sec in sorted(set(section_refs(text))):
        if doc == "OTHER": continue
        if sec in idx.sections[doc]: ok += 1
        else: bad.append(f"{doc}.md has no section §{sec}")
    for n in sorted(set(int(x) for x in PROHIBITION.findall(text))):
        if n in idx.prohibitions: ok += 1
        else: bad.append(f"Absolute Prohibition #{n} does not exist (CLAUDE.md Part 12 has {len(idx.prohibitions)})")
    new = {re.sub(r"^(\./|web_torque/)", "", p) for p in new_files}
    for path, a, b in sorted(set(file_refs(text)), key=str):
        if re.sub(r"^(\./|web_torque/)", "", path) in new: continue
        found = idx.resolve(path)
        if not found:
            bad.append(f"file {path} does not exist (or the name is ambiguous — cite the full path from web_torque/)"); continue
        if b:
            n = sum(1 for _ in open(os.path.join(idx.root, found), errors="ignore"))
            if b > n: bad.append(f"{path}:{b} — the file has {n} lines")
    return bad, ok


if __name__ == "__main__":
    bad, ok = check_refs(open(sys.argv[2]).read(), Index(sys.argv[1]))
    print(f"references: {ok} valid spec reference(s), {len(bad)} bad")
    for b in bad: print(f"  BAD {b}")
    sys.exit(1 if bad else 0)
