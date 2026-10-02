#!/usr/bin/env python3
"""Redaction + failure bundle for the deploy-doctor agent.

Service logs can contain secrets and personal data. `redact()` runs in code BEFORE any text is written into the
bundle the model reads — the model never sees the raw log. Also used on the agent's report before it is saved.
Tests: python3 qa/lib/test_deploy_redact.py
"""
import json, os, re

SECRET_NAMES = r"pass(?:word|wd)?|secret|token|api[_-]?key|authorization|encryption[_-]?key|jwt[_-]?secret[_-]?key|dsn|otp|cookie"
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
RULES = [
    # pydantic echoes the offending value of a setting in its errors (input_value='<the secret>') — never pass it on
    (re.compile(r"(input_value=)(\"[^\"]*\"|'[^']*'|[^\s,\]\"']+)"), r"\1[REDACTED]"),
    # scheme://user:password@host → drop the credentials, keep host/db (useful for diagnosis)
    (re.compile(r"(\b[a-z][a-z0-9+.-]*://)[^\s/:@]+:[^\s/@]+@"), r"\1[REDACTED_CREDENTIALS]@"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]*"), "[REDACTED_TOKEN]"),
    (re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._~+/=-]{8,}"), r"\1 [REDACTED_TOKEN]"),
    # NAME=value / "name": "value" / name: value  for secret-looking names — keep the name, drop the value
    (re.compile(r"(?i)([\"']?\b[\w-]*(?:" + SECRET_NAMES + r")[\w-]*[\"']?\s*[=:]\s*)(\"[^\"]*\"|'[^']*'|[^\s,;&)}\]\"']+)"), r"\1[REDACTED]"),        # unquoted values stop at a quote: keeps JSON valid
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+\b"), "[REDACTED_EMAIL]"),
    # Aadhaar: 12 digits, optionally grouped 4-4-4 (before phones: a phone regex would eat part of it)
    (re.compile(r"(?<![\dA-Za-z])\d{4}[ -]?\d{4}[ -]?\d{4}(?![\dA-Za-z])"), "[REDACTED_AADHAAR]"),
    # Indian mobile: optional +91 / 91 / 0, then 10 digits starting 6-9
    (re.compile(r"(?<![\dA-Za-z])(?:\+?91[ -]?|0)?[6-9]\d{9}(?![\dA-Za-z])"), "[REDACTED_PHONE]"),
]
# long random-looking strings (Fernet keys, API keys): 32+ chars with upper, lower and a digit. Git shas (hex) are kept.
LONG = re.compile(r"(?<![A-Za-z0-9+/_=-])[A-Za-z0-9+_=-]{32,}(?![A-Za-z0-9+/_=-])")


def redact(text):
    text = ANSI.sub("", text)                            # colour codes from tracebacks: noise for a reader, and they split tokens
    for pat, repl in RULES:
        text = pat.sub(repl, text)
    def long_secret(m):
        s = m.group(0)
        return "[REDACTED_SECRET]" if re.search(r"[a-z]", s) and re.search(r"[A-Z]", s) and re.search(r"\d", s) else s
    return LONG.sub(long_secret, text)


def tail(text, lines):
    return "\n".join(text.splitlines()[-lines:])


def write_bundle(out_dir, summary, files, log_lines=80):
    """summary: dict (outcome, failing step, steps, decision…) · files: {relative name: raw text}.
    Everything is redacted on the way in; logs are cut to their last `log_lines` lines. Returns the file list."""
    os.makedirs(out_dir, exist_ok=True)
    written = []
    for name, text in {"summary.json": json.dumps(summary, indent=2, ensure_ascii=False), **files}.items():
        if text is None or not str(text).strip():
            text = "(empty — nothing was written to this log)"
        if name.endswith(".log"):
            text = tail(text, log_lines)
        path = os.path.join(out_dir, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "w").write(redact(text).rstrip("\n") + "\n")
        written.append(name)
    return written
