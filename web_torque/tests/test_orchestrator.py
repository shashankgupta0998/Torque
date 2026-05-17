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
    # An ambiguous interaction classifies to the chatbot default — which is
    # absent here, so dispatch has nowhere to route and must raise.
    import pytest

    async def search_handler(text: str) -> str:
        return "search"

    with pytest.raises(ValueError):
        await orchestrator.dispatch("my engine makes a noise", {"ai_search": search_handler})
