"""
Ranking service — MOD-010, SPECS §6.11.

BR-RANK-001: ranking_score stores only the 60% base score.
BR-RANK-002: Proximity (40%) computed at query time via haversine.
BR-RANK-003: Final sort: ranking_score × proximity_weight DESC.
BR-RANK-004: Bayesian rating formula.
BR-RANK-007: Tie-break: review_count DESC, then created_at ASC.
"""

from __future__ import annotations

import math
from decimal import Decimal


def haversine_km(
    lat1: float, lng1: float, lat2: float, lng2: float
) -> float:
    """Calculate great-circle distance between two points in km.

    Used for BR-RANK-002: proximity computed at query time.
    """
    R = 6371.0  # Earth radius in km

    lat1_r, lat2_r = math.radians(lat1), math.radians(lat2)
    dlat = math.radians(lat2 - lat1)
    dlng = math.radians(lng2 - lng1)

    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1_r) * math.cos(lat2_r) * math.sin(dlng / 2) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return R * c


def proximity_score(distance_km: float, max_distance_km: float = 50.0) -> float:
    """Compute proximity score (0.0–1.0).

    Closer providers get higher scores. Linear decay up to max_distance_km.
    Beyond max_distance_km, score is 0.

    BR-RANK-002: Proximity = 40% of final score, computed at query time.
    """
    if distance_km <= 0:
        return 1.0
    if distance_km >= max_distance_km:
        return 0.0
    return 1.0 - (distance_km / max_distance_km)


def compute_final_score(
    base_ranking_score: float,
    distance_km: float | None = None,
    max_distance_km: float = 50.0,
) -> float:
    """Compute final ranking score for search result ordering.

    BR-RANK-001: base_ranking_score is the pre-computed 60% base
                 (max value = 0.60, already weighted).
    BR-RANK-002: Proximity (40%) added at query time.
    BR-RANK-003: Final = base_score (max 0.60) + proximity (max 0.40) = max 1.0.
                 Per CLAUDE.md Pattern 12: base_score * 0.60 + proximity * 0.40.
                 Since base_score is already the 60% portion, we add proximity * 0.40.

    If no lat/lng provided (distance_km is None), only the base 60% is used.
    """
    if distance_km is None:
        return base_ranking_score

    prox = proximity_score(distance_km, max_distance_km)
    return base_ranking_score + (prox * 0.4)


def bayesian_rating(
    provider_rating: float,
    provider_review_count: int,
    platform_avg_rating: float,
    min_reviews: int = 10,
) -> float:
    """Compute Bayesian weighted rating.

    BR-RANK-004: (v/(v+m)) × R + (m/(v+m)) × C
    where m = min_reviews, R = provider rating, C = platform average.
    """
    v = provider_review_count
    m = min_reviews
    R = provider_rating
    C = platform_avg_rating

    return (v / (v + m)) * R + (m / (v + m)) * C


def compute_base_ranking_score(
    bayesian_rating_score: float,
    acceptance_rate: float,
    booking_volume_normalised: float,
    profile_completeness: float,
) -> float:
    """Compute the 60% base ranking score stored in ServiceProviders.ranking_score.

    BR-RANK-001 breakdown:
      - Bayesian rating:     30% (of total, so 50% of base)
      - Acceptance rate:     15% (of total, so 25% of base)
      - Booking volume:      10% (of total, so ~17% of base)
      - Profile completeness: 5% (of total, so ~8% of base)

    All inputs should be normalised to 0.0–1.0 range.
    """
    return (
        bayesian_rating_score * 0.30
        + acceptance_rate * 0.15
        + booking_volume_normalised * 0.10
        + profile_completeness * 0.05
    )


def compute_profile_completeness(
    has_description: bool,
    has_photos: bool,
    has_working_hours: bool,
    has_gst: bool,
    service_count: int,
) -> float:
    """Compute profile completeness score (0.0–1.0).

    Factors:
      - Description filled:  20%
      - Photos uploaded:     20%
      - Working hours set:   20%
      - GST number:          10%
      - At least 3 services: 30%
    """
    score = 0.0
    if has_description:
        score += 0.20
    if has_photos:
        score += 0.20
    if has_working_hours:
        score += 0.20
    if has_gst:
        score += 0.10
    if service_count >= 3:
        score += 0.30
    elif service_count >= 1:
        score += 0.15
    return score
