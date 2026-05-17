# MOD-029 — Knowledge Ingestion Gate — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Gate scraped external content before it can be used as a chatbot source — items enter `pending`, a classifier proposes a claim type + trust tier, an expert approves or rejects, and only approved items are query-visible.

**Architecture:** Per SPECS §19.7 and ARCH-028. Three new tables: `knowledge_sources` (the source registry), `knowledge_items` (trust-tagged content with an `ingestion_status` lifecycle: `pending → approved | rejected`), and `expert_curation_log` (append-only audit of expert actions). A `knowledge_classifier` proposes a `claim_type`, a `trust_tier`, and marketing `flags` for each item — keyword rules with an injected LLM seam (no LLM SDK dependency). New expert endpoints under the `/expert` namespace (from #13): `GET /expert/curation/queue`, `POST /expert/curation/{id}/approve`, `POST /expert/curation/{id}/reject`. Every expert curation action writes an `expert_curation_log` row before the mutation (BR-EXP-002, log-before-act). A `knowledge_repo` provides the `approved`-only query path so downstream chatbot retrieval can never see a non-approved item.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy async, Alembic, pytest.

**Covers:** GitHub issue #14 (MOD-029: Knowledge ingestion gate). Blocked-by #13 — merged.

**Scope note:** The gate only. The `knowledge_items.embedding` vector column (SPECS lists it) is **deferred** — embeddings are populated by RAG indexing, which is wired when the v1.2 chatbot reads `knowledge_items` (issue #19); that issue adds the column when it is actually needed. `maintenance_rules` and provider-observation endpoints are separate MOD-029 issues. The actual chatbot integration that *reads* approved items is #19 — this issue delivers the `approved`-only query path it will use.

---

### Task 1: The knowledge tables — models + migration

**Files:**
- Create: `web_torque/app/models/knowledge.py`
- Modify: `web_torque/app/models/__init__.py`
- Create: `web_torque/migrations/versions/011_mod029_knowledge_gate.py`

- [ ] **Step 1: Create the models**

Create `web_torque/app/models/knowledge.py`:

```python
"""Knowledge curation models — MOD-029 (SPECS §19.7, ARCH-028).

KnowledgeSource: registry of where chatbot content comes from.
KnowledgeItem:   trust-tagged content gated by ingestion_status.
ExpertCurationLog: append-only audit of expert curation actions.
"""
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class KnowledgeSource(Base):
    """A registered source of chatbot knowledge (SPECS §19.7)."""

    __tablename__ = "knowledge_sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    source_type: Mapped[str] = mapped_column(String(30), nullable=False)
    trust_tier: Mapped[str] = mapped_column(String(20), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "source_type IN ('manufacturer','owner_community','torqe_data','editorial')",
            name="ck_knowledge_sources_type",
        ),
        CheckConstraint(
            "trust_tier IN ('gold','high','baseline','low')",
            name="ck_knowledge_sources_tier",
        ),
    )


class KnowledgeItem(Base):
    """Trust-tagged chatbot content, gated by ingestion_status (ARCH-028).

    Query-visible only when ingestion_status = 'approved' (BR-EXP-003).
    """

    __tablename__ = "knowledge_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("knowledge_sources.id", ondelete="CASCADE"), nullable=False
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    claim_type: Mapped[str] = mapped_column(String(20), nullable=False)
    trust_tier: Mapped[str] = mapped_column(String(20), nullable=False)
    # vehicle scope — NULL = applies generally
    make: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    model: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    year: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    ingestion_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="pending"
    )
    classifier_flags: Mapped[list[Any]] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb"), nullable=False
    )
    approved_by: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[Optional[datetime]] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "claim_type IN ('spec','reliability','cost','subjective','marketing')",
            name="ck_knowledge_items_claim_type",
        ),
        CheckConstraint(
            "trust_tier IN ('gold','high','baseline','low')",
            name="ck_knowledge_items_tier",
        ),
        CheckConstraint(
            "ingestion_status IN ('pending','approved','rejected')",
            name="ck_knowledge_items_status",
        ),
        Index("idx_knowledge_items_status", "ingestion_status"),
        Index("idx_knowledge_items_scope", "make", "model", "year"),
    )


class ExpertCurationLog(Base):
    """Append-only audit of expert curation actions (SPECS §19.7, BR-EXP-002)."""

    __tablename__ = "expert_curation_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    expert_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(30), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(30), nullable=False)
    entity_id: Mapped[int] = mapped_column(Integer, nullable=False)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "action IN ('rule_create','rule_edit','rule_retire',"
            "'knowledge_approve','knowledge_reject')",
            name="ck_expert_curation_log_action",
        ),
        Index("idx_expert_curation_log_expert", "expert_id"),
    )
```

- [ ] **Step 2: Register the models**

In `web_torque/app/models/__init__.py`, in the v1.2 section, add:

```python
from app.models.knowledge import (  # noqa: F401
    KnowledgeSource,
    KnowledgeItem,
    ExpertCurationLog,
)
```

- [ ] **Step 3: Create the migration**

Create `web_torque/migrations/versions/011_mod029_knowledge_gate.py`:

```python
"""011 — MOD-029 knowledge ingestion gate tables (SPECS §19.7, ARCH-028).

knowledge_sources, knowledge_items, expert_curation_log.

Revision ID: 011
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP

revision = "011"
down_revision = "010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "knowledge_sources",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("source_type", sa.String(30), nullable=False),
        sa.Column("trust_tier", sa.String(20), nullable=False),
        sa.Column(
            "created_at", TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"), nullable=False,
        ),
        sa.CheckConstraint(
            "source_type IN ('manufacturer','owner_community','torqe_data','editorial')",
            name="ck_knowledge_sources_type",
        ),
        sa.CheckConstraint(
            "trust_tier IN ('gold','high','baseline','low')",
            name="ck_knowledge_sources_tier",
        ),
    )

    op.create_table(
        "knowledge_items",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "source_id", sa.Integer,
            sa.ForeignKey("knowledge_sources.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("claim_type", sa.String(20), nullable=False),
        sa.Column("trust_tier", sa.String(20), nullable=False),
        sa.Column("make", sa.String(100), nullable=True),
        sa.Column("model", sa.String(100), nullable=True),
        sa.Column("year", sa.Integer, nullable=True),
        sa.Column(
            "ingestion_status", sa.String(20),
            server_default="pending", nullable=False,
        ),
        sa.Column(
            "classifier_flags", JSONB,
            server_default=sa.text("'[]'::jsonb"), nullable=False,
        ),
        sa.Column(
            "approved_by", sa.Integer,
            sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
        ),
        sa.Column("approved_at", TIMESTAMP(timezone=True), nullable=True),
        sa.Column(
            "created_at", TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"), nullable=False,
        ),
        sa.CheckConstraint(
            "claim_type IN ('spec','reliability','cost','subjective','marketing')",
            name="ck_knowledge_items_claim_type",
        ),
        sa.CheckConstraint(
            "trust_tier IN ('gold','high','baseline','low')",
            name="ck_knowledge_items_tier",
        ),
        sa.CheckConstraint(
            "ingestion_status IN ('pending','approved','rejected')",
            name="ck_knowledge_items_status",
        ),
    )
    op.create_index("idx_knowledge_items_status", "knowledge_items", ["ingestion_status"])
    op.create_index(
        "idx_knowledge_items_scope", "knowledge_items", ["make", "model", "year"]
    )

    op.create_table(
        "expert_curation_log",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "expert_id", sa.Integer,
            sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
        ),
        sa.Column("action", sa.String(30), nullable=False),
        sa.Column("entity_type", sa.String(30), nullable=False),
        sa.Column("entity_id", sa.Integer, nullable=False),
        sa.Column("note", sa.Text, nullable=True),
        sa.Column(
            "created_at", TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"), nullable=False,
        ),
        sa.CheckConstraint(
            "action IN ('rule_create','rule_edit','rule_retire',"
            "'knowledge_approve','knowledge_reject')",
            name="ck_expert_curation_log_action",
        ),
    )
    op.create_index(
        "idx_expert_curation_log_expert", "expert_curation_log", ["expert_id"]
    )


def downgrade() -> None:
    op.drop_table("expert_curation_log")
    op.drop_table("knowledge_items")
    op.drop_table("knowledge_sources")
```

- [ ] **Step 4: Verify**

Run:
```
cd web_torque && python3 -c "from app.models import KnowledgeItem, KnowledgeSource, ExpertCurationLog; print('models OK')"
cd web_torque && python3 -c "import ast; ast.parse(open('migrations/versions/011_mod029_knowledge_gate.py').read()); print('migration OK')"
cd web_torque && python3 -m pytest -q
```
Expected: `models OK`, `migration OK`, full suite green (116, unchanged).

- [ ] **Step 5: Commit**

```bash
cd web_torque && git add app/models/knowledge.py app/models/__init__.py migrations/versions/011_mod029_knowledge_gate.py
git commit -m "feat: add knowledge ingestion gate tables (MOD-029)"
```

---

### Task 2: The classifier + `knowledge_repo`

**Files:**
- Create: `web_torque/app/services/knowledge_classifier.py`
- Create: `web_torque/app/repositories/knowledge_repo.py`
- Create: `web_torque/tests/test_knowledge_classifier.py`

- [ ] **Step 1: Write the failing classifier tests**

Create `web_torque/tests/test_knowledge_classifier.py`:

```python
"""Tests for the knowledge pre-classifier (MOD-029, ARCH-028)."""
from app.services import knowledge_classifier as kc


async def test_classify_flags_marketing_language():
    proposal = await kc.classify(
        "Buy now! The best deal ever — limited time offer, sponsored content."
    )
    assert proposal.claim_type == "marketing"
    assert proposal.trust_tier == "low"
    assert "marketing_language" in proposal.flags


async def test_classify_defaults_neutral_content_to_baseline():
    proposal = await kc.classify(
        "The recommended engine oil change interval is every 10,000 km."
    )
    assert proposal.claim_type != "marketing"
    assert proposal.trust_tier == "baseline"
    assert proposal.flags == []


async def test_classify_uses_an_injected_llm_proposal_when_provided():
    async def fake_llm(content: str) -> dict:
        return {"claim_type": "spec", "trust_tier": "high", "flags": []}

    proposal = await kc.classify("Torque spec: 110 Nm.", llm_classify=fake_llm)
    assert proposal.claim_type == "spec"
    assert proposal.trust_tier == "high"


async def test_classify_falls_back_to_rules_when_llm_fails():
    async def broken_llm(content: str) -> dict:
        raise RuntimeError("model unreachable")

    proposal = await kc.classify("Neutral factual content.", llm_classify=broken_llm)
    # rule-based fallback still produces a valid proposal — never raises
    assert proposal.claim_type in (
        "spec", "reliability", "cost", "subjective", "marketing"
    )
    assert proposal.trust_tier in ("gold", "high", "baseline", "low")
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd web_torque && python3 -m pytest tests/test_knowledge_classifier.py -v`
Expected: FAIL — `ModuleNotFoundError`.

- [ ] **Step 3: Create `web_torque/app/services/knowledge_classifier.py`**

```python
"""Knowledge pre-classifier (MOD-029, ARCH-028).

Proposes a claim_type, a trust_tier and marketing flags for a scraped item.
Keyword rules first; an injected LLM classifier may override. Never raises —
a classifier failure falls back to the rule proposal so the ingestion gate
always has something for the expert to review.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Awaitable, Callable

_CLAIM_TYPES = ("spec", "reliability", "cost", "subjective", "marketing")
_TRUST_TIERS = ("gold", "high", "baseline", "low")

# phrases that signal marketing / sponsored copy
_MARKETING_MARKERS = (
    "buy now", "best deal", "limited time", "limited offer", "sponsored",
    "act now", "don't miss", "exclusive offer", "% off", "lowest price",
    "best ever", "number one", "★",
)


@dataclass
class ClassifierProposal:
    """A proposed classification for a knowledge item."""

    claim_type: str
    trust_tier: str
    flags: list[str] = field(default_factory=list)


def _classify_by_rules(content: str) -> ClassifierProposal:
    """Keyword-rule proposal. Marketing copy is flagged and tiered low."""
    lowered = content.lower()
    if any(marker in lowered for marker in _MARKETING_MARKERS):
        return ClassifierProposal(
            claim_type="marketing", trust_tier="low", flags=["marketing_language"]
        )
    # neutral default — an expert sets the real tier
    return ClassifierProposal(claim_type="subjective", trust_tier="baseline", flags=[])


async def classify(
    content: str,
    *,
    llm_classify: Callable[[str], Awaitable[dict]] | None = None,
) -> ClassifierProposal:
    """Classify a knowledge item. Rules first; an injected LLM may override.

    `llm_classify` is expected to run on the cheap model tier
    (model_router.resolve("cheap")). If it raises or returns an invalid
    proposal, the rule-based proposal stands. This function never raises.
    """
    rule_proposal = _classify_by_rules(content)

    if llm_classify is None:
        return rule_proposal

    try:
        guess = await llm_classify(content)
    except Exception:
        return rule_proposal

    claim_type = guess.get("claim_type")
    trust_tier = guess.get("trust_tier")
    if claim_type in _CLAIM_TYPES and trust_tier in _TRUST_TIERS:
        flags = guess.get("flags") or []
        return ClassifierProposal(
            claim_type=claim_type, trust_tier=trust_tier, flags=list(flags)
        )
    return rule_proposal
```

- [ ] **Step 4: Create `web_torque/app/repositories/knowledge_repo.py`**

```python
"""Knowledge curation repository — MOD-029 (ARCH-004, ARCH-028)."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.knowledge import ExpertCurationLog, KnowledgeItem


async def add_pending_item(
    db: AsyncSession,
    *,
    source_id: int,
    content: str,
    claim_type: str,
    trust_tier: str,
    classifier_flags: list,
    make: str | None = None,
    model: str | None = None,
    year: int | None = None,
) -> KnowledgeItem:
    """Ingest a scraped item as `pending` with its classifier proposals."""
    item = KnowledgeItem(
        source_id=source_id,
        content=content,
        claim_type=claim_type,
        trust_tier=trust_tier,
        classifier_flags=classifier_flags,
        make=make,
        model=model,
        year=year,
        ingestion_status="pending",
    )
    db.add(item)
    await db.flush()
    return item


async def get_item(db: AsyncSession, item_id: int) -> KnowledgeItem | None:
    return await db.get(KnowledgeItem, item_id)


async def list_pending(db: AsyncSession) -> list[KnowledgeItem]:
    """The expert curation queue — items awaiting review, oldest first."""
    result = await db.execute(
        select(KnowledgeItem)
        .where(KnowledgeItem.ingestion_status == "pending")
        .order_by(KnowledgeItem.created_at.asc())
    )
    return list(result.scalars().all())


async def list_query_visible(db: AsyncSession) -> list[KnowledgeItem]:
    """Items usable as chatbot sources — ONLY approved ones (BR-EXP-003)."""
    result = await db.execute(
        select(KnowledgeItem).where(KnowledgeItem.ingestion_status == "approved")
    )
    return list(result.scalars().all())


def log_curation_action(
    db: AsyncSession,
    *,
    expert_id: int,
    action: str,
    entity_id: int,
    note: str | None = None,
) -> None:
    """Append an expert_curation_log row (BR-EXP-002 — call BEFORE the action)."""
    db.add(
        ExpertCurationLog(
            expert_id=expert_id,
            action=action,
            entity_type="knowledge_item",
            entity_id=entity_id,
            note=note,
        )
    )


def mark_approved(
    item: KnowledgeItem,
    *,
    expert_id: int,
    claim_type: str | None,
    trust_tier: str | None,
) -> None:
    """Approve an item, optionally correcting its claim type / trust tier."""
    if claim_type is not None:
        item.claim_type = claim_type
    if trust_tier is not None:
        item.trust_tier = trust_tier
    item.ingestion_status = "approved"
    item.approved_by = expert_id
    item.approved_at = datetime.now(timezone.utc)


def mark_rejected(item: KnowledgeItem) -> None:
    """Reject an item — it stays out of every query-visible result."""
    item.ingestion_status = "rejected"
```

- [ ] **Step 5: Run the classifier tests to verify they pass**

Run: `cd web_torque && python3 -m pytest tests/test_knowledge_classifier.py -v`
Expected: PASS — all 4 tests green.

- [ ] **Step 6: Commit**

```bash
cd web_torque && git add app/services/knowledge_classifier.py app/repositories/knowledge_repo.py tests/test_knowledge_classifier.py
git commit -m "feat: add knowledge pre-classifier + curation repository (MOD-029)"
```

---

### Task 3: The expert curation endpoints

**Files:**
- Modify: `web_torque/app/routers/expert.py`
- Create: `web_torque/tests/test_knowledge_gate.py`

- [ ] **Step 1: Add the curation endpoints to `expert.py`**

Add to `web_torque/app/routers/expert.py` (it already has the `/expert/section` stub and imports `require_expert`, `User`, `APIRouter`, `Depends`). Add the new imports and endpoints:

```python
from typing import Literal

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.errors import AppException
from app.repositories import knowledge_repo


class _CurationItem(BaseModel):
    """A pending knowledge item with its classifier proposals."""

    id: int
    source_id: int
    content: str
    claim_type: str
    trust_tier: str
    classifier_flags: list
    ingestion_status: str


class ApproveItemDTO(BaseModel):
    """POST /expert/curation/{id}/approve — optional expert corrections."""

    claim_type: Literal["spec", "reliability", "cost", "subjective", "marketing"] | None = None
    trust_tier: Literal["gold", "high", "baseline", "low"] | None = None
    note: str | None = None


class RejectItemDTO(BaseModel):
    """POST /expert/curation/{id}/reject."""

    note: str | None = None


@router.get("/expert/curation/queue", response_model=list[_CurationItem])
async def curation_queue(
    user: User = Depends(require_expert),
    db: AsyncSession = Depends(get_db),
):
    """GET /expert/curation/queue — pending knowledge items with proposals."""
    items = await knowledge_repo.list_pending(db)
    return [_CurationItem.model_validate(it, from_attributes=True) for it in items]


@router.post("/expert/curation/{item_id}/approve", response_model=_CurationItem)
async def approve_item(
    item_id: int,
    body: ApproveItemDTO,
    user: User = Depends(require_expert),
    db: AsyncSession = Depends(get_db),
):
    """POST /expert/curation/{id}/approve — approve, optionally correcting tags.

    BR-EXP-002: the expert_curation_log row is written BEFORE the mutation.
    AC-EXP-003: approval records approved_by + approved_at + a log row.
    """
    item = await knowledge_repo.get_item(db, item_id)
    if item is None:
        raise AppException(404, "NOT_FOUND", "Knowledge item not found")
    if item.ingestion_status != "pending":
        raise AppException(409, "CONFLICT", f"Item already {item.ingestion_status}")

    # log-before-act (BR-EXP-002)
    knowledge_repo.log_curation_action(
        db, expert_id=user.id, action="knowledge_approve",
        entity_id=item_id, note=body.note,
    )
    knowledge_repo.mark_approved(
        item, expert_id=user.id,
        claim_type=body.claim_type, trust_tier=body.trust_tier,
    )
    await db.commit()
    await db.refresh(item)
    return _CurationItem.model_validate(item, from_attributes=True)


@router.post("/expert/curation/{item_id}/reject", response_model=_CurationItem)
async def reject_item(
    item_id: int,
    body: RejectItemDTO,
    user: User = Depends(require_expert),
    db: AsyncSession = Depends(get_db),
):
    """POST /expert/curation/{id}/reject — reject a pending item."""
    item = await knowledge_repo.get_item(db, item_id)
    if item is None:
        raise AppException(404, "NOT_FOUND", "Knowledge item not found")
    if item.ingestion_status != "pending":
        raise AppException(409, "CONFLICT", f"Item already {item.ingestion_status}")

    knowledge_repo.log_curation_action(
        db, expert_id=user.id, action="knowledge_reject",
        entity_id=item_id, note=body.note,
    )
    knowledge_repo.mark_rejected(item)
    await db.commit()
    await db.refresh(item)
    return _CurationItem.model_validate(item, from_attributes=True)
```

Keep the existing `/expert/section` endpoint. Place the new imports with the existing imports at the top of the file.

- [ ] **Step 2: Write the gate integration tests**

Create `web_torque/tests/test_knowledge_gate.py`:

```python
"""Tests for the MOD-029 knowledge ingestion gate (SPECS §19.7, ARCH-028)."""
from sqlalchemy import select

import pytest_asyncio

from app.dependencies.auth import get_current_user
from app.main import app
from app.models.knowledge import ExpertCurationLog, KnowledgeSource
from app.models.user import User
from app.repositories import knowledge_repo

_QUEUE = "/api/v1/expert/curation/queue"
_APPROVE = "/api/v1/expert/curation/{id}/approve"
_REJECT = "/api/v1/expert/curation/{id}/reject"


@pytest_asyncio.fixture
async def gate(db):
    """An expert user + a knowledge source, with a pending-item helper."""
    from types import SimpleNamespace

    expert = User(
        name="Curator", email="curator@test.com", phone="9300000001",
        password_hash="x", role="expert", status="active",
    )
    db.add(expert)
    await db.flush()
    source = KnowledgeSource(
        name="CarWale", source_type="owner_community", trust_tier="baseline",
    )
    db.add(source)
    await db.flush()

    async def make_pending(content="Oil change every 10,000 km.", **kw):
        return await knowledge_repo.add_pending_item(
            db, source_id=source.id, content=content,
            claim_type=kw.get("claim_type", "subjective"),
            trust_tier=kw.get("trust_tier", "baseline"),
            classifier_flags=kw.get("classifier_flags", []),
        )

    return SimpleNamespace(expert=expert, source=source, make_pending=make_pending)


@pytest_asyncio.fixture
async def as_expert(client, gate):
    app.dependency_overrides[get_current_user] = lambda: gate.expert
    yield client
    app.dependency_overrides.pop(get_current_user, None)


async def test_pending_item_is_not_query_visible(db, gate):
    # AC: scraped content enters pending and is not query-visible
    await gate.make_pending()
    visible = await knowledge_repo.list_query_visible(db)
    assert visible == []


async def test_curation_queue_lists_pending_items(as_expert, gate):
    await gate.make_pending(content="Item one")
    resp = await as_expert.get(_QUEUE)
    assert resp.status_code == 200
    rows = resp.json()
    assert len(rows) == 1
    assert rows[0]["ingestion_status"] == "pending"


async def test_expert_approves_an_item(as_expert, gate, db):
    item = await gate.make_pending()
    resp = await as_expert.post(
        _APPROVE.format(id=item.id),
        json={"claim_type": "spec", "trust_tier": "high"},
    )
    assert resp.status_code == 200
    assert resp.json()["ingestion_status"] == "approved"

    await db.refresh(item)
    assert item.ingestion_status == "approved"
    assert item.approved_by == gate.expert.id
    assert item.approved_at is not None
    assert item.claim_type == "spec"   # expert correction applied
    # AC-EXP-003: a curation log row was written
    logs = (await db.execute(select(ExpertCurationLog))).scalars().all()
    assert len(logs) == 1
    assert logs[0].action == "knowledge_approve"


async def test_approved_item_becomes_query_visible(as_expert, gate, db):
    # AC: only approved items appear in chatbot-visible queries
    item = await gate.make_pending()
    await as_expert.post(_APPROVE.format(id=item.id), json={})
    visible = await knowledge_repo.list_query_visible(db)
    assert [v.id for v in visible] == [item.id]


async def test_expert_rejects_an_item(as_expert, gate, db):
    item = await gate.make_pending()
    resp = await as_expert.post(_REJECT.format(id=item.id), json={"note": "spam"})
    assert resp.status_code == 200
    assert resp.json()["ingestion_status"] == "rejected"

    # a rejected item is never query-visible
    visible = await knowledge_repo.list_query_visible(db)
    assert visible == []
    logs = (await db.execute(select(ExpertCurationLog))).scalars().all()
    assert logs[0].action == "knowledge_reject"


async def test_approving_a_non_pending_item_conflicts(as_expert, gate):
    item = await gate.make_pending()
    first = await as_expert.post(_APPROVE.format(id=item.id), json={})
    assert first.status_code == 200
    second = await as_expert.post(_APPROVE.format(id=item.id), json={})
    assert second.status_code == 409


async def test_non_expert_cannot_reach_the_curation_queue(client, gate):
    customer = User(
        name="Cust", email="gatecust@test.com", phone="9300000002",
        password_hash="x", role="customer", status="active", kyc_status="verified",
    )
    # act as the customer
    app.dependency_overrides[get_current_user] = lambda: customer
    try:
        resp = await client.get(_QUEUE)
    finally:
        app.dependency_overrides.pop(get_current_user, None)
    assert resp.status_code == 403
```

- [ ] **Step 3: Run the tests, then the full suite**

Run:
```
cd web_torque && python3 -m pytest tests/test_knowledge_gate.py tests/test_knowledge_classifier.py -v
cd web_torque && python3 -m pytest -q
```
Expected: the gate + classifier tests pass; full suite green (127 passed: 116 + 4 classifier + 7 gate).

If a test fails, investigate — fix the app, not the test, unless the test setup is genuinely wrong.

- [ ] **Step 4: Commit**

```bash
cd web_torque && git add app/routers/expert.py tests/test_knowledge_gate.py
git commit -m "feat: add expert knowledge-curation endpoints (MOD-029)"
```

---

## Definition of Done

- [ ] `knowledge_sources`, `knowledge_items`, `expert_curation_log` tables exist (models + migration `011`)
- [ ] A scraped item is ingested as `pending` and is excluded from `list_query_visible`
- [ ] The classifier proposes a `claim_type` + `trust_tier` (+ marketing flags) per item
- [ ] An expert can approve (optionally correcting tags) or reject each item via `/expert/curation/*`
- [ ] Every approve/reject writes an `expert_curation_log` row before the mutation (BR-EXP-002)
- [ ] Only `approved` items are query-visible (BR-EXP-003); the approved-only path exists for chatbot retrieval (#19 wires it)
- [ ] `cd web_torque && pytest -q` runs green (full suite)
- [ ] GitHub issue #14 can be closed
