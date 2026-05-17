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
