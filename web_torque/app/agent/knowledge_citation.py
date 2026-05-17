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
