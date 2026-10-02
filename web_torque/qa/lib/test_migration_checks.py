"""Rule tests for the static migration/model checks — run: python3 qa/lib/test_migration_checks.py  (no database, no agents, $0)"""
import os, subprocess, tempfile
from migration_checks import (BLOCKING, REVIEW, NOTE, analyse, check_chain, check_drift, check_migration, check_model, chain_order,
                              is_money, keep, number, parse_migration, parse_models, replay, single_head, type_change, to_markdown)

HEAD = 'from alembic import op\nimport sqlalchemy as sa\nrevision = "018"\ndown_revision = "017"\n\n'

def mig(up, down="    op.drop_table('x')\n"):
    return HEAD + "def upgrade() -> None:\n" + up + "\n\ndef downgrade() -> None:\n" + down

def rules(findings, sev=None):
    return sorted(f["rule"] for f in findings if sev is None or f["severity"] == sev)

def M(up, down="    pass_ = 1\n"):
    return check_migration("m.py", mig(up, down))

# ---------- structure ----------
def test_empty_or_missing_downgrade_is_blocking():
    for body in ("    pass\n", '    """nothing to undo"""\n', "    ...\n", "    raise NotImplementedError('irreversible')\n"):
        assert "MIG-EMPTY-DOWNGRADE" in rules(M("    op.add_column('users', sa.Column('a', sa.Integer))\n", body), BLOCKING), body
    no_down = HEAD + "def upgrade():\n    op.add_column('users', sa.Column('a', sa.Integer))\n"
    assert rules(check_migration("m.py", no_down), BLOCKING) == ["MIG-NO-DOWNGRADE"]
    assert "MIG-NO-UPGRADE" in rules(check_migration("m.py", HEAD + "def downgrade():\n    op.drop_table('x')\n"))
    assert rules(check_migration("m.py", "def upgrade(:\n")) == ["MIG-SYNTAX"]
    assert "MIG-NO-REVISION" in rules(check_migration("m.py", "def upgrade():\n    pass\ndef downgrade():\n    x = 1\n"))

def test_clean_additive_migration_has_no_findings():
    up = ("    op.add_column('vehicles', sa.Column('colour', sa.String(30), nullable=True))\n"
          "    op.add_column('vehicles', sa.Column('seen', sa.Boolean(), nullable=False, server_default=sa.text('false')))\n"
          "    op.add_column('vehicles', sa.Column('at', sa.TIMESTAMP(timezone=True), nullable=True))\n"
          "    op.add_column('vehicles', sa.Column('est_cost', sa.Numeric(12, 2), nullable=True))\n")
    down = "    op.drop_column('vehicles', 'est_cost')\n    op.drop_column('vehicles', 'at')\n    op.drop_column('vehicles', 'seen')\n    op.drop_column('vehicles', 'colour')\n"
    assert M(up, down) == [], M(up, down)

# ---------- types ----------
def test_money_must_not_be_float():
    f = M("    op.add_column('bookings', sa.Column('tip_amount', sa.Float(), nullable=True))\n", "    op.drop_column('bookings', 'tip_amount')\n")
    assert rules(f) == ["DB-001-FLOAT-MONEY"] and f[0]["severity"] == BLOCKING and f[0]["line"] == 7
    f = M("    op.create_table('t', sa.Column('id', sa.Integer, primary_key=True), sa.Column('repair_cost', sa.REAL))\n", "    op.drop_table('t')\n")
    assert rules(f, BLOCKING) == ["DB-001-FLOAT-MONEY"]
    f = M("    op.add_column('service_providers', sa.Column('ranking_score', sa.Float, server_default='0'))\n", "    op.drop_column('service_providers', 'ranking_score')\n")
    assert rules(f) == ["FLOAT-COLUMN"] and f[0]["severity"] == NOTE, "a non-money float is only a note"
    f = M("    op.execute('ALTER TABLE bookings ADD COLUMN late_fee REAL')\n", "    op.drop_column('bookings', 'late_fee')\n")
    assert "DB-001-FLOAT-MONEY" in rules(f, BLOCKING)

def test_money_name_heuristic():
    for n in ("booking_fee", "total_amount", "gst_amount", "repair_cost", "price", "refund_amount", "total", "wallet_balance"):
        assert is_money(n), n
    for n in ("gst_rate", "fee_pct", "total_km", "payment_status", "ranking_score", "acceptance_rate_30d", "lat", "discount_percent", "refund_reason", "paid_at"):
        assert not is_money(n), n

def test_timestamps_must_be_timezone_aware():
    assert rules(M("    op.add_column('users', sa.Column('seen_at', sa.DateTime(), nullable=True))\n", "    op.drop_column('users', 'seen_at')\n"), BLOCKING) == ["DB-TIMESTAMP-NAIVE"]
    assert rules(M("    op.add_column('users', sa.Column('seen_at', sa.TIMESTAMP, nullable=True))\n", "    op.drop_column('users', 'seen_at')\n"), BLOCKING) == ["DB-TIMESTAMP-NAIVE"]
    assert M("    op.add_column('users', sa.Column('seen_at', sa.DateTime(timezone=True), nullable=True))\n", "    op.drop_column('users', 'seen_at')\n") == []
    assert M("    op.add_column('users', sa.Column('dob', sa.Date(), nullable=True))\n", "    op.drop_column('users', 'dob')\n") == []
    assert "DB-TIMESTAMP-NAIVE" in rules(M("    op.execute('ALTER TABLE users ADD COLUMN seen_at TIMESTAMP')\n", "    op.drop_column('users', 'seen_at')\n"))
    assert "DB-TIMESTAMP-NAIVE" not in rules(M("    op.execute('ALTER TABLE users ADD COLUMN seen_at TIMESTAMPTZ')\n", "    op.drop_column('users', 'seen_at')\n"))
    assert "DB-TIMESTAMP-NAIVE" not in rules(M("    op.execute('ALTER TABLE users ADD COLUMN seen_at TIMESTAMP WITH TIME ZONE')\n", "    op.drop_column('users', 'seen_at')\n"))

def test_no_uuid_primary_keys():
    up = "    op.create_table('t', sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True))\n"
    assert rules(M(up, "    op.drop_table('t')\n"), BLOCKING) == ["DB-002-UUID-PK"]
    up = "    op.create_table('t', sa.Column('id', sa.String(36), primary_key=True))\n"
    assert rules(M(up, "    op.drop_table('t')\n"), REVIEW) == ["STRING-PK"]
    up = "    op.create_table('t', sa.Column('id', sa.Integer, primary_key=True), sa.Column('ref', postgresql.UUID(), nullable=True))\n"
    assert M(up, "    op.drop_table('t')\n") == [], "a UUID that is not the primary key is allowed"

# ---------- destructive ----------
def test_destructive_operations_need_a_ruling():
    f = M("    op.drop_column('bookings', 'notes')\n    op.drop_table('old_things')\n    op.rename_table('a', 'b')\n"
          "    op.alter_column('users', 'name', new_column_name='full_name')\n", "    op.add_column('bookings', sa.Column('notes', sa.Text))\n")
    assert rules(f) == ["DROP-COLUMN", "DROP-TABLE", "RENAME", "RENAME"] and all(x["severity"] == REVIEW for x in f)
    f = M("    op.execute('ALTER TABLE bookings DROP COLUMN notes')\n    op.execute('ALTER TABLE users RENAME COLUMN name TO full_name')\n"
          "    op.execute('DELETE FROM reviews WHERE rating IS NULL')\n", "    x = 1\n")
    assert rules(f, REVIEW) == ["DATA-DELETE", "DROP-COLUMN", "RENAME"]

def test_type_narrowing_detected_when_existing_type_is_given():
    assert type_change("sa.String(255)", "sa.String(50)") == "narrowing" and type_change("sa.String(50)", "sa.String(255)") == "widening"
    assert type_change("sa.Text()", "sa.String(100)") == "narrowing" and type_change("sa.BigInteger()", "sa.Integer()") == "narrowing"
    assert type_change("sa.Numeric(12, 2)", "sa.Numeric(8, 2)") == "narrowing" and type_change("sa.Numeric(12, 2)", "sa.Numeric(14, 2)") == "widening"
    assert type_change("sa.String(20)", "sa.Boolean()") == "unknown"
    f = M("    op.alter_column('users', 'name', existing_type=sa.String(255), type_=sa.String(50))\n")
    assert rules(f, REVIEW) == ["TYPE-CHANGE"] and "NARROWS" in f[0]["message"]
    f = M("    op.alter_column('users', 'name', existing_type=sa.String(50), type_=sa.String(255))\n")
    assert rules(f) == ["TYPE-CHANGE"] and f[0]["severity"] == NOTE
    f = M("    op.alter_column('users', 'name', type_=sa.Text())\n")
    assert rules(f, REVIEW) == ["TYPE-CHANGE"], "unknown direction must be ruled on"
    f = M("    op.alter_column('bookings', 'booking_fee', existing_type=sa.Numeric(12, 2), type_=sa.Float())\n")
    assert "DB-001-FLOAT-MONEY" in rules(f, BLOCKING), "changing a money column TO float is a rule violation, not just a type change"
    assert rules(M("    op.alter_column('users', 'email', nullable=False)\n")) == ["SET-NOT-NULL"]

def test_downgrade_must_undo_upgrade():
    up = "    op.create_table('t', sa.Column('id', sa.Integer, primary_key=True))\n    op.add_column('users', sa.Column('a', sa.Integer))\n"
    f = M(up, "    op.drop_column('users', 'a')\n")
    assert rules(f) == ["DOWNGRADE-INCOMPLETE"] and "table t" in f[0]["message"] and "users.a" not in f[0]["message"]
    f = M(up, "    op.drop_table('t')\n")
    assert rules(f) == ["DOWNGRADE-INCOMPLETE"] and "users.a" in f[0]["message"]
    assert M(up, "    op.drop_column('users', 'a')\n    op.execute('DROP TABLE t')\n") == []

# ---------- populated tables ----------
def test_not_null_column_on_existing_table_needs_server_default():
    f = M("    op.add_column('bookings', sa.Column('source', sa.String(20), nullable=False))\n", "    op.drop_column('bookings', 'source')\n")
    assert rules(f, BLOCKING) == ["ADD-NOT-NULL-NO-DEFAULT"] and f[0]["line"] == 7
    ok = "    op.add_column('bookings', sa.Column('source', sa.String(20), nullable=False, server_default='app'))\n"
    assert M(ok, "    op.drop_column('bookings', 'source')\n") == []
    f = M("    op.add_column('bookings', sa.Column('source', sa.String(20), nullable=False, default='app'))\n", "    op.drop_column('bookings', 'source')\n")
    assert rules(f, BLOCKING) == ["ADD-NOT-NULL-NO-DEFAULT"], "a Python-side default does not fill existing rows"
    new = ("    op.create_table('t', sa.Column('id', sa.Integer, primary_key=True))\n"
           "    op.add_column('t', sa.Column('source', sa.String(20), nullable=False))\n")
    assert M(new, "    op.drop_table('t')\n") == [], "a table created in the same migration is empty"
    f = M("    op.execute('ALTER TABLE bookings ADD COLUMN source VARCHAR(20) NOT NULL')\n", "    op.drop_column('bookings', 'source')\n")
    assert rules(f, BLOCKING) == ["ADD-NOT-NULL-NO-DEFAULT"]
    batch = "    with op.batch_alter_table('bookings') as b:\n        b.add_column(sa.Column('source', sa.String(20), nullable=False))\n"
    assert rules(M(batch, "    op.drop_column('bookings', 'source')\n"), BLOCKING) == ["ADD-NOT-NULL-NO-DEFAULT"]

def test_index_and_unique_on_existing_table_are_notes():
    f = M("    op.create_index('ix_b_s', 'bookings', ['status'])\n", "    op.drop_index('ix_b_s')\n")
    assert rules(f) == ["INDEX-NOT-CONCURRENT"] and f[0]["severity"] == NOTE and "hot" in f[0]["message"]
    assert M("    op.create_index('ix_b_s', 'bookings', ['status'], postgresql_concurrently=True)\n", "    op.drop_index('ix_b_s')\n") == []
    f = M("    op.create_unique_constraint('uq_v_reg', 'vehicles', ['registration_number'])\n", "    op.drop_constraint('uq_v_reg', 'vehicles')\n")
    assert rules(f) == ["UNIQUE-NO-DATA-CHECK"] and "no data check" in f[0]["message"]
    f = M("    op.execute('DELETE FROM dupes_tmp')\n    op.create_unique_constraint('uq_v_reg', 'vehicles', ['registration_number'])\n", "    op.drop_constraint('uq_v_reg', 'vehicles')\n")
    assert "no data check" not in [x for x in f if x["rule"] == "UNIQUE-NO-DATA-CHECK"][0]["message"]
    new = "    op.create_table('t', sa.Column('id', sa.Integer, primary_key=True))\n    op.create_index('ix_t', 't', ['id'], unique=True)\n"
    assert M(new, "    op.drop_table('t')\n") == [], "indexes on a table created in the same migration lock nothing"
    f = M("    op.execute('CREATE INDEX ix_b ON bookings(status)')\n", "    op.drop_index('ix_b')\n")
    assert rules(f) == ["INDEX-NOT-CONCURRENT"]

# ---------- forbidden ----------
def test_append_only_tables():
    up = "    op.create_foreign_key('fk_h', 'booking_status_history', 'bookings', ['booking_id'], ['id'], ondelete='CASCADE')\n"
    assert rules(M(up), BLOCKING) == ["DB-007-HISTORY-CASCADE"]
    up = "    op.add_column('admin_logs', sa.Column('booking_id', sa.Integer, sa.ForeignKey('bookings.id', ondelete='CASCADE'), nullable=True))\n"
    assert rules(M(up, "    op.drop_column('admin_logs', 'booking_id')\n"), BLOCKING) == ["DB-008-ADMIN-LOG-CASCADE"]
    up = "    op.add_column('notifications', sa.Column('booking_id', sa.Integer, sa.ForeignKey('bookings.id', ondelete='CASCADE'), nullable=True))\n"
    assert M(up, "    op.drop_column('notifications', 'booking_id')\n") == [], "cascades on other tables are allowed"
    assert rules(M("    op.execute(\"UPDATE booking_status_history SET note = '' WHERE note IS NULL\")\n"), BLOCKING) == ["DB-007-HISTORY-MUTATION"]
    assert rules(M("    op.execute(sa.text('DELETE FROM booking_status_history WHERE booking_id = 1'))\n"), BLOCKING) == ["DB-007-HISTORY-MUTATION"]
    assert rules(M("    conn = op.get_bind()\n    conn.execute(sa.text('TRUNCATE admin_logs'))\n"), BLOCKING) == ["DB-008-ADMIN-LOG-MUTATION"]
    f = M("    op.add_column('users', sa.Column('a', sa.Integer))\n", "    op.execute('DELETE FROM booking_status_history')\n    op.drop_column('users', 'a')\n")
    assert rules(f, BLOCKING) == ["DB-007-HISTORY-MUTATION"], "also forbidden in downgrade()"
    assert rules(M("    op.drop_table('admin_logs')\n"), BLOCKING) == ["PROTECTED-TABLE-DROP"]
    assert rules(M("    op.execute('UPDATE bookings SET source = 1')\n")) == ["DATA-UPDATE"]

MODEL = '''
from sqlalchemy import Float, Integer, Numeric, String, DateTime, ForeignKey
class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kyc_status: Mapped[Optional[str]] = mapped_column(String(20), nullable=True%s)
class Booking(Base):
    __tablename__ = "bookings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    booking_fee: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    status_history: Mapped[list["BookingStatusHistory"]] = relationship(back_populates="booking"%s)
'''

def test_model_rules():
    assert check_model("m.py", MODEL % ("", "")) == []
    f = check_model("m.py", MODEL % (', default="pending"', ""))
    assert rules(f, BLOCKING) == ["KYC-STATUS-DEFAULT"] and f[0]["line"] == 6
    assert rules(check_model("m.py", MODEL % (', server_default="pending"', "")), REVIEW) == ["KYC-STATUS-DEFAULT"]
    f = check_model("m.py", MODEL % ("", ', cascade="all, delete-orphan"'))
    assert rules(f, BLOCKING) == ["DB-007-HISTORY-CASCADE"] and f[0]["line"] == 11
    bad = ('class H(Base):\n    __tablename__ = "booking_status_history"\n'
           '    booking_id: Mapped[int] = mapped_column(Integer, ForeignKey("bookings.id", ondelete="CASCADE"))\n'
           '    tip_amount: Mapped[float] = mapped_column(Float)\n    seen_at: Mapped[datetime] = mapped_column(DateTime)\n'
           '    net_amount: Mapped[float] = mapped_column(Numeric(12, 2))\n')
    f = check_model("m.py", bad)
    assert rules(f, BLOCKING) == ["DB-001-FLOAT-MONEY", "DB-007-HISTORY-CASCADE", "DB-TIMESTAMP-NAIVE"]
    assert rules(f, REVIEW) == ["DB-001-FLOAT-MONEY"], "Mapped[float] on a Numeric money column"
    t = parse_models("m.py", 'class A(Base):\n    __tablename__ = "a"\n    meta_: Mapped[dict] = mapped_column("metadata", JSONB)\n')
    assert list(t["a"]["columns"]) == ["metadata"], "explicit column name wins over the attribute name"

# ---------- chain ----------
def rev(r, d, path=None):
    return parse_migration(path or f"v/{r}.py", f'revision = "{r}"\ndown_revision = {d!r}\ndef upgrade(): pass\ndef downgrade(): pass\n')

def test_chain_must_be_linear_with_one_head():
    linear = [rev("001", None), rev("002", "001"), rev("003", "002")]
    assert check_chain(linear) == [] and single_head(linear) == "003"
    assert [r["revision"] for r in chain_order(list(reversed(linear)))] == ["001", "002", "003"]
    two = linear + [rev("003b", "002")]
    f = check_chain(two, changed=["v/003b.py"])
    assert rules(f, BLOCKING) == ["CHAIN-MULTIPLE-HEADS"] and f[0]["file"] == "v/003b.py" and f[0]["line"] == 2 and single_head(two) is None
    f = check_chain(linear + [rev("005", "004")], changed=["v/005.py"])
    assert "CHAIN-BROKEN" in rules(f, BLOCKING) and any(x["file"] == "v/005.py" for x in f)
    f = check_chain(linear + [rev("003", "002", "v/003_other.py")], changed=["v/003_other.py"])
    assert "CHAIN-DUPLICATE" in rules(f, BLOCKING)
    merged = two + [parse_migration("v/004.py", 'revision = "004"\ndown_revision = ("003", "003b")\n')]
    assert rules(check_chain(merged)) == ["CHAIN-MERGE"] and check_chain(merged)[0]["severity"] == NOTE
    assert "CHAIN-BROKEN" in rules(check_chain(linear + [rev("900", None)])), "two roots"
    assert rules(check_chain([rev("a", "b"), rev("b", "a")])) == ["CHAIN-NO-ROOT"]
    ann = parse_migration("v/1.py", 'revision: str = "001"\ndown_revision: Union[str, None] = None\n')
    assert ann["revision"] == "001" and ann["down"] is None and ann["has_down"], "annotated assignments (001_initial_schema style)"

# ---------- drift ----------
BASE_M = 'class V(Base):\n    __tablename__ = "vehicles"\n    id: Mapped[int] = mapped_column(Integer, primary_key=True)\n    make: Mapped[str] = mapped_column(String(50))\n'
HEAD_M = BASE_M + '    colour: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)\n'
M1 = 'revision = "001"\ndown_revision = None\ndef upgrade():\n    op.create_table("vehicles", sa.Column("id", sa.Integer, primary_key=True), sa.Column("make", sa.String(50)))\ndef downgrade():\n    op.drop_table("vehicles")\n'
M2 = 'revision = "002"\ndown_revision = "001"\ndef upgrade():\n    op.add_column("vehicles", sa.Column("colour", sa.String(30), nullable=True))\ndef downgrade():\n    op.drop_column("vehicles", "colour")\n'

def drift(base_model, head_model, migs, changed):
    src = {f"v/{i}.py": s for i, s in enumerate(migs, 1)}
    revs = [parse_migration(p, s) for p, s in src.items()]
    return check_drift(parse_models("app/models/v.py", base_model), parse_models("app/models/v.py", head_model), {"app/models/v.py"},
                       replay(chain_order(revs), src), [(p, src[p]) for p in changed])

def test_replay_builds_the_schema():
    src = {"v/1.py": M1, "v/2.py": M2, "v/3.py": 'revision = "003"\ndown_revision = "002"\ndef upgrade():\n    op.drop_column("vehicles", "make")\n    op.execute("ALTER TABLE vehicles ADD COLUMN vin VARCHAR(17)")\n'}
    assert replay(chain_order([parse_migration(p, s) for p, s in src.items()]), src) == {"vehicles": {"id", "colour", "vin"}}

def test_model_and_migration_must_change_together():
    assert drift(BASE_M, HEAD_M, [M1, M2], ["v/2.py"]) == [], "column in model + migration → no drift"
    f = drift(BASE_M, HEAD_M, [M1], [])
    assert rules(f, BLOCKING) == ["DRIFT-MODEL-NO-MIGRATION"] and f[0]["file"] == "app/models/v.py" and f[0]["line"] == 5
    f = drift(BASE_M, BASE_M, [M1, M2], ["v/2.py"])
    assert rules(f, REVIEW) == ["DRIFT-MIGRATION-NO-MODEL"] and f[0]["file"] == "v/2.py"
    drop = 'revision = "003"\ndown_revision = "002"\ndef upgrade():\n    op.drop_column("vehicles", "make")\ndef downgrade():\n    op.add_column("vehicles", sa.Column("make", sa.String(50)))\n'
    f = drift(HEAD_M, HEAD_M, [M1, M2, drop], ["v/3.py"])
    assert rules(f, BLOCKING) == ["DRIFT-DROPPED-STILL-IN-MODEL"] and "app/models/v.py:4" in f[0]["message"]
    f = drift(HEAD_M, BASE_M, [M1, M2], [])
    assert rules(f) == ["DRIFT-MODEL-COLUMN-REMOVED"] and f[0]["severity"] == NOTE
    new_model = HEAD_M + 'class W(Base):\n    __tablename__ = "widgets"\n    id: Mapped[int] = mapped_column(Integer, primary_key=True)\n'
    f = drift(HEAD_M, new_model, [M1, M2], [])
    assert rules(f, BLOCKING) == ["DRIFT-MODEL-NO-MIGRATION"] and "new table widgets" in f[0]["message"]
    assert drift(BASE_M, BASE_M, [M1], []) == [], "an old model that was not touched is never re-litigated"

# ---------- selection ----------
def test_only_what_the_change_adds_is_reported():
    f = M("    op.add_column('bookings', sa.Column('tip_amount', sa.Float()))\n    op.drop_column('bookings', 'notes')\n", "    pass\n")
    assert len(keep(f, {"m.py": "A"}, {})) == 3, "new file: everything"
    k = keep(f, {"m.py": "M"}, {"m.py": {8}})
    assert rules(k) == ["DROP-COLUMN", "MIG-EMPTY-DOWNGRADE"], "modified file: added lines + file-level findings only"
    assert keep(f, {}, {}) == [], "untouched files are never reported"
    multi = M("    op.add_column(\n        'bookings',\n        sa.Column('tip_amount', sa.Float()),\n    )\n", "    op.drop_column('bookings', 'tip_amount')\n")
    assert rules(keep(multi, {"m.py": "M"}, {"m.py": {9}})) == ["DB-001-FLOAT-MONEY"], "a change inside a multi-line call counts"
    n = number(f + f)
    assert [x["id"] for x in n] == ["D1", "D2", "D3"] and [x["severity"] for x in n] == [BLOCKING, BLOCKING, REVIEW], "deduplicated, BLOCKING first"

# ---------- end to end on a real git repository ----------
def sh(cwd, *a):
    return subprocess.run(a, cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()

def test_analyse_on_a_git_repo():
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(f"{d}/web_torque/migrations/versions"); os.makedirs(f"{d}/web_torque/app/models"); os.makedirs(f"{d}/web_torque/frontend")
        w = lambda p, s: open(f"{d}/web_torque/{p}", "w").write(s)
        sh(d, "git", "init", "-q"); sh(d, "git", "config", "user.email", "t@t"); sh(d, "git", "config", "user.name", "t")
        w("migrations/versions/001_a.py", M1); w("app/models/v.py", BASE_M); w("frontend/a.ts", "1")
        sh(d, "git", "add", "-A"); sh(d, "git", "commit", "-qm", "base"); base = sh(d, "git", "rev-parse", "HEAD")
        w("frontend/a.ts", "2"); sh(d, "git", "commit", "-qam", "fe")
        r = analyse(d, base, "HEAD")
        assert r["status"] == "none" and r["findings"] == [], "a frontend-only change is not a database change"
        w("migrations/versions/002_b.py", M2); w("app/models/v.py", HEAD_M); sh(d, "git", "add", "-A"); sh(d, "git", "commit", "-qm", "good")
        r = analyse(d, base, "HEAD")
        assert r["status"] == "db-changes" and r["findings"] == [] and r["base_head"] == "001" and r["head"] == "002" and r["new_revisions"] == 1, r
        bad = M2.replace('sa.String(30), nullable=True', 'sa.Float(), nullable=False').replace('"colour"', '"paint_cost"').replace('op.drop_column("vehicles", "paint_cost")', "pass")
        w("migrations/versions/002_b.py", bad); w("migrations/versions/003_c.py", M2.replace('"002"', '"003"').replace("colour", "trim"))
        sh(d, "git", "add", "-A"); sh(d, "git", "commit", "-qm", "bad")
        r = analyse(d, base, "HEAD", roundtrip="ROUNDTRIP: FAIL — downgrade: boom")
        got = rules(r["findings"], BLOCKING)
        assert got == ["ADD-NOT-NULL-NO-DEFAULT", "CHAIN-MULTIPLE-HEADS", "CHAIN-MULTIPLE-HEADS", "DB-001-FLOAT-MONEY", "DRIFT-MODEL-NO-MIGRATION",
                       "MIG-EMPTY-DOWNGRADE", "ROUNDTRIP-FAIL"], got
        assert r["head"] is None and all(f["file"].startswith("web_torque/") and f["line"] >= 1 for f in r["findings"])
        md = to_markdown(r)
        assert "| D1 | BLOCKING |" in md and "ROUNDTRIP: FAIL" in md
        # editing a migration that is already on the base branch
        base2 = sh(d, "git", "rev-parse", "HEAD")
        w("migrations/versions/001_a.py", M1.replace('sa.String(50)', 'sa.String(60)')); sh(d, "git", "commit", "-qam", "edit")
        r = analyse(d, base2, "HEAD")
        assert rules(r["findings"]) == ["MIG-EDITED-MERGED"], "pre-existing chain problems and old lines are not re-reported: " + str(rules(r["findings"]))


if __name__ == "__main__":
    tests = [(k, v) for k, v in list(globals().items()) if k.startswith("test_")]
    for name, fn in tests:
        fn(); print(f"ok  {name}")
    print(f"\n{len(tests)} passed")
