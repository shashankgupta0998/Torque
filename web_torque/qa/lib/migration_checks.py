#!/usr/bin/env python3
"""Static checks for database changes (Alembic migrations + SQLAlchemy models) — pure code, no model calls.

  python3 qa/lib/migration_checks.py --repo <git dir> --base <sha> --head <ref> [--prefix web_torque]
                                     [--json out.json] [--md out.md] [--roundtrip roundtrip.txt]

Prints  STATUS=db-changes|none  FILES=<n>  BLOCKING=<n>  REVIEW=<n>  NOTE=<n>  BASE_HEAD=<rev>  NEW_REVISIONS=<n>

Everything is read with `git show` and parsed with `ast` — the app is never imported and no database is needed.
Checks look only at what the change ADDS (new files, added lines of modified files), so old code is not re-litigated.

Severities (the contract with the migration-reviewer agent and qa/lib/migration_gate.py):
  BLOCKING  a project rule is broken, or the change cannot work — the agent may add context, never drop or soften it
  REVIEW    risky but not decidable from syntax (drops, renames, type changes …) — the agent must rule on every one
  NOTE      information for the reviewer (locks, unique constraints, non-money floats)

Rules (each one is tested in test_migration_checks.py):
  structure   MIG-NO-UPGRADE · MIG-NO-DOWNGRADE · MIG-EMPTY-DOWNGRADE · MIG-NO-REVISION · MIG-EDITED-MERGED · MIG-SYNTAX
  chain       CHAIN-MULTIPLE-HEADS · CHAIN-BROKEN · CHAIN-DUPLICATE · CHAIN-NO-ROOT · CHAIN-MERGE
  types       DB-001-FLOAT-MONEY · FLOAT-COLUMN · DB-TIMESTAMP-NAIVE · DB-002-UUID-PK · STRING-PK
  destructive DROP-TABLE · DROP-COLUMN · RENAME · TYPE-CHANGE (narrowing detected when existing_type is given) ·
              SET-NOT-NULL · DATA-DELETE · DOWNGRADE-INCOMPLETE
  populated   ADD-NOT-NULL-NO-DEFAULT · INDEX-NOT-CONCURRENT · UNIQUE-NO-DATA-CHECK · DATA-UPDATE
  forbidden   DB-007-HISTORY-CASCADE · DB-007-HISTORY-MUTATION · DB-008-ADMIN-LOG-CASCADE · DB-008-ADMIN-LOG-MUTATION ·
              PROTECTED-TABLE-DROP · KYC-STATUS-DEFAULT (CLAUDE.md 15.6)
  drift       DRIFT-MODEL-NO-MIGRATION · DRIFT-MIGRATION-NO-MODEL · DRIFT-DROPPED-STILL-IN-MODEL · DRIFT-MODEL-COLUMN-REMOVED
  round trip  ROUNDTRIP-FAIL (from qa/lib/migration_roundtrip.py, when it ran)
"""
import ast, json, re, subprocess, sys

BLOCKING, REVIEW, NOTE = "BLOCKING", "REVIEW", "NOTE"
HISTORY, ADMIN_LOGS = "booking_status_history", "admin_logs"
PROTECTED = {HISTORY, ADMIN_LOGS}
# Tables that are large and written on every request path — an index build or rewrite here blocks the app.
HOT_TABLES = {"bookings", HISTORY, "users", "payment_events", "notifications", "driver_tasks", "invoices", ADMIN_LOGS,
              "vehicles", "service_providers", "services", "reviews", "chat_messages", "odometer_readings"}
FLOAT_TYPES = {"Float", "FLOAT", "REAL", "Double", "DOUBLE", "DOUBLE_PRECISION"}
UUID_TYPES = {"UUID", "Uuid", "GUID"}
MONEY = {"amount", "price", "fee", "fees", "cost", "costs", "refund", "payout", "commission", "balance", "gst", "tax",
         "discount", "charge", "charges", "fare", "salary", "earnings", "revenue", "penalty", "wallet", "inr", "paise",
         "rupee", "rupees", "mrp", "subtotal", "payable", "paid", "deposit", "advance"}
NOT_MONEY_SUFFIX = {"count", "km", "pct", "percent", "percentage", "rate", "ratio", "score", "id", "at", "status", "mode",
                    "code", "type", "number", "days", "enabled", "note", "reason", "method", "ref", "url"}


def finding(rule, severity, file, line, message, end=None, file_level=False):
    return {"rule": rule, "severity": severity, "file": file, "line": line, "end": end or line, "message": message,
            "file_level": file_level}


def is_money(name):
    """True for column names that hold rupees: booking_fee, total_amount, gst_amount … not gst_rate, fee_pct, total_km."""
    toks = [t for t in re.split(r"[_\W]+", (name or "").lower()) if t]
    if not toks or toks[-1] in NOT_MONEY_SUFFIX:
        return False
    return bool(MONEY & set(toks)) or toks == ["total"]


# ---------- ast helpers ----------
def _name(node):
    if isinstance(node, ast.Call): node = node.func
    if isinstance(node, ast.Attribute): return node.attr
    if isinstance(node, ast.Name): return node.id
    return ""

def _kw(call, key):
    return next((k.value for k in call.keywords if k.arg == key), None)

def _str(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None

def _is(node, value):
    return isinstance(node, ast.Constant) and node.value is value

def _src(node):
    return ast.unparse(node) if node is not None else ""

def _strings(node):
    """All string literals under a node, joined — the SQL of op.execute("…" "…"), sa.text("…"), f-strings."""
    return " ".join(n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str))


def column_info(call, default_name=None):
    """A Column(...) / mapped_column(...) call → dict. `default_name` is the attribute name in a model class."""
    args, name = list(call.args), default_name
    if args and _str(args[0]) is not None:
        name, args = _str(args[0]), args[1:]
    type_node = _kw(call, "type_")
    fks = []
    for a in args:
        n = _name(a)
        if n == "ForeignKey":
            fks.append({"target": _str(a.args[0]) if a.args else None, "ondelete": (_str(_kw(a, "ondelete")) or "").upper(), "line": a.lineno})
        elif n in ("CheckConstraint", "Computed", "Identity", "Sequence", "FetchedValue"):
            continue
        elif type_node is None:
            type_node = a
    tname = _name(type_node) if type_node is not None else ""
    tz = False
    if isinstance(type_node, ast.Call):
        tz = _is(_kw(type_node, "timezone"), True) or (bool(type_node.args) and _is(type_node.args[0], True))
    return {"name": name, "type": _src(type_node), "tname": tname, "tz": tz, "line": call.lineno, "end": call.end_lineno,
            "nullable": None if _kw(call, "nullable") is None else not _is(_kw(call, "nullable"), False),
            "server_default": _kw(call, "server_default") is not None and not _is(_kw(call, "server_default"), None),
            "default": _kw(call, "default") is not None, "pk": _is(_kw(call, "primary_key"), True),
            "unique": _is(_kw(call, "unique"), True), "fks": fks, "type_node": type_node}


def column_findings(col, table, file):
    """Type rules that hold for a column wherever it is declared (migration or model)."""
    out, where = [], f"{table}.{col['name']}"
    span = dict(end=col["end"])
    if col["tname"] in FLOAT_TYPES:
        if is_money(col["name"]):
            out.append(finding("DB-001-FLOAT-MONEY", BLOCKING, file, col["line"],
                               f"{where} is money but typed {col['type']} — money is NUMERIC(12,2) / Decimal, never Float (RULE-DB-001)", **span))
        else:
            out.append(finding("FLOAT-COLUMN", NOTE, file, col["line"],
                               f"{where} is {col['type']} — fine for scores/coordinates, wrong if it ever holds rupees", **span))
    if col["tname"] in ("DateTime", "TIMESTAMP") and not col["tz"]:
        out.append(finding("DB-TIMESTAMP-NAIVE", BLOCKING, file, col["line"],
                           f"{where} is {col['type']} without timezone=True — all timestamps are TIMESTAMPTZ (CLAUDE.md Part 4, RULE-DB-004)", **span))
    if col["pk"] and col["tname"] in UUID_TYPES:
        out.append(finding("DB-002-UUID-PK", BLOCKING, file, col["line"],
                           f"{where} is a UUID primary key — all PKs are SERIAL integers (RULE-DB-002)", **span))
    elif col["pk"] and col["tname"] in ("String", "CHAR", "VARCHAR") and re.search(r"\((32|36)\)", col["type"]):
        out.append(finding("STRING-PK", REVIEW, file, col["line"],
                           f"{where} is a {col['type']} primary key (looks like a UUID string) — PKs are SERIAL integers (RULE-DB-002)", **span))
    for fk in col["fks"]:
        out += fk_findings(table, fk["ondelete"], file, fk["line"], fk["target"])
    return out


def fk_findings(table, ondelete, file, line, target=None):
    if table == HISTORY and ondelete == "CASCADE":
        return [finding("DB-007-HISTORY-CASCADE", BLOCKING, file, line,
                        f"{HISTORY} gets ON DELETE CASCADE (→ {target}) — the table is append-only forever, no cascading deletes (RULE-DB-007)")]
    if table == ADMIN_LOGS and ondelete == "CASCADE":
        return [finding("DB-008-ADMIN-LOG-CASCADE", BLOCKING, file, line,
                        f"{ADMIN_LOGS} gets ON DELETE CASCADE (→ {target}) — audit rows are permanent, no FK cascades (RULE-DB-008)")]
    if table == ADMIN_LOGS and ondelete in ("SET NULL", "SET DEFAULT"):
        return [finding("DB-008-ADMIN-LOG-CASCADE", REVIEW, file, line,
                        f"{ADMIN_LOGS} gets ON DELETE {ondelete} (→ {target}) — deleting the parent would rewrite audit rows (RULE-DB-008: no FK cascades)")]
    return []


# ---------- migrations ----------
def parse_migration(path, src):
    """→ {'path', 'revision', 'down', 'rev_line', 'down_line', 'has_down', 'upgrade', 'downgrade', 'error'}"""
    m = {"path": path, "revision": None, "down": None, "rev_line": 1, "down_line": 1, "has_down": False,
         "upgrade": None, "downgrade": None, "error": None}
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        m["error"] = f"line {e.lineno}: {e.msg}"; m["rev_line"] = e.lineno or 1
        return m
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            tgt = node.targets[0] if isinstance(node, ast.Assign) else node.target
            if isinstance(tgt, ast.Name) and node.value is not None:
                if tgt.id == "revision":
                    m["revision"], m["rev_line"] = _str(node.value), node.lineno
                elif tgt.id == "down_revision":
                    v = node.value
                    m["down"] = tuple(_str(e) for e in v.elts) if isinstance(v, (ast.Tuple, ast.List)) else _str(v)
                    m["down_line"], m["has_down"] = node.lineno, True
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in ("upgrade", "downgrade"):
            m[node.name] = node
    return m


def is_empty_body(fn):
    """True when a function does nothing: only `pass`, `...`, a docstring, or raises NotImplementedError."""
    for st in fn.body:
        if isinstance(st, ast.Pass): continue
        if isinstance(st, ast.Expr) and isinstance(st.value, ast.Constant): continue
        if isinstance(st, ast.Raise) and "NotImplemented" in _src(st.exc): continue
        return False
    return True


def ops(fn):
    """Alembic operations inside a function, in source order, normalised:
    [{'op', 'line', 'end', 'table', 'call', + 'columns' | 'column' | 'name' | 'new' | 'sql'}]
    Understands `op.x(...)`, `with op.batch_alter_table("t") as b: b.x(...)` and any `<x>.execute("SQL")`."""
    if fn is None:
        return []
    batch = {}
    for node in ast.walk(fn):
        if isinstance(node, ast.With):
            for item in node.items:
                c = item.context_expr
                if isinstance(c, ast.Call) and _name(c) == "batch_alter_table" and isinstance(item.optional_vars, ast.Name) and c.args:
                    batch[item.optional_vars.id] = _str(c.args[0])
    calls = [n for n in ast.walk(fn) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
             and ((isinstance(n.func.value, ast.Name) and (n.func.value.id == "op" or n.func.value.id in batch)) or n.func.attr == "execute")]
    out = []
    for c in sorted(calls, key=lambda c: (c.lineno, c.col_offset)):
        owner = c.func.value.id if isinstance(c.func.value, ast.Name) else ""
        bt, name, a = batch.get(owner), c.func.attr, c.args
        s = lambda i: _str(a[i]) if len(a) > i else None
        kws = lambda *keys: next((_str(_kw(c, k)) for k in keys if _str(_kw(c, k))), None)
        d = {"op": name, "line": c.lineno, "end": c.end_lineno, "table": bt, "call": c}
        if name == "create_table":
            d["table"] = s(0); d["columns"] = [column_info(x) for x in a[1:] if _name(x) == "Column"]
            d["fkcs"] = [x for x in a[1:] if _name(x) == "ForeignKeyConstraint"]
        elif name in ("drop_table",):
            d["table"] = s(0)
        elif name == "rename_table":
            d["table"], d["new"] = s(0), s(1) or kws("new_table_name")
        elif name == "add_column":
            col = a[0] if bt else (a[1] if len(a) > 1 else None)
            d["table"] = bt or s(0)
            d["column"] = column_info(col) if isinstance(col, ast.Call) and _name(col) == "Column" else None
        elif name in ("drop_column", "alter_column"):
            d["table"], d["name"] = (bt, s(0)) if bt else (s(0), s(1))
        elif name in ("create_index", "create_unique_constraint", "create_check_constraint", "create_primary_key",
                      "create_foreign_key", "drop_constraint", "drop_index", "create_exclude_constraint"):
            d["name"] = s(0)
            d["table"] = bt or s(1) or kws("table_name", "source_table")
        elif name == "execute":
            d["sql"] = _strings(c)
        out.append(d)
    return out


def _len(type_src):
    m = re.search(r"\((\d+)", type_src)
    return int(m.group(1)) if m else None

INT_RANK = {"SmallInteger": 1, "SMALLINT": 1, "Integer": 2, "INTEGER": 2, "BigInteger": 3, "BIGINT": 3}

def type_change(old, new):
    """Compare two type expressions (source text) → 'narrowing' | 'widening' | 'unknown'."""
    o, n = re.sub(r"^(sa|sqlalchemy|postgresql)\.", "", old), re.sub(r"^(sa|sqlalchemy|postgresql)\.", "", new)
    ob, nb = re.match(r"\w+", o), re.match(r"\w+", n)
    if not ob or not nb:
        return "unknown"
    ob, nb = ob.group(0), nb.group(0)
    strings = ("String", "VARCHAR", "CHAR")
    if ob in strings and nb in strings and _len(o) and _len(n):
        return "narrowing" if _len(n) < _len(o) else "widening"
    if ob == "Text" and nb in strings: return "narrowing"
    if ob in strings and nb == "Text": return "widening"
    if ob in INT_RANK and nb in INT_RANK:
        return "narrowing" if INT_RANK[nb] < INT_RANK[ob] else "widening"
    if ob in ("Numeric", "NUMERIC", "DECIMAL") and nb == ob:
        po, pn = [int(x) for x in re.findall(r"\d+", o)], [int(x) for x in re.findall(r"\d+", n)]
        if len(po) == 2 and len(pn) == 2:
            return "narrowing" if pn[0] - pn[1] < po[0] - po[1] or pn[1] < po[1] else "widening"
    if ob in ("Numeric", "NUMERIC", "DECIMAL") and nb in FLOAT_TYPES | set(INT_RANK): return "narrowing"
    return "unknown"


SQL_MUTATE = re.compile(r"\b(UPDATE|DELETE\s+FROM|TRUNCATE(?:\s+TABLE)?)\s+(?:ONLY\s+)?\"?(\w+)\"?", re.I)

def sql_findings(sql, file, line, end, created, in_upgrade):
    """Rules for raw SQL passed to execute(). `created` = tables created earlier in the same upgrade()."""
    out, span = [], dict(end=end)
    for verb, table in SQL_MUTATE.findall(sql):
        t, verb = table.lower(), re.sub(r"\s+", " ", verb.upper())
        if t == HISTORY:
            out.append(finding("DB-007-HISTORY-MUTATION", BLOCKING, file, line,
                               f"raw SQL `{verb} {t}` — {HISTORY} is append-only: no UPDATE or DELETE, ever (RULE-DB-007)", **span))
        elif t == ADMIN_LOGS:
            out.append(finding("DB-008-ADMIN-LOG-MUTATION", BLOCKING, file, line,
                               f"raw SQL `{verb} {t}` — audit rows are permanent (RULE-DB-008)", **span))
        elif in_upgrade and verb != "UPDATE" and t not in created:
            out.append(finding("DATA-DELETE", REVIEW, file, line, f"raw SQL `{verb} {t}` deletes rows in upgrade() — irreversible data loss unless intended", **span))
        elif in_upgrade and t not in created:
            out.append(finding("DATA-UPDATE", NOTE, file, line,
                               f"raw SQL `UPDATE {t}` — a data backfill inside the migration transaction; on a large table it holds row locks for its whole duration", **span))
    m = re.search(r"(?:CREATE|ALTER)\s+TABLE\s+(?:IF\s+(?:NOT\s+)?EXISTS\s+)?\"?(\w+)", sql, re.I)
    if m and re.search(r"ON\s+DELETE\s+CASCADE", sql, re.I):
        out += fk_findings(m.group(1).lower(), "CASCADE", file, line, "raw SQL")
    ddl = bool(re.search(r"CREATE\s+TABLE|ADD\s+COLUMN|ALTER\s+COLUMN", sql, re.I))
    if ddl:
        for col, typ in re.findall(r"\b(\w+)\s+(REAL|FLOAT[48]?|DOUBLE\s+PRECISION)\b", sql, re.I):
            if is_money(col):
                out.append(finding("DB-001-FLOAT-MONEY", BLOCKING, file, line, f"raw SQL: {col} is money but typed {typ.upper()} — money is NUMERIC(12,2) (RULE-DB-001)", **span))
        if re.search(r"\bTIMESTAMP\b(?!\s*(?:\(\d+\)\s*)?WITH\s+TIME\s+ZONE)", sql, re.I):
            out.append(finding("DB-TIMESTAMP-NAIVE", BLOCKING, file, line, "raw SQL declares TIMESTAMP without time zone — all timestamps are TIMESTAMPTZ", **span))
        if re.search(r"\bUUID\b[^,;]*PRIMARY\s+KEY", sql, re.I):
            out.append(finding("DB-002-UUID-PK", BLOCKING, file, line, "raw SQL declares a UUID primary key — PKs are SERIAL integers (RULE-DB-002)", **span))
    if not in_upgrade:
        return out
    alt = re.search(r"ALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?\"?(\w+)", sql, re.I)
    if alt and alt.group(1).lower() in created:
        return out                      # reshaping a table this same migration created — it is empty
    for table in re.findall(r"DROP\s+TABLE\s+(?:IF\s+EXISTS\s+)?\"?(\w+)", sql, re.I):
        out.append(drop_table_finding(table.lower(), file, line, end))
    for col in re.findall(r"DROP\s+COLUMN\s+(?:IF\s+EXISTS\s+)?\"?(\w+)", sql, re.I):
        out.append(finding("DROP-COLUMN", REVIEW, file, line, f"raw SQL drops column {col} — data is lost and code still reading it breaks", **span))
    if re.search(r"\bRENAME\s+(COLUMN|TO|CONSTRAINT)\b", sql, re.I):
        out.append(finding("RENAME", REVIEW, file, line, "raw SQL rename — code already deployed still uses the old name during a rolling deploy", **span))
    if re.search(r"ALTER\s+COLUMN\s+\"?\w+\"?\s+(SET\s+DATA\s+)?TYPE\b", sql, re.I):
        out.append(finding("TYPE-CHANGE", REVIEW, file, line, "raw SQL changes a column type — table rewrite under ACCESS EXCLUSIVE lock; narrowing loses data", **span))
    if re.search(r"SET\s+NOT\s+NULL", sql, re.I):
        out.append(finding("SET-NOT-NULL", REVIEW, file, line, "raw SQL SET NOT NULL — fails if any row is NULL; needs a backfill first", **span))
    for col, rest in re.findall(r"ADD\s+COLUMN\s+(?:IF\s+NOT\s+EXISTS\s+)?\"?(\w+)\"?\s+([^,;]*)", sql, re.I):
        t = re.search(r"ALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?\"?(\w+)", sql, re.I)
        if re.search(r"NOT\s+NULL", rest, re.I) and not re.search(r"\bDEFAULT\b", rest, re.I) and not (t and t.group(1).lower() in created):
            out.append(finding("ADD-NOT-NULL-NO-DEFAULT", BLOCKING, file, line,
                               f"raw SQL adds NOT NULL column {col} without DEFAULT — fails on a table that already has rows", **span))
    for uniq, conc, table in re.findall(r"CREATE\s+(UNIQUE\s+)?INDEX\s+(CONCURRENTLY\s+)?(?:IF\s+NOT\s+EXISTS\s+)?\"?\w+\"?\s+ON\s+(?:ONLY\s+)?\"?(\w+)", sql, re.I):
        out += index_findings(table.lower(), bool(uniq), bool(conc), file, line, end, created, checked=False)
    return out


def drop_table_finding(table, file, line, end):
    if table in PROTECTED:
        return finding("PROTECTED-TABLE-DROP", BLOCKING, file, line,
                       f"drops {table} — this table is permanent ({'RULE-DB-007' if table == HISTORY else 'RULE-DB-008'})", end=end)
    return finding("DROP-TABLE", REVIEW, file, line, f"drops table {table} — all rows are lost; downgrade() cannot bring the data back", end=end)


def index_findings(table, unique, concurrent, file, line, end, created, checked):
    out = []
    if table in created:
        return out
    if unique:
        out.append(finding("UNIQUE-NO-DATA-CHECK", NOTE, file, line,
                           f"unique index/constraint on existing table {table}" + ("" if checked else " with no data check before it") +
                           " — the migration fails if duplicates already exist", end=end))
    if not concurrent:
        hot = " (large, hot table)" if table in HOT_TABLES else ""
        out.append(finding("INDEX-NOT-CONCURRENT", NOTE, file, line,
                           f"index on existing table {table}{hot} built without postgresql_concurrently — writes to the table block until it finishes", end=end))
    return out


def check_migration(path, src):
    """All single-file rules for one migration. Returns findings (unfiltered — see `keep`)."""
    m = parse_migration(path, src)
    if m["error"]:
        return [finding("MIG-SYNTAX", BLOCKING, path, m["rev_line"], f"migration does not parse: {m['error']}", file_level=True)]
    out = []
    if not m["revision"]:
        out.append(finding("MIG-NO-REVISION", BLOCKING, path, m["rev_line"], "no `revision = \"…\"` — Alembic cannot place this file in the chain", file_level=True))
    if m["upgrade"] is None:
        out.append(finding("MIG-NO-UPGRADE", BLOCKING, path, 1, "no upgrade() function", file_level=True))
    if m["downgrade"] is None:
        out.append(finding("MIG-NO-DOWNGRADE", BLOCKING, path, 1, "no downgrade() function — every migration implements both (CLAUDE.md Part 4 rule 1)", file_level=True))
    elif is_empty_body(m["downgrade"]):
        out.append(finding("MIG-EMPTY-DOWNGRADE", BLOCKING, path, m["downgrade"].lineno,
                           "downgrade() is empty — a failed deploy cannot be rolled back (CLAUDE.md Part 4 rule 1)", file_level=True))
    up, down = ops(m["upgrade"]), ops(m["downgrade"])
    created, checked = set(), False
    for o in up:
        t, span = o["table"], dict(end=o["end"])
        if o["op"] == "create_table":
            for col in o["columns"]:
                out += column_findings(col, t, path)
            for fkc in o["fkcs"]:
                out += fk_findings(t, (_str(_kw(fkc, "ondelete")) or "").upper(), path, fkc.lineno)
            created.add(t)
        elif o["op"] == "add_column" and o["column"]:
            col = o["column"]
            out += column_findings(col, t, path)
            if col["nullable"] is False and not col["server_default"] and t not in created:
                out.append(finding("ADD-NOT-NULL-NO-DEFAULT", BLOCKING, path, o["line"],
                                   f"adds NOT NULL column {t}.{col['name']} without server_default — fails on a table that already has rows "
                                   "(add it nullable or with a server_default, backfill, then tighten)", **span))
            if col["unique"]:
                out += index_findings(t, True, True, path, o["line"], o["end"], created, checked)
        elif o["op"] == "drop_table":
            out.append(drop_table_finding(t, path, o["line"], o["end"]))
        elif o["op"] == "drop_column":
            out.append(finding("DROP-COLUMN", REVIEW, path, o["line"],
                               f"drops column {t}.{o['name']} — data is lost (downgrade can only re-create it empty) and code still reading it breaks", **span))
        elif o["op"] == "rename_table":
            out.append(finding("RENAME", REVIEW, path, o["line"], f"renames table {t} → {o['new']} — code already deployed still uses the old name during a rolling deploy", **span))
        elif o["op"] == "alter_column":
            c, where = o["call"], f"{t}.{o['name']}"
            new = _str(_kw(c, "new_column_name"))
            if new:
                out.append(finding("RENAME", REVIEW, path, o["line"], f"renames column {where} → {new} — code already deployed still uses the old name during a rolling deploy", **span))
            if _kw(c, "type_") is not None:
                old_t, new_t = _src(_kw(c, "existing_type")), _src(_kw(c, "type_"))
                kind = type_change(old_t, new_t) if old_t else "unknown"
                if kind == "widening":
                    out.append(finding("TYPE-CHANGE", NOTE, path, o["line"], f"widens {where}: {old_t} → {new_t} — check whether it rewrites the table", **span))
                else:
                    what = f"NARROWS {where}: {old_t} → {new_t} — existing values may not fit" if kind == "narrowing" else \
                        f"changes the type of {where} to {new_t}" + (f" (from {old_t})" if old_t else " (old type not stated)") + " — may lose data and rewrites the table"
                    out.append(finding("TYPE-CHANGE", REVIEW, path, o["line"], what, **span))
                tn = _kw(c, "type_")
                fake = {"name": o["name"], "type": new_t, "tname": _name(tn), "line": o["line"], "end": o["end"], "pk": False, "fks": [],
                        "tz": isinstance(tn, ast.Call) and (_is(_kw(tn, "timezone"), True) or (bool(tn.args) and _is(tn.args[0], True)))}
                out += column_findings(fake, t, path)
            if _is(_kw(c, "nullable"), False) and t not in created:
                out.append(finding("SET-NOT-NULL", REVIEW, path, o["line"], f"sets {where} NOT NULL — fails if any existing row is NULL; needs a backfill before it", **span))
        elif o["op"] == "create_index":
            out += index_findings(t, _is(_kw(o["call"], "unique"), True), _is(_kw(o["call"], "postgresql_concurrently"), True),
                                  path, o["line"], o["end"], created, checked)
        elif o["op"] == "create_unique_constraint":
            out += index_findings(t, True, True, path, o["line"], o["end"], created, checked)
        elif o["op"] == "create_foreign_key":
            out += fk_findings(t, (_str(_kw(o["call"], "ondelete")) or "").upper(), path, o["line"])
        elif o["op"] == "execute":
            out += sql_findings(o["sql"], path, o["line"], o["end"], created, True)
            for t2 in re.findall(r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?\"?(\w+)", o["sql"], re.I):
                created.add(t2.lower())
            checked = True          # some SQL ran before a later unique constraint — may be the data check
    for o in down:
        if o["op"] == "execute":
            out += sql_findings(o["sql"], path, o["line"], o["end"], set(), False)
    # downgrade() should undo what upgrade() created
    if m["downgrade"] is not None and not is_empty_body(m["downgrade"]):
        down_sql = " ".join(o.get("sql", "") for o in down).lower()
        dropped_t = {o["table"] for o in down if o["op"] == "drop_table"}
        dropped_c = {(o["table"], o["name"]) for o in down if o["op"] == "drop_column"}
        left = [f"table {t}" for t in sorted(x for x in created if x) if t not in dropped_t and t not in down_sql]
        left += [f"column {o['table']}.{o['column']['name']}" for o in up if o["op"] == "add_column" and o["column"]
                 and o["table"] not in created and (o["table"], o["column"]["name"]) not in dropped_c and str(o["column"]["name"]) not in down_sql]
        if left:
            out.append(finding("DOWNGRADE-INCOMPLETE", REVIEW, path, m["downgrade"].lineno,
                               "downgrade() does not remove what upgrade() creates: " + ", ".join(left), file_level=True))
    return out


def check_chain(revs, changed=()):
    """revs: [parse_migration(...) dicts] for every file in versions/. One linear chain, exactly one head."""
    out, changed = [], set(changed)
    ok = [r for r in revs if r["revision"] and not r["error"]]
    by = {}
    for r in ok:
        by.setdefault(r["revision"], []).append(r)
    prefer = lambda rs: sorted(rs, key=lambda r: (r["path"] not in changed, r["path"]))
    for rev, rs in by.items():
        if len(rs) > 1:
            r = prefer(rs)[0]
            out.append(finding("CHAIN-DUPLICATE", BLOCKING, r["path"], r["rev_line"],
                               f"revision \"{rev}\" is declared by {len(rs)} files: " + ", ".join(sorted(x["path"].split("/")[-1] for x in rs)), file_level=True))
    parents = lambda r: [p for p in (r["down"] if isinstance(r["down"], tuple) else (r["down"],)) if p]
    referenced = set()
    for r in ok:
        for p in parents(r):
            referenced.add(p)
            if p not in by:
                out.append(finding("CHAIN-BROKEN", BLOCKING, r["path"], r["down_line"],
                                   f"down_revision \"{p}\" does not exist in versions/ — the chain is broken", file_level=True))
        if isinstance(r["down"], tuple) and len(parents(r)) > 1:
            out.append(finding("CHAIN-MERGE", NOTE, r["path"], r["down_line"], f"merge revision with {len(parents(r))} parents — the history is no longer linear", file_level=True))
    heads = [r for r in ok if r["revision"] not in referenced]
    roots = [r for r in ok if not parents(r)]
    if len({r["revision"] for r in heads}) > 1:
        names = ", ".join(sorted(f"{r['revision']} ({r['path'].split('/')[-1]})" for r in heads))
        for r in [h for h in heads if h["path"] in changed] or prefer(heads)[:1]:
            out.append(finding("CHAIN-MULTIPLE-HEADS", BLOCKING, r["path"], r["down_line"],
                               f"{len(heads)} heads: {names} — `alembic upgrade head` fails; point down_revision at the current head", file_level=True))
    if ok and (not roots or not heads):
        r = prefer(ok)[0]
        out.append(finding("CHAIN-NO-ROOT", BLOCKING, r["path"], r["down_line"], "the revision chain has no root or no head (a cycle)", file_level=True))
    elif len(roots) > 1:
        r = prefer(roots)[0]
        out.append(finding("CHAIN-BROKEN", BLOCKING, r["path"], r["down_line"],
                           f"{len(roots)} root revisions (down_revision = None): " + ", ".join(sorted(x["revision"] for x in roots)), file_level=True))
    return out


def chain_order(revs):
    """Revisions from root to head (falls back to file name order when the chain is not linear)."""
    ok = [r for r in revs if r["revision"] and not r["error"]]
    child = {}
    for r in ok:
        if isinstance(r["down"], str):
            child.setdefault(r["down"], []).append(r)
    roots = [r for r in ok if not r["down"]]
    if len(roots) != 1 or any(len(v) > 1 for v in child.values()):
        return sorted(ok, key=lambda r: r["path"])
    order, cur = [], roots[0]
    while cur and cur not in order:
        order.append(cur)
        cur = (child.get(cur["revision"]) or [None])[0]
    return order if len(order) == len(ok) else sorted(ok, key=lambda r: r["path"])


def single_head(revs):
    """The one head revision id, or None when there is not exactly one."""
    ok = [r for r in revs if r["revision"] and not r["error"]]
    ref = {p for r in ok for p in (r["down"] if isinstance(r["down"], tuple) else (r["down"],)) if p}
    heads = {r["revision"] for r in ok} - ref
    return heads.pop() if len(heads) == 1 else None


# ---------- models ----------
def parse_models(path, src):
    """→ {table: {'file', 'class', 'line', 'columns': {name: column_info + 'annotation'}, 'relationships': [...], 'node'}}"""
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return {}
    out = {}
    for cls in [n for n in tree.body if isinstance(n, ast.ClassDef)]:
        table, cols, rels = None, {}, []
        for st in cls.body:
            if isinstance(st, ast.Assign) and isinstance(st.targets[0], ast.Name) and st.targets[0].id == "__tablename__":
                table = _str(st.value)
            tgt = st.target if isinstance(st, ast.AnnAssign) else st.targets[0] if isinstance(st, ast.Assign) else None
            val = getattr(st, "value", None)
            if not isinstance(tgt, ast.Name) or not isinstance(val, ast.Call):
                continue
            ann = _src(st.annotation) if isinstance(st, ast.AnnAssign) else ""
            if _name(val) in ("mapped_column", "Column"):
                c = column_info(val, tgt.id); c["annotation"], c["attr"] = ann, tgt.id
                c["line"], c["end"] = st.lineno, st.end_lineno
                cols[c["name"]] = c
            elif _name(val) == "relationship":
                rels.append({"attr": tgt.id, "target": ann + " " + (_str(val.args[0]) or "" if val.args else ""),
                             "cascade": _str(_kw(val, "cascade")) or "", "line": st.lineno, "end": st.end_lineno})
        if table:
            out[table] = {"file": path, "class": cls.name, "line": cls.lineno, "columns": cols, "relationships": rels, "node": cls}
    return out


def check_model(path, src):
    out = []
    for table, m in parse_models(path, src).items():
        for col in m["columns"].values():
            out += column_findings(col, table, path)
            if is_money(col["name"]) and re.search(r"\bfloat\b", col["annotation"]) and col["tname"] not in FLOAT_TYPES:
                out.append(finding("DB-001-FLOAT-MONEY", REVIEW, path, col["line"],
                                   f"{table}.{col['name']} is money but annotated {col['annotation']} — Python side must be Decimal (RULE-DB-001)", end=col["end"]))
            if table == "users" and col["name"] == "kyc_status":
                if col["default"]:
                    out.append(finding("KYC-STATUS-DEFAULT", BLOCKING, path, col["line"],
                                       "User.kyc_status has a Python-level default — providers/admins would get 'pending' and hit the KYC gate; "
                                       "/auth/register sets it explicitly for customer/driver only (CLAUDE.md 15.6)", end=col["end"]))
                elif col["server_default"]:
                    out.append(finding("KYC-STATUS-DEFAULT", REVIEW, path, col["line"],
                                       "User.kyc_status has a server_default in the MODEL — SQLAlchemy then omits the column on INSERT and non-customer "
                                       "roles get the DB default instead of NULL (CLAUDE.md 15.6 allows the DB default only as a migration-level safety net)", end=col["end"]))
        # every FK declared anywhere in the class (columns and __table_args__)
        for n in ast.walk(m["node"]):
            if isinstance(n, ast.Call) and _name(n) in ("ForeignKey", "ForeignKeyConstraint"):
                tgt = _str(n.args[0]) if n.args else None
                out += [f for f in fk_findings(table, (_str(_kw(n, "ondelete")) or "").upper(), path, n.lineno, tgt)
                        if not any(o["rule"] == f["rule"] and o["line"] == f["line"] for o in out)]
        for r in m["relationships"]:
            hit = re.search(r"BookingStatusHistory|AdminLog\b", r["target"])
            if hit and re.search(r"\b(all|delete|delete-orphan)\b", r["cascade"]):
                rule = "DB-007-HISTORY-CASCADE" if "History" in hit.group(0) else "DB-008-ADMIN-LOG-CASCADE"
                out.append(finding(rule, BLOCKING, path, r["line"],
                                   f"relationship {m['class']}.{r['attr']} has cascade=\"{r['cascade']}\" → deleting the parent deletes "
                                   f"{hit.group(0)} rows through the ORM; these rows are permanent ({'RULE-DB-007' if 'History' in hit.group(0) else 'RULE-DB-008'})",
                                   end=r["end"]))
    return out


# ---------- model ↔ migration drift ----------
def replay(revs_in_order, sources):
    """Statically replay every migration's upgrade() → {table: set(columns)}. `sources` = {path: source}."""
    schema = {}
    for r in revs_in_order:
        m = parse_migration(r["path"], sources[r["path"]])
        for o in ops(m["upgrade"]):
            t = o["table"]
            if o["op"] == "create_table":
                schema[t] = {c["name"] for c in o["columns"]}
            elif o["op"] == "add_column" and o["column"]:
                schema.setdefault(t, set()).add(o["column"]["name"])
            elif o["op"] == "drop_column":
                schema.get(t, set()).discard(o["name"])
            elif o["op"] == "drop_table":
                schema.pop(t, None)
            elif o["op"] == "rename_table" and t in schema:
                schema[o["new"]] = schema.pop(t)
            elif o["op"] == "alter_column" and _str(_kw(o["call"], "new_column_name")) and o["name"] in schema.get(t, ()):
                schema[t].discard(o["name"]); schema[t].add(_str(_kw(o["call"], "new_column_name")))
            elif o["op"] == "execute":
                for t2, c in re.findall(r"ALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?\"?(\w+)\"?\s+ADD\s+COLUMN\s+(?:IF\s+NOT\s+EXISTS\s+)?\"?(\w+)", o["sql"], re.I):
                    schema.setdefault(t2.lower(), set()).add(c)
                for t2 in re.findall(r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?\"?(\w+)", o["sql"], re.I):
                    schema.setdefault(t2.lower(), set())          # columns unknown — never report drift for it
                    schema[t2.lower()].add("*")
    return schema


def check_drift(base_models, head_models, changed_model_files, schema, changed_migrations):
    """base_models / head_models: {table: parse_models entry} (base: only the changed model files).
    schema: replay() of all migrations at head. changed_migrations: [(path, source)] added or modified in this change."""
    out = []
    for table, m in sorted(head_models.items()):
        if m["file"] not in changed_model_files:
            continue
        cols = schema.get(table)
        if cols is not None and "*" in cols:
            continue
        new = [c for name, c in m["columns"].items() if name not in base_models.get(table, {}).get("columns", {})]
        if cols is None and table not in base_models:
            out.append(finding("DRIFT-MODEL-NO-MIGRATION", BLOCKING, m["file"], m["line"],
                               f"model {m['class']} declares new table {table} but no migration creates it — every query on it fails in production"))
            continue
        for c in new:
            if c["name"] not in (cols or ()):
                out.append(finding("DRIFT-MODEL-NO-MIGRATION", BLOCKING, m["file"], c["line"],
                                   f"model column {table}.{c['name']} is new but no migration adds it — SELECTs on {table} fail with UndefinedColumn in production", end=c["end"]))
    for table, m in sorted(base_models.items()):
        gone = [n for n in m["columns"] if table in head_models and n not in head_models[table]["columns"]]
        for n in gone:
            if n in schema.get(table, ()):
                out.append(finding("DRIFT-MODEL-COLUMN-REMOVED", NOTE, head_models[table]["file"], head_models[table]["line"],
                                   f"model no longer maps {table}.{n} but no migration drops it — fine as step 1 of a two-step drop, otherwise dead data"))
    for path, src in changed_migrations:
        m = parse_migration(path, src)
        for o in ops(m["upgrade"]):
            t = o["table"]
            if o["op"] == "create_table" and t not in head_models:
                out.append(finding("DRIFT-MIGRATION-NO-MODEL", REVIEW, path, o["line"], f"creates table {t} but no model in app/models/ declares it", end=o["end"]))
            elif o["op"] in ("create_table", "add_column") and t in head_models:
                for c in (o["columns"] if o["op"] == "create_table" else [o["column"]] if o["column"] else []):
                    if c["name"] not in head_models[t]["columns"]:
                        out.append(finding("DRIFT-MIGRATION-NO-MODEL", REVIEW, path, c["line"],
                                           f"adds {t}.{c['name']} but model {head_models[t]['class']} ({head_models[t]['file']}) has no such column", end=c["end"]))
            elif o["op"] == "drop_column" and t in head_models and o["name"] in head_models[t]["columns"]:
                c = head_models[t]["columns"][o["name"]]
                out.append(finding("DRIFT-DROPPED-STILL-IN-MODEL", BLOCKING, path, o["line"],
                                   f"drops {t}.{o['name']} but model {head_models[t]['class']} still maps it ({head_models[t]['file']}:{c['line']}) — every SELECT on {t} fails after the migration", end=o["end"]))
            elif o["op"] == "drop_table" and t in head_models:
                out.append(finding("DRIFT-DROPPED-STILL-IN-MODEL", BLOCKING, path, o["line"],
                                   f"drops table {t} but model {head_models[t]['class']} still maps it ({head_models[t]['file']}:{head_models[t]['line']})", end=o["end"]))
    return out


# ---------- selection + output ----------
def keep(findings, status, added):
    """Only what this change introduces: everything in new files; in modified files only findings on added lines
    (or file-level ones). status: {path: 'A'|'M'|…}; added: {path: set(line numbers)}."""
    out = []
    for f in findings:
        st = status.get(f["file"])
        if st is None:
            continue
        if st != "A" and not f["file_level"] and not any(n in added.get(f["file"], ()) for n in range(f["line"], f["end"] + 1)):
            continue
        out.append(f)
    return out


def number(findings):
    """Stable order (severity, file, line) and ids D1, D2 … ; exact duplicates removed."""
    rank = {BLOCKING: 0, REVIEW: 1, NOTE: 2}
    seen, out = set(), []
    for f in sorted(findings, key=lambda f: (rank[f["severity"]], f["file"], f["line"], f["rule"])):
        key = (f["rule"], f["file"], f["line"], f["message"])
        if key not in seen:
            seen.add(key); out.append({k: f[k] for k in ("rule", "severity", "file", "line", "message")})
    for n, f in enumerate(out, 1):
        f["id"] = f"D{n}"
    return out


def to_markdown(res):
    lines = ["# Deterministic findings — computed by qa/lib/migration_checks.py (static analysis, no database)", "",
             f"Changed database files: {', '.join(f'`{p}` ({s})' for p, s in sorted(res['files'].items()))}", "",
             "BLOCKING = a rule is broken; you may add context but never drop or soften it.",
             "REVIEW = risky, not decidable from syntax; you must rule on each: BLOCKING, SHOULD-FIX or SAFE (with the evidence).",
             "NOTE = information; rule NOTED, or raise it if your reading of the code says it matters.", "",
             "| # | Severity | Rule | Where | What |", "|---|---|---|---|---|"]
    for f in res["findings"]:
        msg = f["message"].replace("|", "\\|")
        lines.append(f"| {f['id']} | {f['severity']} | {f['rule']} | `{f['file']}:{f['line']}` | {msg} |")
    if not res["findings"]:
        lines.append("| — | — | — | — | no deterministic findings |")
    lines += ["", f"Migration chain at head: {res['chain']}", f"Round trip: {res['roundtrip']}"]
    return "\n".join(lines) + "\n"


# ---------- I/O ----------
def git(repo, *a):
    return subprocess.run(["git", "-C", repo, *a], capture_output=True, text=True)

def added_lines(repo, base, head, path):
    out, n = set(), 0
    for line in git(repo, "diff", "-U0", base, head, "--", path).stdout.splitlines():
        m = re.match(r"@@ -\S+ \+(\d+)(?:,(\d+))?", line)
        if m:
            out |= set(range(int(m.group(1)), int(m.group(1)) + int(m.group(2) or 1)))
    return out


def analyse(repo, base, head, prefix="web_torque", roundtrip=None):
    vdir, mdir = f"{prefix}/migrations/versions/", f"{prefix}/app/models/"
    watched = [f"{prefix}/migrations", f"{prefix}/app/models", f"{prefix}/alembic.ini"]
    status = {}
    for line in git(repo, "diff", "--name-status", "--no-renames", base, head, "--", *watched).stdout.splitlines():
        st, path = line.split("\t", 1)
        status[path] = st[0]
    res = {"status": "db-changes" if status else "none", "files": status, "findings": [], "chain": "", "roundtrip": "not run",
           "base_head": None, "head": None, "new_revisions": 0}
    if not status:
        return res
    show = lambda ref, p: git(repo, "show", f"{ref}:{p}").stdout
    ls = lambda ref, d: [p for p in git(repo, "ls-tree", "-r", "--name-only", ref, "--", d).stdout.splitlines() if p.endswith(".py") and "__pycache__" not in p]
    live = {p: s for p, s in status.items() if s != "D"}
    added = {p: added_lines(repo, base, head, p) for p, s in live.items() if s != "A"}
    raw = []
    # migrations
    mig_src = {p: show(head, p) for p in ls(head, vdir)}
    revs = [parse_migration(p, s) for p, s in mig_src.items()]
    base_revs = [parse_migration(p, show(base, p)) for p in ls(base, vdir)]
    for p in [p for p in live if p.startswith(vdir) and p.endswith(".py")]:
        raw += check_migration(p, mig_src[p])
        if status[p] == "M":
            raw.append(finding("MIG-EDITED-MERGED", REVIEW, p, min(added[p] or {1}),
                               "edits a migration that already exists on main — databases that already ran it will never see the change; add a new revision instead", file_level=True))
    chain = check_chain(revs, changed=[p for p in live if p.startswith(vdir)])
    base_chain_rules = {(f["rule"], f["message"]) for f in check_chain(base_revs)}
    raw += [f for f in chain if (f["rule"], f["message"]) not in base_chain_rules]      # pre-existing chain problems are not this change's
    # a broken chain may be reported on an untouched file — make it visible anyway
    for f in raw:
        if f["rule"].startswith("CHAIN-") and f["file"] not in status:
            status[f["file"]] = "chain"
    res["head"], res["base_head"] = single_head(revs), single_head(base_revs)
    res["new_revisions"] = len({r["revision"] for r in revs} - {r["revision"] for r in base_revs})
    res["chain"] = f"{len(revs)} revisions, head {res['head'] or 'AMBIGUOUS'} (base head {res['base_head'] or 'AMBIGUOUS'}, {res['new_revisions']} new)"
    # models
    head_models, base_models = {}, {}
    for p in ls(head, mdir):
        src = show(head, p)
        head_models.update(parse_models(p, src))
        if p in live:
            raw += check_model(p, src)
            if status[p] != "A":
                base_models.update(parse_models(p, show(base, p)))
    changed_migs = [(p, mig_src[p]) for p in sorted(live) if p.startswith(vdir) and p.endswith(".py")]
    drift = check_drift(base_models, head_models, {p for p in live if p.startswith(mdir)}, replay(chain_order(revs), mig_src), changed_migs)
    for f in drift:
        f["file_level"] = f["rule"] in ("DRIFT-MODEL-NO-MIGRATION", "DRIFT-MODEL-COLUMN-REMOVED")   # computed from the base/head difference already
    raw += drift
    kept = keep(raw, status, added)
    if roundtrip and roundtrip.startswith("ROUNDTRIP: FAIL"):
        newest = changed_migs[-1][0] if changed_migs else sorted(status)[0]
        kept.append(finding("ROUNDTRIP-FAIL", BLOCKING, newest, 1, "the up/down/up round trip on a scratch database failed — " + roundtrip[len("ROUNDTRIP: FAIL"):].strip(" —")[:400]))
    res["roundtrip"] = roundtrip or "not run"
    res["findings"] = number(kept)
    res["files"] = {p: {"A": "added", "M": "modified", "D": "deleted", "chain": "chain"}.get(s, s) for p, s in status.items()}
    return res


def main():
    a = sys.argv[1:]
    opt = lambda k, d=None: a[a.index(k) + 1] if k in a else d
    rt = open(opt("--roundtrip")).readline().strip() if opt("--roundtrip") else None
    res = analyse(opt("--repo", "."), opt("--base"), opt("--head", "HEAD"), opt("--prefix", "web_torque"), rt)
    if opt("--json"): json.dump(res, open(opt("--json"), "w"), indent=1)
    if opt("--md"): open(opt("--md"), "w").write(to_markdown(res))
    n = lambda sev: sum(f["severity"] == sev for f in res["findings"])
    print(f"STATUS={res['status']}\nFILES={len(res['files'])}\nBLOCKING={n(BLOCKING)}\nREVIEW={n(REVIEW)}\nNOTE={n(NOTE)}\n"
          f"BASE_HEAD={res['base_head'] or ''}\nHEAD_REV={res['head'] or ''}\nNEW_REVISIONS={res['new_revisions']}")


if __name__ == "__main__":
    main()
