# MOD-030 — Agent Orchestrator — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the orchestrator that classifies each customer interaction's intent and routes it to exactly one specialist agent.

**Architecture:** Per SPECS §19.8 and ARCH-022, the orchestrator (`app/ai_platform/orchestrator.py`) is a *routing decision*, never an agent-to-agent conversation. `classify(text)` picks one specialist — `ai_search`, `chatbot`, or `buddy` — using keyword **rules first**, and a **cheap-tier LLM classifier only when the rules are ambiguous**. The maintenance chatbot is the safe default, so an unclassifiable interaction never errors. `dispatch(text, registry)` then invokes exactly one specialist handler from an injected registry. The LLM classifier and the specialist handlers are *injected* (a callable and a dict) — so the orchestrator depends on no LLM SDK and no concrete agent; initially only the chatbot handler is registered, and a classified-but-unregistered specialist falls back to the chatbot.

**Tech Stack:** Python 3.12, pytest (async).

**Covers:** GitHub issue #8 (MOD-030: Agent orchestrator). Acceptance: each interaction is dispatched to exactly one specialist; no agent invokes another agent; unclassifiable intent routes to the chatbot, never errors; routing uses rules first, a cheap-tier classifier only when ambiguous. Blocked-by #6 and #7 — both merged.

**Scope note:** The routing brain only. Wiring real specialist handlers and a real cheap-tier LLM classifier (via `model_router.resolve("cheap")` + an LLM client) lands with later issues; here those are injected seams.

---

### Task 1: Intent classification

**Files:**
- Create: `web_torque/app/ai_platform/orchestrator.py`
- Create: `web_torque/tests/test_orchestrator.py`

`classify_by_rules` does lightweight keyword routing; `classify` adds the ambiguous-case fallback and the safe default. TDD: tests first.

- [ ] **Step 1: Write the failing tests**

Create `web_torque/tests/test_orchestrator.py`:

```python
"""Tests for the agent orchestrator (MOD-030, ARCH-022, SPECS §19.8)."""
from app.ai_platform import orchestrator


def test_classify_by_rules_routes_a_search_intent():
    assert orchestrator.classify_by_rules("find a garage near me") == "ai_search"


def test_classify_by_rules_routes_a_buddy_intent():
    assert orchestrator.classify_by_rules("just checking in on my car") == "buddy"


def test_classify_by_rules_returns_none_when_ambiguous():
    # no keyword group matches → ambiguous
    assert orchestrator.classify_by_rules("my engine makes a noise") is None


async def test_classify_uses_the_rule_match_without_a_classifier():
    assert await orchestrator.classify("find a garage near me") == "ai_search"


async def test_classify_defaults_to_chatbot_when_rules_ambiguous_and_no_classifier():
    # AC: unclassifiable intent routes to the chatbot, never errors
    assert await orchestrator.classify("my engine makes a noise") == "chatbot"


async def test_classify_consults_the_cheap_classifier_only_when_ambiguous():
    calls: list[str] = []

    async def cheap_classifier(text: str) -> str:
        calls.append(text)
        return "ai_search"

    # rules decide → classifier NOT consulted
    decided = await orchestrator.classify(
        "find a garage near me", cheap_classifier=cheap_classifier
    )
    assert decided == "ai_search"
    assert calls == []

    # rules ambiguous → classifier consulted, its answer used
    ambiguous = await orchestrator.classify(
        "my engine makes a noise", cheap_classifier=cheap_classifier
    )
    assert ambiguous == "ai_search"
    assert calls == ["my engine makes a noise"]


async def test_classify_falls_back_to_chatbot_when_classifier_raises():
    async def broken_classifier(text: str) -> str:
        raise RuntimeError("model unreachable")

    result = await orchestrator.classify(
        "my engine makes a noise", cheap_classifier=broken_classifier
    )
    assert result == "chatbot"  # never errors (AC)


async def test_classify_falls_back_to_chatbot_on_unknown_classifier_output():
    async def junk_classifier(text: str) -> str:
        return "not-a-real-specialist"

    result = await orchestrator.classify(
        "my engine makes a noise", cheap_classifier=junk_classifier
    )
    assert result == "chatbot"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd web_torque && python3 -m pytest tests/test_orchestrator.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.ai_platform.orchestrator'`.

- [ ] **Step 3: Create `web_torque/app/ai_platform/orchestrator.py`**

```python
"""Agent orchestrator — routes each interaction to exactly ONE specialist
(MOD-030, ARCH-022, SPECS §19.8).

The orchestrator is a routing decision, never an agent-to-agent conversation:
it classifies intent and dispatches to one specialist handler. Routing is
lightweight — keyword rules first, a cheap-tier LLM classifier only when the
rules are ambiguous, and the maintenance chatbot as the safe default so an
unclassifiable interaction never errors.
"""
from __future__ import annotations

from typing import Awaitable, Callable, Literal

Specialist = Literal["ai_search", "chatbot", "buddy"]

SPECIALISTS: tuple[Specialist, ...] = ("ai_search", "chatbot", "buddy")

# Safe default — an unclassifiable interaction always has somewhere to go.
DEFAULT_SPECIALIST: Specialist = "chatbot"

# Keyword rules: a specialist and the phrases that signal its intent.
_RULES: tuple[tuple[Specialist, tuple[str, ...]], ...] = (
    (
        "ai_search",
        (
            "find a garage", "search for", "near me",
            "looking for a garage", "book a service", "which garage",
        ),
    ),
    (
        "buddy",
        (
            "just checking in", "how is my car", "how's my car",
            "monthly check", "you asked me to",
        ),
    ),
)


def classify_by_rules(text: str) -> Specialist | None:
    """Lightweight keyword routing.

    Returns a specialist when exactly one rule group matches; None when
    nothing matches or two groups match (ambiguous).
    """
    lowered = text.lower()
    matched = {
        specialist
        for specialist, keywords in _RULES
        if any(kw in lowered for kw in keywords)
    }
    if len(matched) == 1:
        return next(iter(matched))
    return None


async def classify(
    text: str,
    *,
    cheap_classifier: Callable[[str], Awaitable[str | None]] | None = None,
) -> Specialist:
    """Classify an interaction's intent to exactly one specialist.

    Rules first. Only when the rules are ambiguous is `cheap_classifier`
    consulted — it is expected to run on the cheap model tier
    (model_router.resolve("cheap")). If everything is inconclusive, or the
    classifier raises or returns an unknown value, the maintenance chatbot is
    the safe default. This function never raises.
    """
    by_rules = classify_by_rules(text)
    if by_rules is not None:
        return by_rules

    if cheap_classifier is not None:
        try:
            guess = await cheap_classifier(text)
        except Exception:
            guess = None
        if guess in SPECIALISTS:
            return guess  # type: ignore[return-value]

    return DEFAULT_SPECIALIST
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd web_torque && python3 -m pytest tests/test_orchestrator.py -v`
Expected: PASS — all 8 tests green.

If a test fails, fix the module, not the test.

- [ ] **Step 5: Commit**

```bash
cd web_torque && git add app/ai_platform/orchestrator.py tests/test_orchestrator.py
git commit -m "feat: add orchestrator intent classification (MOD-030)"
```

---

### Task 2: Dispatch to exactly one specialist

**Files:**
- Modify: `web_torque/app/ai_platform/orchestrator.py`
- Modify: `web_torque/tests/test_orchestrator.py`

`dispatch` classifies, then invokes exactly one handler from an injected registry.

- [ ] **Step 1: Append the failing tests**

Append to `web_torque/tests/test_orchestrator.py`:

```python
def _spy_registry():
    """Three async spy handlers + a record of which were called."""
    calls: dict[str, int] = {"ai_search": 0, "chatbot": 0, "buddy": 0}

    def _make(name: str):
        async def handler(text: str) -> str:
            calls[name] += 1
            return f"{name}:{text}"
        return handler

    registry = {name: _make(name) for name in calls}
    return registry, calls


async def test_dispatch_invokes_exactly_one_specialist():
    registry, calls = _spy_registry()

    await orchestrator.dispatch("find a garage near me", registry)

    # exactly one handler ran — no agent-to-agent fan-out (ARCH-022)
    assert sum(calls.values()) == 1
    assert calls["ai_search"] == 1


async def test_dispatch_routes_an_ambiguous_interaction_to_the_chatbot():
    registry, calls = _spy_registry()

    result = await orchestrator.dispatch("my engine makes a noise", registry)

    assert sum(calls.values()) == 1
    assert calls["chatbot"] == 1
    assert result == "chatbot:my engine makes a noise"


async def test_dispatch_falls_back_to_chatbot_when_specialist_unregistered():
    # Initially only the chatbot is wired — a search intent must still dispatch.
    async def chatbot_handler(text: str) -> str:
        return f"chatbot:{text}"

    registry = {"chatbot": chatbot_handler}

    result = await orchestrator.dispatch("find a garage near me", registry)

    assert result == "chatbot:find a garage near me"


async def test_dispatch_raises_if_the_default_specialist_is_missing():
    # A registry with no chatbot is a programming error, surfaced loudly.
    import pytest

    async def search_handler(text: str) -> str:
        return "search"

    with pytest.raises(ValueError):
        await orchestrator.dispatch("find a garage near me", {"ai_search": search_handler})
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd web_torque && python3 -m pytest tests/test_orchestrator.py -v -k dispatch`
Expected: FAIL — `AttributeError: module 'app.ai_platform.orchestrator' has no attribute 'dispatch'`.

- [ ] **Step 3: Add `dispatch` to `web_torque/app/ai_platform/orchestrator.py`**

Append to the module:

```python
async def dispatch(
    text: str,
    registry: dict[str, Callable[[str], Awaitable[object]]],
    *,
    cheap_classifier: Callable[[str], Awaitable[str | None]] | None = None,
) -> object:
    """Route an interaction to exactly ONE specialist handler; return its result.

    `registry` maps specialist name → an async handler. It must contain the
    default specialist (chatbot). If the classified specialist has no handler
    registered yet — initially only the chatbot is wired — the interaction
    falls back to the chatbot handler. The orchestrator dispatches exactly
    once; specialists never call each other (ARCH-022).
    """
    specialist = await classify(text, cheap_classifier=cheap_classifier)
    handler = registry.get(specialist) or registry.get(DEFAULT_SPECIALIST)
    if handler is None:
        raise ValueError(
            f"orchestrator registry must contain the default specialist "
            f"{DEFAULT_SPECIALIST!r}"
        )
    return await handler(text)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd web_torque && python3 -m pytest tests/test_orchestrator.py -v`
Expected: PASS — all 12 tests green (8 from Task 1 + 4 new).

- [ ] **Step 5: Run the full suite**

Run: `cd web_torque && python3 -m pytest -q`
Expected: PASS — every test green (81 passed: 69 prior + 12 new).

- [ ] **Step 6: Commit**

```bash
cd web_torque && git add app/ai_platform/orchestrator.py tests/test_orchestrator.py
git commit -m "feat: add orchestrator dispatch to one specialist (MOD-030)"
```

---

## Definition of Done

- [ ] `app/ai_platform/orchestrator.py` exists with `classify_by_rules`, `classify`, `dispatch`
- [ ] `dispatch` invokes exactly one specialist handler per interaction (AC: no agent-to-agent fan-out)
- [ ] An unclassifiable interaction routes to the chatbot and never errors
- [ ] Routing uses keyword rules first; the cheap-tier classifier is consulted only when the rules are ambiguous
- [ ] `cd web_torque && pytest -q` runs green (full suite)
- [ ] GitHub issue #8 can be closed
