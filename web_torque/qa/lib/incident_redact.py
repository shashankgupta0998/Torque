#!/usr/bin/env python3
"""Redaction for the incident-triager — runs BEFORE anything else looks at a log line. Pure code, no model calls.

The model never sees raw log text: every line goes through Redactor.redact() first, and only redacted text is
written to the run dir. Rules (order matters — tested in test_incident_redact.py):

  kind      example                                   becomes          compliance
  JWT       eyJhbGciOi….eyJzdWIi….sig                 [JWT]            credential in logs
  TOKEN     Authorization: Bearer abc123…             Bearer [TOKEN]   credential in logs
  SECRET    password=…  "otp": "…"  ?token=…          key=[SECRET]     credential in logs
  API_KEY   rzp_live_…  sk-…  AKIA…  ghp_…  gAAAAA…   [API_KEY]        credential in logs
  CRED      postgresql://user:pass@host               ://[CRED]@host   credential in logs
  RZP_*     pay_…/order_…/rfnd_… (14 chars)           [RZP_PAY-1]      — (pseudonym, keeps "distinct payments")
  EMAIL     a@b.com   a%40b.com                       [EMAIL-1]        personal data (counted, no finding on its own)
  DL / PAN  MH12 20110012345 / ABCDE1234F             [DL] / [PAN]     personal data
  AADHAAR   12 digits, also 4-4-4 with space/hyphen   [AADHAAR]        ARCH-012  → S1 "PII in logs"
  PHONE     Indian mobile, +91/91/0 prefix, %2B91     [PHONE-1]        ARCH-019  → S1 "PII in logs"
  IP        client IPv4 (not 127.0.0.1)               [IP-1]           — (pseudonym, keeps "distinct clients")

Kept on purpose: the masked Aadhaar form XXXX-XXXX-1234, UUIDs (trace ids), numeric row ids, timestamps.
Numbered markers ([PHONE-1], [PHONE-2] …) are per-run pseudonyms held in memory only — no hash of the value is ever
written, so a marker cannot be reversed. NOT covered: people's names, street addresses, vehicle registrations.
"""
import re

UUID = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
MASKED_AADHAAR = re.compile(r"\b[Xx*]{4}[ -]?[Xx*]{4}[ -]?\d{4}\b")
_SECRET_KEY = r"[A-Za-z_.-]*(?:password|passwd|pwd|secret|token|api[_-]?key|apikey|authorization|otp|signature)[A-Za-z_-]*"

RULES = [  # (kind, regex) — applied in this order
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]*")),
    ("TOKEN", re.compile(r"(?i)\b(Bearer|Basic)((?:\s|%20)+)(?!\[)([A-Za-z0-9._~+/=-]{8,})")),
    ("API_KEY", re.compile(r"\b(?:rzp_(?:live|test)_[A-Za-z0-9]{8,}|sk-[A-Za-z0-9_-]{16,}|AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{20,}"
                           r"|xox[abprs]-[A-Za-z0-9-]{10,}|gAAAAA[A-Za-z0-9_-]{20,}={0,2})")),
    ("CRED", re.compile(r"(?<=://)[^/\s:@\[]+:[^/\s@]+(?=@)")),
    # key = value / "key": "value" / key%3Dvalue — quoted values may contain spaces
    ("SECRET", re.compile(r"(?i)(\b" + _SECRET_KEY + r"""["']?\s*(?:=|:|%3D)\s*)(?:(["'])(?!\[)(.+?)\2|(?!\[|["'])([^\s"'&,;)}\]]+))""")),
    ("RZP", re.compile(r"\b(pay|order|rfnd|cust|sub|plink|inv|setl|acc|qr|fa|pout|txn)_([A-Za-z0-9]{14})\b")),
    ("EMAIL", re.compile(r"[A-Za-z0-9._+-]+(?:@|%40)[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")),
    ("DL", re.compile(r"\b[A-Z]{2}[- ]?\d{2}[- ]?(?:19|20)\d{2}[- ]?\d{7}\b")),
    ("PAN", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")),
    ("AADHAAR", re.compile(r"(?<![\d.])\d{4}([ -]?)\d{4}\1\d{4}(?!\d|\.\d)")),
    ("PHONE", re.compile(r"(?<![\d.])(?:(?:\+|%2B)?91[ -]?|0)?([6-9]\d{4})[ -]?(\d{5})(?!\d|\.\d)")),
    ("IP", re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")),
]
CREDENTIAL_KINDS = ("JWT", "TOKEN", "SECRET", "API_KEY", "CRED")
PII_FINDING_KINDS = ("AADHAAR", "PHONE") + CREDENTIAL_KINDS      # any of these in a raw log → the S1 "PII in logs" cluster
STRICT_KINDS = ("JWT", "API_KEY", "CRED", "EMAIL", "PAN", "AADHAAR", "PHONE")   # must never appear in agent OUTPUT
MARKER = re.compile(r"\[(?:JWT|TOKEN|SECRET|API_KEY|CRED|DL|PAN|AADHAAR|(?:RZP_[A-Z]+|EMAIL|PHONE|IP)-\d+)\]")
_LOCAL_IPS = ("127.0.0.1", "0.0.0.0")

# Verhoeff checksum — real Aadhaar numbers pass it, most random 12-digit ids do not (used only to word the finding).
_D = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5], [2, 3, 4, 0, 1, 7, 8, 9, 5, 6], [3, 4, 0, 1, 2, 8, 9, 5, 6, 7],
      [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1], [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3],
      [8, 7, 6, 5, 9, 3, 2, 1, 0, 4], [9, 8, 7, 6, 5, 4, 3, 2, 1, 0]]
_P = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4], [5, 8, 0, 3, 7, 9, 6, 1, 4, 2], [8, 9, 1, 6, 0, 4, 3, 5, 2, 7],
      [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1], [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8]]


def verhoeff_ok(digits):
    c = 0
    for i, ch in enumerate(reversed(digits)):
        c = _D[c][_P[i % 8][int(ch)]]
    return c == 0


class Redactor:
    """One per run. redact(text, where) → redacted text; remembers what it found (kinds + locations, never values
    in anything it reports) and the raw values (memory only — used by the leak check on the agent's output)."""

    def __init__(self):
        self.numbers = {}       # kind → {normalised value: n}
        self.hits = []          # [{'kind', 'where', 'note'}] — locations only
        self.originals = set()  # raw values, memory only
        self.issued = set()     # every marker handed out

    def _mark(self, kind, value=None, numbered=False):
        if numbered:
            table = self.numbers.setdefault(kind, {})
            m = f"[{kind}-{table.setdefault(value, len(table) + 1)}]"
        else:
            m = f"[{kind}]"
        self.issued.add(m)
        return m

    def _hit(self, kind, raw, where, note=""):
        self.hits.append({"kind": kind, "where": where, "note": note})
        if len(raw) >= 6:
            self.originals.add(raw)

    def redact(self, text, where=""):
        keep = []                                           # protect UUIDs and already-masked Aadhaar from the digit rules

        def protect(m):
            keep.append(m.group(0)); return f"\x00{len(keep) - 1}\x00"
        text = MASKED_AADHAAR.sub(protect, UUID.sub(protect, text.replace("\x00", "")))

        for kind, rx in RULES:
            def sub(m, kind=kind):
                raw = m.group(0)
                if kind == "TOKEN":
                    tok = m.group(3)                         # "Basic" must look like base64, or prose ("Basic authentication") would match
                    if m.group(1) == "Basic" and not (len(tok) >= 12 and re.search(r"[\d=]", tok)): return raw
                    if m.group(1).lower() == "basic" and m.group(1) != "Basic": return raw
                    self._hit(kind, tok, where); return f"{m.group(1)}{m.group(2)}{self._mark('TOKEN')}"
                if kind == "SECRET":
                    val = m.group(3) if m.group(3) is not None else m.group(4)
                    if re.sub(r"(?i)bearer|basic|\s", "", MARKER.sub("", val)).lower() in ("", "none", "null", "true", "false"):
                        return raw                           # nothing secret there (already a marker, or empty)
                    q = m.group(2) or ""
                    val = re.sub(r"\x00(\d+)\x00", lambda k: keep[int(k.group(1))], val)
                    # a short plain word after "token:" is prose ("token: expired") — still redacted, but not counted as a credential
                    strong = len(val) >= 16 or (len(val) >= 6 and re.search(r"[^A-Za-z]", val))
                    self._hit(kind if strong else "SECRET_WEAK", val if strong else "", where)
                    return f"{m.group(1)}{q}{self._mark('SECRET')}{q}"
                if kind == "RZP":
                    self.originals.add(raw); return self._mark("RZP_" + m.group(1).upper(), raw, numbered=True)
                if kind == "EMAIL":
                    self._hit(kind, raw, where); return self._mark(kind, raw.lower().replace("%40", "@"), numbered=True)
                if kind == "AADHAAR":
                    digits = re.sub(r"\D", "", raw)
                    valid = verhoeff_ok(digits)
                    # 91 + a mobile number is a phone, unless it passes the checksum AND the line talks about Aadhaar
                    if not m.group(1) and re.fullmatch(r"91[6-9]\d{9}", digits) and not (valid and re.search(r"(?i)aadhaar|uidai", m.string)):
                        self._hit("PHONE", raw, where); return self._mark("PHONE", digits[-10:], numbered=True)
                    self._hit(kind, raw, where, "passes the Aadhaar checksum" if valid else "12 digits, fails the Aadhaar checksum")
                    return self._mark(kind)
                if kind == "PHONE":
                    self._hit(kind, raw, where); return self._mark(kind, m.group(1) + m.group(2), numbered=True)
                if kind == "IP":
                    if raw in _LOCAL_IPS: return raw
                    self.originals.add(raw); return self._mark(kind, raw, numbered=True)
                self._hit(kind, raw, where); return self._mark(kind)
            text = rx.sub(sub, text)
        return re.sub(r"\x00(\d+)\x00", lambda m: keep[int(m.group(1))], text)

    def counts(self):
        out = {}
        for h in self.hits:
            out[h["kind"]] = out.get(h["kind"], 0) + 1
        return out


def strict_leaks(text):
    """PII patterns in text that must be clean (the agent's report, the bundle) → sorted kinds found. No values returned."""
    r = Redactor(); r.redact(text)
    return sorted({h["kind"] for h in r.hits if h["kind"] in STRICT_KINDS})


def unknown_markers(text, issued):
    """Redaction markers in text that this run never issued (an invented or altered marker)."""
    return sorted(set(MARKER.findall(text)) - set(issued))


if __name__ == "__main__":      # filter: stdin → redacted stdout
    import sys
    r = Redactor()
    for n, line in enumerate(sys.stdin, 1):
        sys.stdout.write(r.redact(line, f"stdin:{n}"))
    print(f"redacted: {r.counts()}", file=sys.stderr)
