"""
AI Search orchestrator — MOD-022, §6.1.

Orchestrates the full AI search pipeline across all 4 flows:
  Flow A: Returning customer, multiple vehicles, vague query
  Flow B: Single vehicle customer, clear query
  Flow C: No vehicles added (free text hint)
  Flow D: New customer, no history, no vehicles

Dev mode: Works entirely with mocks when API keys are empty.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import TypedDict

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.booking import Booking
from app.models.provider import ServiceProvider
from app.models.review import Review
from app.models.service import Service, ServiceCategory
from app.models.vehicle import Vehicle
from app.rag.intent_parser import parse_intent, ParsedIntent
from app.rag.web_searcher import search_vehicle_issue, WebSearchResult
from app.rag.review_retriever import retrieve_relevant_reviews, RetrievedChunk
from app.rag.context_builder import (
    build_context,
    build_llm_prompt,
    ProviderContext,
    SearchContext,
)
from app.rag.provider_ranker import (
    compute_ai_search_score,
    compute_review_relevance_for_provider,
    provider_has_ai_summary,
)
from app.services.ranking_service import haversine_km

logger = logging.getLogger(__name__)


class AISearchProviderResult(TypedDict):
    id: int
    name: str
    rating: float
    distance_km: float | None
    services: list[str]
    ai_summary: str | None
    has_ai_summary: bool


class AISearchResponse(TypedDict):
    providers: list[AISearchProviderResult]
    reasoning: str | None
    show_reasoning: bool
    fallback_used: bool
    search_session_id: int | None


async def ai_search(
    db: AsyncSession,
    customer_id: int,
    query: str,
    vehicle_id: int | None,
    vehicle_hint: str | None,
    city: str,
    customer_lat: float | None = None,
    customer_lng: float | None = None,
) -> AISearchResponse:
    """Execute the full AI search pipeline.

    This is the main entry point called by the endpoint.
    Handles all 4 flows from §2.
    """

    # ── Step 1: Parse intent ──────────────────────────────────────────
    intent = await parse_intent(query)

    # ── Step 2: Resolve vehicle info ──────────────────────────────────
    vehicle_info: dict = {}
    if vehicle_id:
        vehicle = await db.get(Vehicle, vehicle_id)
        if vehicle:
            vehicle_info = {
                "id": vehicle.id,
                "make": vehicle.make,
                "model": vehicle.model_name,
                "year": vehicle.year,
            }
    elif vehicle_hint:
        # Parse free-text hint (best-effort)
        parts = vehicle_hint.strip().split()
        vehicle_info = {
            "make": parts[0] if len(parts) >= 1 else "Unknown",
            "model": parts[1] if len(parts) >= 2 else "Unknown",
            "year": parts[2] if len(parts) >= 3 else "",
        }

    # ── Step 3: Parallel execution — web search + history + review retrieval ──
    tasks = {}

    # A. Web search (only for vague queries)
    if intent["needs_web_search"] and vehicle_info:
        tasks["web"] = search_vehicle_issue(
            make=vehicle_info.get("make", ""),
            model=vehicle_info.get("model", ""),
            year=vehicle_info.get("year", ""),
            symptom=intent["symptom"],
        )

    # B. Booking history
    tasks["history"] = _fetch_booking_history(db, customer_id, vehicle_id)

    # C. Filter candidate providers
    tasks["candidates"] = _filter_candidate_providers(
        db, city, intent["service_category_hints"]
    )

    # Execute all in parallel
    results: dict = {}
    if tasks:
        gathered = await asyncio.gather(
            *[tasks[k] for k in tasks],
            return_exceptions=True,
        )
        for key, result in zip(tasks.keys(), gathered):
            if isinstance(result, Exception):
                logger.warning("Task %s failed: %s", key, result)
                results[key] = [] if key != "web" else None
            else:
                results[key] = result

    web_findings: WebSearchResult | None = results.get("web")
    booking_history: list[dict] = results.get("history", [])
    candidate_providers: list[dict] = results.get("candidates", [])

    # Merge web-recommended services into category hints for re-filtering
    if web_findings and web_findings.get("recommended_services"):
        combined_categories = list(set(
            intent["service_category_hints"] + web_findings["recommended_services"]
        ))
    else:
        combined_categories = intent["service_category_hints"]

    # ── Step 4: Retrieve relevant reviews for candidates ──────────────
    provider_ids = [p["id"] for p in candidate_providers]
    review_query = f"{intent['symptom']} {vehicle_info.get('make', '')} {vehicle_info.get('model', '')}"

    review_chunks: list[RetrievedChunk] = []
    if provider_ids:
        review_chunks = await retrieve_relevant_reviews(
            db, review_query, provider_ids=provider_ids
        )

    # Group review chunks by provider
    provider_reviews: dict[int, list[RetrievedChunk]] = {}
    for chunk in review_chunks:
        pid = chunk["provider_id"]
        provider_reviews.setdefault(pid, []).append(chunk)

    # ── Step 5: Build context + score providers ───────────────────────
    # Build provider contexts with their relevant reviews
    history_provider_ids = {b.get("provider_id") for b in booking_history if b.get("provider_id")}

    scored_providers: list[tuple[dict, float, list[RetrievedChunk]]] = []
    for p in candidate_providers:
        chunks = provider_reviews.get(p["id"], [])
        review_relevance = compute_review_relevance_for_provider(
            chunks, settings.RAG_SIMILARITY_THRESHOLD
        )

        score = compute_ai_search_score(
            bayesian_rating_normalised=float(p.get("rating_score", 0)) / 5.0,
            has_inferred_category=True,  # already filtered
            distance_km=p.get("distance_km"),
            review_relevance_score=review_relevance,
            has_history_match=p["id"] in history_provider_ids,
        )
        scored_providers.append((p, score, chunks))

    # Sort by AI score descending
    scored_providers.sort(key=lambda x: x[1], reverse=True)

    # ── Step 6: Fallback if no results ────────────────────────────────
    fallback_used = False
    if not scored_providers:
        # AC-AISEARCH-012: Fall back to top-rated nearby providers
        fallback_used = True
        fallback_providers = await _get_fallback_providers(db, city)
        scored_providers = [(p, 0.0, []) for p in fallback_providers]

    # ── Step 7: LLM synthesis for reasoning + summaries ───────────────
    reasoning: str | None = None
    show_reasoning = False
    provider_summaries: dict[str, str] = {}

    if scored_providers:
        # Build provider contexts for LLM
        provider_contexts = []
        for p, _score, chunks in scored_providers[:10]:
            provider_contexts.append(
                ProviderContext(
                    id=p["id"],
                    business_name=p["business_name"],
                    city=p.get("city", city),
                    rating_score=float(p.get("rating_score", 0)),
                    review_count=p.get("review_count", 0),
                    ranking_score=p.get("ranking_score", 0),
                    distance_km=p.get("distance_km"),
                    service_categories=p.get("service_categories", combined_categories),
                    relevant_reviews=chunks,
                )
            )

        context = build_context(
            raw_query=query,
            intent=intent,
            vehicle_info=vehicle_info,
            web_findings=web_findings,
            booking_history=booking_history,
            candidate_providers=provider_contexts,
        )

        synthesis = await _llm_synthesise(context)
        reasoning = synthesis.get("reasoning")
        show_reasoning = synthesis.get("show_reasoning", False)
        provider_summaries = synthesis.get("provider_summaries", {})

    # ── Step 8: Build final response ──────────────────────────────────
    result_providers: list[AISearchProviderResult] = []
    for p, _score, chunks in scored_providers[:10]:
        pid_str = str(p["id"])
        has_summary = provider_has_ai_summary(chunks, settings.RAG_SIMILARITY_THRESHOLD)
        summary = provider_summaries.get(pid_str) if has_summary else None

        result_providers.append(
            AISearchProviderResult(
                id=p["id"],
                name=p["business_name"],
                rating=float(p.get("rating_score", 0)),
                distance_km=p.get("distance_km"),
                services=p.get("service_categories", []),
                ai_summary=summary,
                has_ai_summary=has_summary and summary is not None,
            )
        )

    # ── Step 9: Save search session (AC-AISEARCH-013) ─────────────────
    session_id = await _save_search_session(
        db,
        customer_id=customer_id,
        raw_query=query,
        vehicle_id=vehicle_id,
        vehicle_hint=vehicle_hint,
        inferred_causes=web_findings["likely_causes"] if web_findings else [],
        inferred_categories=combined_categories,
        provider_ids=[p["id"] for p, _, _ in scored_providers[:10]],
        reasoning_text=reasoning,
    )

    return AISearchResponse(
        providers=result_providers,
        reasoning=reasoning,
        show_reasoning=show_reasoning,
        fallback_used=fallback_used,
        search_session_id=session_id,
    )


# ── Internal helpers ──────────────────────────────────────────────────


async def _fetch_booking_history(
    db: AsyncSession,
    customer_id: int,
    vehicle_id: int | None,
) -> list[dict]:
    """Fetch recent booking history for personalization signal."""
    query = (
        select(Booking)
        .where(
            and_(
                Booking.customer_id == customer_id,
                Booking.status.in_(["completed", "in_progress"]),
            )
        )
        .order_by(Booking.created_at.desc())
        .limit(10)
    )
    if vehicle_id:
        query = query.where(Booking.vehicle_id == vehicle_id)

    result = await db.execute(query)
    bookings = result.scalars().all()

    history = []
    for b in bookings:
        history.append({
            "provider_id": b.provider_id,
            "service_category": None,  # would need join, kept simple
            "date": b.created_at.strftime("%Y-%m-%d") if b.created_at else None,
            "status": b.status,
        })
    return history


async def _filter_candidate_providers(
    db: AsyncSession,
    city: str,
    category_hints: list[str],
) -> list[dict]:
    """Filter providers by city + service category match.

    §7 hard filters:
    - Provider is in same city
    - Provider is active
    - Provider has at least one inferred service category
    """
    # Base filter: active providers in city
    base_filter = and_(
        ServiceProvider.status == "active",
        ServiceProvider.invoice_status == "active",
        func.lower(ServiceProvider.city) == city.lower(),
    )

    # Service category filter
    if category_hints:
        category_subq = (
            select(Service.provider_id)
            .join(ServiceCategory, Service.category_id == ServiceCategory.id)
            .where(
                and_(
                    Service.status == "active",
                    func.lower(ServiceCategory.name).in_([c.lower() for c in category_hints]),
                )
            )
            .distinct()
        )
        final_filter = and_(base_filter, ServiceProvider.id.in_(category_subq))
    else:
        final_filter = base_filter

    query = (
        select(ServiceProvider)
        .where(final_filter)
        .order_by(ServiceProvider.ranking_score.desc())
        .limit(20)  # Pre-filter to top 20 candidates
    )

    result = await db.execute(query)
    providers = result.scalars().all()

    # Build dict results with service categories
    results = []
    for p in providers:
        # Fetch this provider's matching service categories
        cat_query = (
            select(ServiceCategory.name)
            .join(Service, Service.category_id == ServiceCategory.id)
            .where(
                and_(
                    Service.provider_id == p.id,
                    Service.status == "active",
                )
            )
            .distinct()
        )
        cat_result = await db.execute(cat_query)
        categories = [row[0] for row in cat_result.fetchall()]

        results.append({
            "id": p.id,
            "business_name": p.business_name,
            "city": p.city,
            "address": p.address,
            "lat": float(p.lat) if p.lat else None,
            "lng": float(p.lng) if p.lng else None,
            "rating_score": float(p.rating_score) if p.rating_score else 0.0,
            "review_count": p.review_count,
            "ranking_score": float(p.ranking_score) if p.ranking_score else 0.0,
            "pickup_enabled": p.pickup_enabled,
            "bay_count": p.bay_count,
            "photos": p.photos or [],
            "distance_km": None,  # computed below if lat/lng available
            "service_categories": categories,
        })

    return results


async def _get_fallback_providers(db: AsyncSession, city: str) -> list[dict]:
    """Fallback: top-rated providers in city when no category match found.

    AC-AISEARCH-012: Return top-rated nearby providers.
    """
    query = (
        select(ServiceProvider)
        .where(
            and_(
                ServiceProvider.status == "active",
                ServiceProvider.invoice_status == "active",
                func.lower(ServiceProvider.city) == city.lower(),
            )
        )
        .order_by(ServiceProvider.rating_score.desc())
        .limit(10)
    )
    result = await db.execute(query)
    providers = result.scalars().all()

    return [
        {
            "id": p.id,
            "business_name": p.business_name,
            "city": p.city,
            "address": p.address,
            "lat": float(p.lat) if p.lat else None,
            "lng": float(p.lng) if p.lng else None,
            "rating_score": float(p.rating_score) if p.rating_score else 0.0,
            "review_count": p.review_count,
            "ranking_score": float(p.ranking_score) if p.ranking_score else 0.0,
            "pickup_enabled": p.pickup_enabled,
            "bay_count": p.bay_count,
            "photos": p.photos or [],
            "distance_km": None,
            "service_categories": [],
        }
        for p in providers
    ]


async def _llm_synthesise(context: SearchContext) -> dict:
    """Call LLM to generate reasoning text + per-provider summaries.

    Dev mode: returns mock reasoning and summaries.
    """
    if not settings.ANTHROPIC_API_KEY:
        return _mock_synthesise(context)

    try:
        import anthropic

        client = anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)
        prompt = build_llm_prompt(context)

        message = await client.messages.create(
            model=settings.RAG_LLM_MODEL,
            max_tokens=1000,
            messages=[{"role": "user", "content": prompt}],
        )

        raw = message.content[0].text.strip()
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[1] if "\n" in raw else raw[3:]
            raw = raw.rsplit("```", 1)[0]

        return json.loads(raw)

    except Exception as e:
        logger.warning("LLM synthesis failed, using mock: %s", e)
        return _mock_synthesise(context)


def _mock_synthesise(context: SearchContext) -> dict:
    """Dev mode mock — generate reasoning and summaries from context."""
    vehicle = context["vehicle_info"]
    v_str = f"{vehicle.get('make', 'your vehicle')} {vehicle.get('model', '')} {vehicle.get('year', '')}".strip()
    intent = context["intent"]

    # Only show reasoning for vague queries
    show_reasoning = intent["is_vague"]
    reasoning = None

    if show_reasoning:
        causes = ""
        if context["web_findings"] and context["web_findings"]["likely_causes"]:
            causes = f" Common causes may include {', '.join(context['web_findings']['likely_causes'][:3]).lower()}."
        history_note = ""
        if context["booking_history"]:
            history_note = " Your booking history was also considered in these recommendations."
        else:
            history_note = " We found no prior service history for this vehicle."

        reasoning = (
            f"Based on your {v_str}, we analysed your concern about {intent['symptom'].lower()}.{causes}"
            f" We prioritised garages that offer {', '.join(context['all_service_categories'][:2])} services"
            f" and have strong reviews from customers with similar issues.{history_note}"
        )

    # Mock summaries for providers with relevant reviews
    summaries: dict[str, str] = {}
    brand = vehicle.get("make", "vehicle")
    for p in context["candidate_providers"]:
        if len(p["relevant_reviews"]) >= 2:
            count = len(p["relevant_reviews"])
            svc = context["all_service_categories"][0] if context["all_service_categories"] else "service"
            summaries[str(p["id"])] = (
                f"{count} {brand} owners praised their {svc}. "
                f"Known for transparent pricing and quality work."
            )

    return {
        "reasoning": reasoning,
        "show_reasoning": show_reasoning,
        "provider_order": [p["id"] for p in context["candidate_providers"]],
        "provider_summaries": summaries,
    }


async def _save_search_session(
    db: AsyncSession,
    customer_id: int,
    raw_query: str,
    vehicle_id: int | None,
    vehicle_hint: str | None,
    inferred_causes: list[str],
    inferred_categories: list[str],
    provider_ids: list[int],
    reasoning_text: str | None,
) -> int | None:
    """Persist search session for analytics (AC-AISEARCH-013)."""
    try:
        from sqlalchemy import text as sql_text

        result = await db.execute(
            sql_text("""
                INSERT INTO search_sessions
                    (customer_id, raw_query, vehicle_id, vehicle_hint,
                     inferred_causes, inferred_categories,
                     provider_ids_returned, reasoning_text)
                VALUES
                    (:customer_id, :raw_query, :vehicle_id, :vehicle_hint,
                     :inferred_causes, :inferred_categories,
                     :provider_ids, :reasoning_text)
                RETURNING id
            """),
            {
                "customer_id": customer_id,
                "raw_query": raw_query,
                "vehicle_id": vehicle_id,
                "vehicle_hint": vehicle_hint,
                "inferred_causes": inferred_causes,
                "inferred_categories": inferred_categories,
                "provider_ids": provider_ids,
                "reasoning_text": reasoning_text,
            },
        )
        row = result.fetchone()
        await db.commit()
        return row[0] if row else None
    except Exception as e:
        logger.warning("Failed to save search session: %s", e)
        return None
