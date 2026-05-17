# MOD-025 Chatbot Source Citation Plan

> **For agentic workers:** Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Upgrade the vehicle maintenance chatbot to draw from the trust-tiered `knowledge_items` table and cite its sources in every answer — ranking higher-trust sources above lower-trust ones and explicitly flagging marketing-tier claims (ARCH-026).

**Architecture:** A new deterministic citation layer (`app/agent/knowledge_citation.py`) retrieves *approved* knowledge items scoped to the vehicle, scores them by keyword relevance, and ranks them strictly by trust tier (gold > high > baseline > low). The ranked citations are (a) injected into the LLM context so the assistant cites them and never asserts marketing as fact, and (b) returned verbatim on the API response as a structured `citations` array — so the marketing label is enforced by deterministic code, not left to the LLM.

**Tech Stack:** Python 3.12, SQLAlchemy 2.x async, FastAPI, Pydantic v2, pytest-asyncio.

---

### Task 1: Knowledge-item retrieval query

**Files:**
- Modify: `app/repositories/knowledge_repo.py`

- [ ] **Step 1:** Add `list_relevant_approved(db, *, make)` — returns `(KnowledgeItem, source_name)` rows for `ingestion_status == "approved"` items whose `make` is NULL (general) or matches the vehicle, joined to `knowledge_sources` for the human-readable source name. Only approved items (BR-EXP-003 / ARCH-028).

- [ ] **Step 2: Commit** — folded into Task 4.

---

### Task 2: Citation ranking layer

**Files:**
- Create: `app/agent/knowledge_citation.py`
- Test: `tests/test_knowledge_citation.py`

- [ ] **Step 1: Write the failing tests** (see test code in Task 4).

- [ ] **Step 2: Implement `knowledge_citation.py`:**

```python
"""Knowledge-item citation layer for the maintenance chatbot — MOD-025.

Deterministic retrieval + ranking of trust-tiered `knowledge_items` so every
chatbot answer can cite its sources (ARCH-026). Higher-trust sources outrank
lower-trust ones; marketing-tier claims are flagged so they are never asserted
as fact. Only approved items are ever cited (ARCH-028).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.knowledge import KnowledgeItem
from app.repositories import knowledge_repo

# Lower rank value = higher trust = ranked first.
_TRUST_RANK = {"gold": 0, "high": 1, "baseline": 2, "low": 3}
_DEFAULT_LIMIT = 5
_WORD = re.compile(r"[a-z0-9]+")


@dataclass(frozen=True)
class Citation:
    """One trust-tiered source backing a chatbot answer."""

    source_name: str
    trust_tier: str
    claim_type: str
    content: str
    is_marketing: bool


def _tokens(text: str) -> set[str]:
    """Lowercase content words (length >= 3) — the relevance vocabulary."""
    return {w for w in _WORD.findall(text.lower()) if len(w) >= 3}


def _relevance(content: str, query_tokens: set[str]) -> int:
    """Keyword-overlap score between an item's content and the query."""
    return len(_tokens(content) & query_tokens)


def rank_citations(
    rows: list[tuple[KnowledgeItem, str]],
    query: str,
    *,
    limit: int = _DEFAULT_LIMIT,
) -> list[Citation]:
    """Rank approved knowledge items into a citation list — pure, DB-free.

    Items with no keyword overlap with the query are dropped. The remainder are
    ordered by trust tier first (gold beats low), then by relevance, then by id
    so the result is reproducible.
    """
    query_tokens = _tokens(query)
    scored: list[tuple[int, int, int, KnowledgeItem, str]] = []
    for item, source_name in rows:
        relevance = _relevance(item.content, query_tokens)
        if relevance == 0:
            continue
        scored.append((
            _TRUST_RANK.get(item.trust_tier, 9),
            -relevance,
            item.id or 0,
            item,
            source_name,
        ))
    scored.sort(key=lambda s: (s[0], s[1], s[2]))
    return [
        Citation(
            source_name=source_name,
            trust_tier=item.trust_tier,
            claim_type=item.claim_type,
            content=item.content,
            is_marketing=item.claim_type == "marketing",
        )
        for _, _, _, item, source_name in scored[:limit]
    ]


async def select_citations(
    db: AsyncSession,
    *,
    make: str | None,
    query: str,
    limit: int = _DEFAULT_LIMIT,
) -> list[Citation]:
    """Fetch approved knowledge items for a vehicle and rank them to citations."""
    if not make:
        return []
    rows = await knowledge_repo.list_relevant_approved(db, make=make)
    return rank_citations(rows, query, limit=limit)


def format_citations_for_prompt(citations: list[Citation]) -> str:
    """Render the [KNOWLEDGE SOURCES] block injected into the LLM context."""
    if not citations:
        return "No Torqe-curated knowledge sources matched this question."
    lines = []
    for i, c in enumerate(citations, start=1):
        tag = (
            " (MARKETING CLAIM — present as a marketing claim, never as fact)"
            if c.is_marketing
            else ""
        )
        lines.append(
            f"{i}. {c.source_name} [trust: {c.trust_tier}, "
            f"type: {c.claim_type}]{tag}: {c.content}"
        )
    return "\n".join(lines)
```

- [ ] **Step 3: Run** `python3 -m pytest tests/test_knowledge_citation.py -q` — expect PASS.

---

### Task 3: Wire citations into the chatbot pipeline

**Files:**
- Modify: `app/agent/context_builder.py`, `app/agent/agent_service.py`, `app/schemas/agent.py`

- [ ] **Step 1:** `context_builder.py` — add a citation rule to `SYSTEM_PROMPT`; add a `citations` parameter to `build_messages`; render a `[KNOWLEDGE SOURCES]` section via `format_citations_for_prompt`.

- [ ] **Step 2:** `agent_service.handle_message` — after resolving the vehicle, call `knowledge_citation.select_citations(db, make=make, query=message)`; pass `citations=citations` to `build_messages`; add `"citations": [asdict(c) for c in citations]` to the returned dict.

- [ ] **Step 3:** `schemas/agent.py` — add a `CitationOut` model and a `citations: list[CitationOut] = []` field on `AgentMessageResponse`.

---

### Task 4: Tests + verification

**Files:**
- Test: `tests/test_knowledge_citation.py`

#### `tests/test_knowledge_citation.py`

```python
"""Tests for MOD-025 chatbot source citation (ARCH-026, #19)."""
from app.agent.knowledge_citation import (
    Citation,
    format_citations_for_prompt,
    rank_citations,
    select_citations,
)
from app.models.knowledge import KnowledgeItem, KnowledgeSource


def _item(item_id, content, trust_tier, claim_type="spec", make="Maruti"):
    it = KnowledgeItem(
        source_id=1, content=content, claim_type=claim_type,
        trust_tier=trust_tier, make=make, ingestion_status="approved",
    )
    it.id = item_id
    return it


# ── ranking: higher trust outranks lower trust ───────────────────────

def test_higher_trust_source_outranks_lower_trust():
    rows = [
        (_item(1, "engine oil change interval guidance", "low"), "Blog"),
        (_item(2, "engine oil change interval guidance", "gold"), "Torqe Reviews"),
        (_item(3, "engine oil change interval guidance", "baseline"), "Forum"),
    ]
    ranked = rank_citations(rows, "engine oil change interval")
    assert [c.trust_tier for c in ranked] == ["gold", "baseline", "low"]


def test_irrelevant_items_are_dropped():
    rows = [
        (_item(1, "tyre pressure and rotation advice", "gold"), "Manual"),
        (_item(2, "engine oil change interval guidance", "low"), "Blog"),
    ]
    ranked = rank_citations(rows, "engine oil change")
    assert len(ranked) == 1
    assert ranked[0].trust_tier == "low"


def test_marketing_claim_is_flagged():
    rows = [(_item(1, "premium synthetic oil best protection", "low",
                    claim_type="marketing"), "BrandX")]
    ranked = rank_citations(rows, "synthetic oil protection")
    assert ranked[0].is_marketing is True


def test_relevance_breaks_ties_within_a_trust_tier():
    rows = [
        (_item(1, "oil", "high"), "A"),
        (_item(2, "oil change interval filter guidance", "high"), "B"),
    ]
    ranked = rank_citations(rows, "oil change interval filter")
    assert [c.source_name for c in ranked] == ["B", "A"]


# ── prompt formatting ────────────────────────────────────────────────

def test_marketing_citation_carries_a_warning_in_the_prompt():
    cites = [Citation("BrandX", "low", "marketing", "best oil ever", True)]
    text = format_citations_for_prompt(cites)
    assert "MARKETING CLAIM" in text


def test_empty_citations_format_is_graceful():
    assert "No Torqe-curated" in format_citations_for_prompt([])


# ── DB: only approved items are cited ────────────────────────────────

async def _seed(db, *, content, trust_tier, status, make="Maruti",
                claim_type="spec"):
    src = KnowledgeSource(name=f"{trust_tier} src",
                          source_type="editorial", trust_tier=trust_tier)
    db.add(src)
    await db.flush()
    db.add(KnowledgeItem(
        source_id=src.id, content=content, claim_type=claim_type,
        trust_tier=trust_tier, make=make, ingestion_status=status,
    ))
    await db.flush()


async def test_only_approved_items_are_cited(db):
    await _seed(db, content="engine oil change interval", trust_tier="high",
                status="approved")
    await _seed(db, content="engine oil change interval", trust_tier="gold",
                status="pending")
    await _seed(db, content="engine oil change interval", trust_tier="low",
                status="rejected")
    cites = await select_citations(db, make="Maruti", query="engine oil change")
    assert len(cites) == 1
    assert cites[0].trust_tier == "high"


async def test_general_scoped_items_apply_to_any_make(db):
    await _seed(db, content="brake fluid replacement guidance",
                trust_tier="high", status="approved", make=None)
    cites = await select_citations(db, make="Honda",
                                   query="brake fluid replacement")
    assert len(cites) == 1


async def test_no_make_yields_no_citations(db):
    cites = await select_citations(db, make=None, query="anything")
    assert cites == []
```

- [ ] **Step 2: Run** `python3 -m pytest tests/test_knowledge_citation.py -q` — expect PASS.

- [ ] **Step 3: Run** `python3 -m pytest -q` — full suite PASS.

- [ ] **Step 4: Commit** — `feat: chatbot source citation from trust-tiered knowledge (MOD-025, #19)`.

---

## Self-Review

- **AC coverage:** answers cite sources with trust tier — `citations` array + `[KNOWLEDGE SOURCES]` block ✓; higher trust outranks lower — `_TRUST_RANK` primary sort ✓; marketing labelled, never asserted — `is_marketing` flag + prompt warning ✓; only approved items — repo `ingestion_status == "approved"` filter ✓.
- **Out of scope (deferred, by design):** `knowledge_items.embedding` / pgvector semantic search — not required by any #19 AC; keyword relevance is sufficient. Expert-section UI — a later frontend issue.
- **Type consistency:** `Citation`, `rank_citations`, `select_citations`, `format_citations_for_prompt`, `list_relevant_approved`, `CitationOut` used identically across tasks.
