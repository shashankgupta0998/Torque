"""
Context builder — MOD-022, §6.1.

Merges all gathered signals (intent, web findings, booking history,
review chunks) into a structured context object for the LLM synthesis step.
"""

from __future__ import annotations

from typing import TypedDict

from app.rag.intent_parser import ParsedIntent
from app.rag.web_searcher import WebSearchResult
from app.rag.review_retriever import RetrievedChunk


class ProviderContext(TypedDict):
    """Context for a single provider in the results."""
    id: int
    business_name: str
    city: str
    rating_score: float
    review_count: int
    ranking_score: float
    distance_km: float | None
    service_categories: list[str]  # categories this provider offers
    relevant_reviews: list[RetrievedChunk]  # semantic matches for this provider


class SearchContext(TypedDict):
    """Full context assembled for the LLM synthesis step."""
    raw_query: str
    intent: ParsedIntent
    vehicle_info: dict  # make, model, year — from verified vehicle or hint
    web_findings: WebSearchResult | None  # None if web search was skipped
    booking_history: list[dict]  # past bookings for this vehicle
    all_service_categories: list[str]  # inferred from intent + web search
    candidate_providers: list[ProviderContext]


def build_context(
    raw_query: str,
    intent: ParsedIntent,
    vehicle_info: dict,
    web_findings: WebSearchResult | None,
    booking_history: list[dict],
    candidate_providers: list[ProviderContext],
) -> SearchContext:
    """Assemble all signals into a unified context for LLM synthesis.

    §3 behavior rules:
    - History conflicts with web diagnosis → history takes priority
    - Combines intent category hints + web recommended services
    """
    # Combine all inferred service categories (deduplicated)
    all_categories = list(intent["service_category_hints"])

    if web_findings and web_findings["recommended_services"]:
        for svc in web_findings["recommended_services"]:
            if svc.lower() not in [c.lower() for c in all_categories]:
                all_categories.append(svc)

    # If booking history shows the customer has had this type of service before,
    # prioritise those categories (§3: history takes priority)
    history_categories = set()
    for booking in booking_history:
        if booking.get("service_category"):
            history_categories.add(booking["service_category"].lower())

    # Move history-matching categories to the front
    prioritised = [c for c in all_categories if c.lower() in history_categories]
    rest = [c for c in all_categories if c.lower() not in history_categories]
    all_categories = prioritised + rest

    return SearchContext(
        raw_query=raw_query,
        intent=intent,
        vehicle_info=vehicle_info,
        web_findings=web_findings,
        booking_history=booking_history,
        all_service_categories=all_categories or ["general service"],
        candidate_providers=candidate_providers,
    )


def build_llm_prompt(context: SearchContext) -> str:
    """Build the final LLM prompt for synthesis from assembled context.

    The LLM produces:
    1. reasoning text (the "Why these results?" section, max 4 sentences)
    2. Per-provider AI summaries
    3. Final ranking order
    """
    vehicle = context["vehicle_info"]
    vehicle_str = f"{vehicle.get('make', 'Unknown')} {vehicle.get('model', 'Unknown')} {vehicle.get('year', '')}"

    parts = [
        f"Customer's vehicle: {vehicle_str}",
        f"Customer's query: \"{context['raw_query']}\"",
        f"Parsed symptom: {context['intent']['symptom']}",
        f"Inferred service categories: {', '.join(context['all_service_categories'])}",
    ]

    if context["web_findings"] and context["web_findings"]["likely_causes"]:
        parts.append(
            f"Web research — likely causes: {', '.join(context['web_findings']['likely_causes'])}"
        )

    if context["booking_history"]:
        history_summary = "; ".join(
            f"{b.get('service_category', 'service')} on {b.get('date', 'unknown date')}"
            for b in context["booking_history"][:3]
        )
        parts.append(f"Recent booking history for this vehicle: {history_summary}")
    else:
        parts.append("No prior booking history for this vehicle.")

    parts.append("\nCandidate providers (pre-filtered by city + service match):")
    for p in context["candidate_providers"]:
        review_text = ""
        if p["relevant_reviews"]:
            review_snippets = [
                f'  - "{r["content"]}" (similarity: {r["similarity"]:.2f})'
                for r in p["relevant_reviews"][:3]
            ]
            review_text = "\n" + "\n".join(review_snippets)

        parts.append(
            f"\n#{p['id']} {p['business_name']} — "
            f"Rating: {p['rating_score']:.1f} ({p['review_count']} reviews), "
            f"Services: {', '.join(p['service_categories'])}"
            f"{', Distance: ' + str(p['distance_km']) + ' km' if p['distance_km'] else ''}"
            f"{review_text}"
        )

    parts.append("""
Please return a JSON object with:
1. "reasoning": string — 2-4 sentence explanation for customers (plain English, hedged language like "common causes may include", never medical-style diagnosis). Only include if web search was used or history-based personalization applied.
2. "show_reasoning": boolean — true if reasoning was generated
3. "provider_order": int[] — provider IDs in recommended order
4. "provider_summaries": object — mapping of provider_id (string) to AI summary string.
   Summary format: "[N] [vehicle brand] owners praised their [service]. Known for [theme]."
   Only include providers with 2+ relevant reviews above 0.78 similarity.

Return ONLY the JSON object.""")

    return "\n".join(parts)
