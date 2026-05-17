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
