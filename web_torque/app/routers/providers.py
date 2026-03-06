"""
Provider discovery router — MOD-010, MOD-022, SPECS §4.7.

Public endpoints for browsing providers, services, and slot availability.
AI-powered search endpoint for customer portal (MOD-022).

BR-RANK-003: Final sort uses ranking_score × proximity_weight.
BR-RANK-007: Tie-break: review_count DESC, then created_at ASC.
§6.13: GET /providers rate limited: 60 req / IP / minute.
§6.5 (MOD-022): POST /providers/ai-search — 10 req / user / minute.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.errors import AppException
from app.core.redis import redis_client
from app.dependencies.auth import get_current_user
from app.dependencies.rate_limit import rate_limit, rate_limit_user
from app.models.provider import ServiceProvider
from app.models.service import Service, ServiceCategory
from app.models.user import User
from app.repositories import provider_repo, service_repo
from app.schemas.common import PaginatedResponse, PaginationMeta
from app.schemas.discovery import (
    AISearchRequest,
    AISearchResponse as AISearchResponseSchema,
    ProviderDetailPublic,
    ProviderSearchResult,
    TimeSlot,
)
from app.schemas.service import ServiceListing
from app.services import ranking_service, slot_service

IST = ZoneInfo("Asia/Kolkata")

router = APIRouter(tags=["Discovery"])


# ── Provider search (§4.7) ───────────────────────────────────────────


@router.get(
    "/providers",
    response_model=PaginatedResponse,
    dependencies=[Depends(rate_limit("providers_search", 60, 60))],
)
async def search_providers(
    city: str | None = Query(None),
    query: str | None = Query(None),
    service_type: str | None = Query(None),
    min_rating: float | None = Query(None, ge=0, le=5),
    vehicle_type: str | None = Query(None),
    available_today: bool = Query(False),
    available_this_week: bool = Query(False),
    lat: float | None = Query(None, ge=-90, le=90),
    lng: float | None = Query(None, ge=-180, le=180),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    """GET /providers — search and list providers.

    Public endpoint (no auth required). Rate limited: 60 req/IP/min.
    Filters: city, free-text query, service_type, min_rating, vehicle_type,
             available_today, available_this_week.
    Sorting: ranking_score with optional proximity boost.
    """
    # Build base query — only active providers with active invoice status
    base_filter = and_(
        ServiceProvider.status == "active",
        ServiceProvider.invoice_status == "active",
    )

    # Apply filters
    filters = [base_filter]

    if city:
        filters.append(func.lower(ServiceProvider.city) == city.lower())

    if query:
        # Free-text search on business_name
        search_term = f"%{query}%"
        filters.append(ServiceProvider.business_name.ilike(search_term))

    if min_rating is not None:
        filters.append(ServiceProvider.rating_score >= min_rating)

    # Service type filter — join with services/categories
    if service_type or vehicle_type:
        service_filters = [Service.status == "active"]
        if vehicle_type:
            service_filters.append(
                Service.vehicle_types.in_([vehicle_type, "both", None])
            )

        if service_type:
            # Join through category
            service_subq = (
                select(Service.provider_id)
                .join(ServiceCategory, Service.category_id == ServiceCategory.id)
                .where(
                    and_(
                        *service_filters,
                        func.lower(ServiceCategory.name) == service_type.lower(),
                    )
                )
                .distinct()
            )
        else:
            service_subq = (
                select(Service.provider_id)
                .where(and_(*service_filters))
                .distinct()
            )

        filters.append(ServiceProvider.id.in_(service_subq))

    # Availability filters — exclude providers with no open slots today/this week.
    # We filter by working_hours and blocked_dates to exclude definitely-closed
    # providers. Full slot availability (considering bookings) is computed per-provider
    # via slot_service and would be too expensive at search time for all providers.
    if available_today:
        now_ist = datetime.now(IST)
        today_str = now_ist.strftime("%Y-%m-%d")
        day_name = now_ist.strftime("%a").lower()

        # Exclude providers whose blocked_dates include today
        # and providers with no working hours for today's day
        # JSONB containment: blocked_dates @> '["2026-03-05"]'
        filters.append(
            ~ServiceProvider.blocked_dates.contains([today_str])
        )
        # Check that working_hours has an entry for today's day
        filters.append(
            ServiceProvider.working_hours[day_name].isnot(None)
        )

    if available_this_week and not available_today:
        # Exclude providers that have no working hours at all
        filters.append(ServiceProvider.working_hours.isnot(None))

    # Count total
    count_query = select(func.count(ServiceProvider.id)).where(and_(*filters))
    total_result = await db.execute(count_query)
    total = total_result.scalar() or 0

    # Fetch providers with ordering
    # BR-RANK-003: Sort by ranking_score DESC
    # BR-RANK-007: Tie-break: review_count DESC, then created_at ASC
    offset = (page - 1) * page_size
    providers_query = (
        select(ServiceProvider)
        .where(and_(*filters))
        .order_by(
            ServiceProvider.ranking_score.desc(),
            ServiceProvider.review_count.desc(),
            ServiceProvider.created_at.asc(),
        )
        .limit(page_size)
        .offset(offset)
    )

    result = await db.execute(providers_query)
    providers = result.scalars().all()

    # Build response with optional distance calculation
    # NOTE: When lat/lng are provided, proximity-based re-ranking happens
    # within each page of results. Cross-page ordering may not be perfectly
    # consistent with full proximity ranking (known MVP limitation — full
    # haversine sort in SQL would require PostGIS or a computed column).
    results = []
    for p in providers:
        distance = None
        if lat is not None and lng is not None and p.lat and p.lng:
            distance = ranking_service.haversine_km(
                lat, lng, float(p.lat), float(p.lng)
            )

        item = ProviderSearchResult(
            id=p.id,
            business_name=p.business_name,
            address=p.address,
            city=p.city,
            lat=p.lat,
            lng=p.lng,
            description=p.description,
            photos=p.photos,
            bay_count=p.bay_count,
            pickup_enabled=p.pickup_enabled,
            pickup_radius_km=p.pickup_radius_km,
            rating_score=p.rating_score,
            review_count=p.review_count,
            ranking_score=p.ranking_score,
            distance_km=round(distance, 2) if distance is not None else None,
            status=p.status,
            created_at=p.created_at,
        )
        results.append(item)

    # If proximity data is available, re-sort within page by final score
    if lat is not None and lng is not None:
        results.sort(
            key=lambda r: ranking_service.compute_final_score(
                r.ranking_score,
                r.distance_km,
            ),
            reverse=True,
        )

    total_pages = (total + page_size - 1) // page_size if total > 0 else 0

    return PaginatedResponse(
        data=[r.model_dump() for r in results],
        meta=PaginationMeta(
            page=page,
            page_size=page_size,
            total=total,
            total_pages=total_pages,
        ),
    )


# ── Single provider detail ──────────────────────────────────────────


@router.get(
    "/providers/{provider_id}",
    response_model=ProviderDetailPublic,
)
async def get_provider(
    provider_id: int,
    db: AsyncSession = Depends(get_db),
):
    """GET /providers/{id} — get public provider profile.

    Public endpoint (no auth required).
    Returns full public profile including working hours and blocked dates.
    """
    provider = await provider_repo.get_by_id(db, provider_id)
    if provider is None or provider.status != "active":
        raise AppException(404, "NOT_FOUND", "Provider not found")

    return ProviderDetailPublic.model_validate(provider)


# ── Provider services (public) ──────────────────────────────────────


@router.get(
    "/providers/{provider_id}/services",
    response_model=list[ServiceListing],
)
async def get_provider_services(
    provider_id: int,
    db: AsyncSession = Depends(get_db),
):
    """GET /providers/{id}/services — list active services for a provider.

    Public endpoint (no auth required).
    Only returns active services.
    """
    provider = await provider_repo.get_by_id(db, provider_id)
    if provider is None or provider.status != "active":
        raise AppException(404, "NOT_FOUND", "Provider not found")

    services = await service_repo.get_provider_services(
        db, provider_id, status="active"
    )

    results = []
    for s in services:
        # Eagerly load category name
        category = await service_repo.get_category_by_id(db, s.category_id)
        results.append(
            ServiceListing(
                id=s.id,
                provider_id=s.provider_id,
                category_id=s.category_id,
                category_name=category.name if category else None,
                name=s.name,
                description=s.description,
                price=s.price,
                estimated_duration_mins=s.estimated_duration_mins,
                vehicle_types=s.vehicle_types,
                status=s.status,
                created_at=s.created_at,
            )
        )

    return results


# ── Slot availability ────────────────────────────────────────────────


@router.get(
    "/providers/{provider_id}/slots",
    response_model=list[TimeSlot],
)
async def get_provider_slots(
    provider_id: int,
    date: str = Query(..., description="Date in YYYY-MM-DD format"),
    db: AsyncSession = Depends(get_db),
):
    """GET /providers/{id}/slots — get available time slots.

    Public endpoint (no auth required).
    SPECS §4.7: computed on-the-fly from working hours + bookings.
    BR-SLOT-001: No Slots table — computed dynamically.
    """
    slots = await slot_service.get_available_slots(
        provider_id=provider_id,
        date_str=date,
        db=db,
        r=redis_client,
    )

    return [TimeSlot(**s) for s in slots]


# ── AI-Powered Search (MOD-022, §6.5) ────────────────────────────────


@router.post(
    "/providers/ai-search",
    response_model=AISearchResponseSchema,
    dependencies=[Depends(rate_limit_user("ai_search", 10, 60))],
)
async def ai_search_providers(
    body: AISearchRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """POST /providers/ai-search — AI-powered natural language search.

    MOD-022: Customer-only endpoint. Accepts a natural language query,
    parses intent, optionally runs web search for vague queries,
    retrieves semantically relevant reviews, and returns ranked
    providers with optional AI summaries and reasoning.

    Rate limited: 10 req / user / minute (AC-AISEARCH-014).
    """
    if user.role != "customer":
        raise AppException(403, "FORBIDDEN", "AI search is only available for customers")

    # Validate: must have either vehicle_id or vehicle_hint or neither
    if body.query.strip() == "":
        raise AppException(400, "BAD_REQUEST", "Could you describe what's wrong with your vehicle?")

    from app.rag.search_service import ai_search

    result = await ai_search(
        db=db,
        customer_id=user.id,
        query=body.query,
        vehicle_id=body.vehicle_id,
        vehicle_hint=body.vehicle_hint,
        city=body.city,
    )

    return AISearchResponseSchema(
        providers=[
            {
                "id": p["id"],
                "name": p["name"],
                "rating": p["rating"],
                "distance_km": p.get("distance_km"),
                "services": p.get("services", []),
                "ai_summary": p.get("ai_summary"),
                "has_ai_summary": p.get("has_ai_summary", False),
            }
            for p in result["providers"]
        ],
        reasoning=result.get("reasoning"),
        show_reasoning=result.get("show_reasoning", False),
        fallback_used=result.get("fallback_used", False),
        search_session_id=result.get("search_session_id"),
    )
