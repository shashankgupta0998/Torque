# MOD-030 — Unified customer_context Store + Assembly Service — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the single per-customer structured-context store and the deterministic assembly service that renders it for AI specialists.

**Architecture:** Per SPECS §19.8 and ARCH-023, every AI agent reads and writes one shared `customer_context` store — distilled, structured facts (not raw transcripts). A new `customer_context` table holds one row per customer: `customer_id` (PK/FK), `facts` (JSONB), `updated_at`. The assembly service `app/ai_platform/context_service.py` is **deterministic code — never an LLM call**: a specialist declares the fact fields it needs, the service reads the row and renders a compact markdown block for exactly those fields. It also exposes `upsert_facts` — the deterministic writer specialists use (e.g. the buddy agent recording an open thread). The LLM transcript-summarizer that *populates* facts from `customer_memory` is a separate scheduled job, out of scope here.

**Tech Stack:** Python 3.12, SQLAlchemy async, Alembic, PostgreSQL (JSONB), pytest.

**Covers:** GitHub issue #7 (MOD-030: Unified customer_context store + context-assembly service). Acceptance: `customer_context` persists structured facts per customer; the assembly service returns a context block via DB queries only (zero LLM calls); a new customer with no history yields a valid minimal block; specialists retrieve context by declaring the fields they need.

**Scope note:** The store + the assembly/upsert service. The orchestrator (#8) and cost guardrails (#9) are separate. The LLM summarizer job is separate.

---

### Task 1: The `customer_context` table — model + migration

**Files:**
- Create: `web_torque/app/models/ai_platform.py`
- Modify: `web_torque/app/models/__init__.py`
- Create: `web_torque/migrations/versions/006_mod030_customer_context.py`

The test harness builds the schema from `Base.metadata` (so the model alone makes the table appear in tests); the Alembic migration creates it in real deployments. Model and migration must define the same columns.

- [ ] **Step 1: Create the `CustomerContext` model**

Create `web_torque/app/models/ai_platform.py`:

```python
"""AI Platform models — MOD-030 (SPECS §19.8).

CustomerContext: the single unified, distilled, agent-facing context per
customer. `facts` is a JSONB blob (vehicles summary, usage, preferences,
recent-interaction summary, open threads). Distinct from customer_memory,
which holds raw per-session summaries.
"""
from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, Integer, func, text
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class CustomerContext(Base):
    """One row per customer — the distilled, agent-facing context (ARCH-023)."""

    __tablename__ = "customer_context"

    customer_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    facts: Mapped[dict[str, Any]] = mapped_column(
        JSONB, server_default=text("'{}'::jsonb"), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
```

- [ ] **Step 2: Register the model in `web_torque/app/models/__init__.py`**

Append, after the v1.1 AI Features block (the `from app.models.chat import ...` line):

```python

# ── v1.2 AI Platform ─────────────────────────────────────────────────
from app.models.ai_platform import CustomerContext  # noqa: F401
```

- [ ] **Step 3: Create the Alembic migration**

Create `web_torque/migrations/versions/006_mod030_customer_context.py`:

```python
"""006 — MOD-030 customer_context table (SPECS §19.8, ARCH-023).

Creates the single unified per-customer distilled-context store.

Revision ID: 006
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP

revision = "006"
down_revision = "005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "customer_context",
        sa.Column(
            "customer_id",
            sa.Integer,
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "facts",
            JSONB,
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_table("customer_context")
```

- [ ] **Step 4: Verify the model imports and the migration parses**

Run both:
```
cd web_torque && python3 -c "from app.models import CustomerContext; print(CustomerContext.__tablename__)"
cd web_torque && python3 -c "import ast; ast.parse(open('migrations/versions/006_mod030_customer_context.py').read()); print('migration OK')"
```
Expected: prints `customer_context` then `migration OK`.

- [ ] **Step 5: Verify the schema builds — run the full suite**

Run: `cd web_torque && python3 -m pytest -q`
Expected: PASS — every test green (63 passed, unchanged). The test harness rebuilds the schema from `Base.metadata`; a clean run confirms the new model has no schema error.

- [ ] **Step 6: Commit**

```bash
cd web_torque && git add app/models/ai_platform.py app/models/__init__.py migrations/versions/006_mod030_customer_context.py
git commit -m "feat: add customer_context table (MOD-030)"
```

---

### Task 2: The context-assembly service

**Files:**
- Create: `web_torque/app/ai_platform/context_service.py`
- Create: `web_torque/tests/test_context_service.py`

`assemble_context` reads a customer's facts and renders a markdown block for the declared fields. `upsert_facts` is the deterministic writer. Both are pure DB-read/write + string work — no LLM call (ARCH-023). TDD: tests first.

- [ ] **Step 1: Write the failing tests**

Create `web_torque/tests/test_context_service.py`:

```python
"""Tests for the deterministic customer-context assembly service.

MOD-030, ARCH-023, SPECS §19.8 — context assembly is deterministic code,
never an LLM call.
"""
from app.ai_platform import context_service
from app.models.ai_platform import CustomerContext
from app.models.user import User


async def _make_customer(db, email="ctxcust@test.com"):
    user = User(
        name="Context Cust", email=email, phone="9550000001",
        password_hash="x", role="customer", status="active", kyc_status="verified",
    )
    db.add(user)
    await db.flush()
    return user


async def test_upsert_facts_creates_a_row_for_a_new_customer(db):
    customer = await _make_customer(db)

    row = await context_service.upsert_facts(
        customer.id, {"preferences": {"contact": "whatsapp"}}, db
    )

    assert isinstance(row, CustomerContext)
    assert row.customer_id == customer.id
    assert row.facts == {"preferences": {"contact": "whatsapp"}}


async def test_upsert_facts_merges_without_dropping_untouched_keys(db):
    customer = await _make_customer(db, email="merge@test.com")

    await context_service.upsert_facts(customer.id, {"vehicles": ["Swift 2021"]}, db)
    await context_service.upsert_facts(
        customer.id, {"open_threads": ["brakes squeak"]}, db
    )

    fetched = await db.get(CustomerContext, customer.id)
    # both keys present; the second upsert did not drop the first
    assert fetched.facts == {
        "vehicles": ["Swift 2021"],
        "open_threads": ["brakes squeak"],
    }


async def test_upsert_facts_overwrites_a_touched_key(db):
    customer = await _make_customer(db, email="overwrite@test.com")

    await context_service.upsert_facts(customer.id, {"vehicles": ["Swift 2021"]}, db)
    await context_service.upsert_facts(
        customer.id, {"vehicles": ["Swift 2021", "i20 2023"]}, db
    )

    fetched = await db.get(CustomerContext, customer.id)
    assert fetched.facts["vehicles"] == ["Swift 2021", "i20 2023"]


async def test_assemble_context_renders_only_declared_fields(db):
    customer = await _make_customer(db, email="declared@test.com")
    await context_service.upsert_facts(
        customer.id,
        {
            "vehicles": ["Swift 2021"],
            "open_threads": ["brakes squeak"],
            "preferences": {"contact": "whatsapp"},
        },
        db,
    )

    # specialist declares it needs only vehicles + open_threads
    block = await context_service.assemble_context(
        customer.id, ["vehicles", "open_threads"], db
    )

    assert "## Customer Context" in block
    assert "Swift 2021" in block
    assert "brakes squeak" in block
    # an undeclared field is not rendered
    assert "whatsapp" not in block


async def test_assemble_context_new_customer_yields_minimal_block(db):
    customer = await _make_customer(db, email="nohistory@test.com")

    block = await context_service.assemble_context(
        customer.id, ["vehicles", "open_threads"], db
    )

    # a customer with no context row still gets a valid, non-empty block
    assert block.startswith("## Customer Context")
    assert "No prior context on file" in block


async def test_assemble_context_skips_a_declared_field_absent_from_facts(db):
    customer = await _make_customer(db, email="absent@test.com")
    await context_service.upsert_facts(customer.id, {"vehicles": ["Swift 2021"]}, db)

    block = await context_service.assemble_context(
        customer.id, ["vehicles", "open_threads"], db
    )

    assert "Swift 2021" in block
    # open_threads was declared but absent from facts — rendered as nothing
    assert "open_threads" not in block
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd web_torque && python3 -m pytest tests/test_context_service.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.ai_platform.context_service'`.

- [ ] **Step 3: Create `web_torque/app/ai_platform/context_service.py`**

```python
"""Deterministic customer-context assembly (MOD-030, ARCH-023, SPECS §19.8).

The single agent-facing view of a customer. `assemble_context` reads the
customer's distilled facts and renders a compact markdown block for exactly
the fields a specialist declares it needs. `upsert_facts` is the deterministic
writer specialists use (e.g. the buddy agent recording an open thread).

Both are pure DB access + string rendering — NEVER an LLM call (ARCH-023).
"""
from __future__ import annotations

from typing import Any, Iterable

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ai_platform import CustomerContext

_EMPTY = (None, "", [], {})


async def upsert_facts(
    customer_id: int,
    facts: dict[str, Any],
    db: AsyncSession,
) -> CustomerContext:
    """Merge `facts` into the customer's context row, creating it if absent.

    Top-level keys in `facts` overwrite existing keys of the same name;
    untouched keys are preserved. Deterministic — no LLM call.
    """
    row = await db.get(CustomerContext, customer_id)
    if row is None:
        row = CustomerContext(customer_id=customer_id, facts=dict(facts))
        db.add(row)
    else:
        merged = dict(row.facts)
        merged.update(facts)
        row.facts = merged
    await db.flush()
    return row


async def assemble_context(
    customer_id: int,
    fields: Iterable[str],
    db: AsyncSession,
) -> str:
    """Render a compact markdown context block for the declared `fields`.

    `fields` is the specialist's manifest — only those fact fields are
    rendered. A customer with no context row, or no declared field present,
    yields a valid minimal block. Pure DB-read + rendering; no LLM call.
    """
    row = await db.get(CustomerContext, customer_id)
    facts: dict[str, Any] = row.facts if row is not None else {}

    lines = ["## Customer Context"]
    rendered_any = False
    for field in fields:
        value = facts.get(field)
        if field in facts and value not in _EMPTY:
            rendered_any = True
            lines.append(f"### {field}")
            lines.append(_render_value(value))
    if not rendered_any:
        lines.append("(No prior context on file.)")
    return "\n".join(lines)


def _render_value(value: Any) -> str:
    """Render a single fact value as compact markdown."""
    if isinstance(value, list):
        return "\n".join(f"- {item}" for item in value)
    if isinstance(value, dict):
        return "\n".join(f"- {k}: {v}" for k, v in value.items())
    return str(value)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd web_torque && python3 -m pytest tests/test_context_service.py -v`
Expected: PASS — all 6 tests green.

If a test fails, fix the module, not the test. Investigate genuinely (e.g. a JSONB default not applying) and report if it is a real bug.

- [ ] **Step 5: Run the full suite**

Run: `cd web_torque && python3 -m pytest -q`
Expected: PASS — every test green (69 passed: 63 prior + 6 new).

- [ ] **Step 6: Commit**

```bash
cd web_torque && git add app/ai_platform/context_service.py tests/test_context_service.py
git commit -m "feat: add deterministic customer-context assembly service (MOD-030)"
```

---

## Definition of Done

- [ ] `customer_context` table exists — `CustomerContext` model + migration `006`, columns matching
- [ ] `context_service.upsert_facts` persists/merges structured facts per customer
- [ ] `context_service.assemble_context` returns a markdown block via DB read only — zero LLM calls (ARCH-023)
- [ ] A new customer with no history yields a valid minimal context block
- [ ] Specialists retrieve context by declaring the fields they need (the `fields` manifest argument)
- [ ] `cd web_torque && pytest -q` runs green (full suite)
- [ ] GitHub issue #7 can be closed
