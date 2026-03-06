"""
Provider ranker — MOD-022, §7.

Combines all signals into a weighted final score for provider ranking.
After scoring, the LLM can optionally re-order based on synthesis.

Signal weights (§7):
  - Semantic review relevance:  35%
  - Existing Bayesian rating:   25%
  - Has inferred service cat:   20%
  - Proximity (distance):       15%
  - Booking history match:       5%
"""

from __future__ import annotations

from app.rag.review_retriever import RetrievedChunk
from app.services.ranking_service import proximity_score


def compute_ai_search_score(
    bayesian_rating_normalised: float,
    has_inferred_category: bool,
    distance_km: float | None,
    review_relevance_score: float,
    has_history_match: bool,
) -> float:
    """Compute weighted AI search score for a single provider.

    §7 signal weights:
      - Semantic review relevance: 35%
      - Bayesian rating:          25%
      - Has service category:     20%
      - Proximity:                15%
      - History match:             5%

    All inputs normalised to 0.0-1.0.
    """
    category_score = 1.0 if has_inferred_category else 0.0
    prox_score = proximity_score(distance_km, 50.0) if distance_km is not None else 0.5
    history_score = 1.0 if has_history_match else 0.0

    return (
        review_relevance_score * 0.35
        + bayesian_rating_normalised * 0.25
        + category_score * 0.20
        + prox_score * 0.15
        + history_score * 0.05
    )


def compute_review_relevance_for_provider(
    chunks: list[RetrievedChunk],
    threshold: float = 0.78,
) -> float:
    """Compute aggregate review relevance score for one provider.

    Uses chunks that pass the similarity threshold.
    Returns average similarity of qualifying chunks, or 0 if none qualify.
    """
    qualifying = [c for c in chunks if c["similarity"] >= threshold]
    if not qualifying:
        return 0.0
    return sum(c["similarity"] for c in qualifying) / len(qualifying)


def provider_has_ai_summary(
    chunks: list[RetrievedChunk],
    threshold: float = 0.78,
    min_reviews: int = 2,
) -> bool:
    """Check if provider qualifies for an AI summary on its card.

    §5: Show summary when at least 2 reviews semantically match
    with similarity >= threshold.
    """
    qualifying = [c for c in chunks if c["similarity"] >= threshold]
    return len(qualifying) >= min_reviews
