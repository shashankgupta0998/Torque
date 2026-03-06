"""
Web searcher — MOD-022, §9.

Constructs targeted web search queries for vague vehicle issues,
retrieves results, and returns structured findings.

Results are cached in Redis for 24 hours per (make, model, year, symptom) key.
Dev mode: returns mock data when WEB_SEARCH_API_KEY is empty.
"""

from __future__ import annotations

import hashlib
import json
import logging
from typing import TypedDict

import httpx

from app.config import settings
from app.core.redis import redis_client

logger = logging.getLogger(__name__)


class WebSearchResult(TypedDict):
    likely_causes: list[str]
    recommended_services: list[str]
    source_urls: list[str]


async def search_vehicle_issue(
    make: str,
    model: str,
    year: int | str,
    symptom: str,
) -> WebSearchResult:
    """Search the web for common causes of the described vehicle issue.

    §9: Results are never shown raw to customer — they feed context_builder only.
    Cached in Redis for 24h per (make, model, year, symptom).
    If search fails or times out → returns empty result (AC-AISEARCH-011).
    """
    cache_key = _cache_key(make, model, str(year), symptom)

    # Check cache first
    cached = await redis_client.get(cache_key)
    if cached:
        try:
            return json.loads(cached)
        except (json.JSONDecodeError, TypeError):
            pass

    # Dev mode — return mock results
    if not settings.WEB_SEARCH_API_KEY:
        result = _mock_search(make, model, year, symptom)
        await _cache_result(cache_key, result)
        return result

    try:
        query = f"{make} {model} {year} {symptom} common causes repair"
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                settings.WEB_SEARCH_API_URL,
                headers={
                    "X-API-KEY": settings.WEB_SEARCH_API_KEY,
                    "Content-Type": "application/json",
                },
                json={"q": query, "num": 5},
            )
            resp.raise_for_status()
            data = resp.json()

        # Extract snippets and build structured response via LLM
        snippets = []
        source_urls = []
        for item in data.get("organic", [])[:5]:
            snippets.append(item.get("snippet", ""))
            source_urls.append(item.get("link", ""))

        result = await _extract_causes_from_snippets(
            make, model, year, symptom, snippets, source_urls
        )
        await _cache_result(cache_key, result)
        return result

    except Exception as e:
        # AC-AISEARCH-011: If web search fails → proceed without it
        logger.warning("Web search failed (non-blocking): %s", e)
        return WebSearchResult(likely_causes=[], recommended_services=[], source_urls=[])


async def _extract_causes_from_snippets(
    make: str,
    model: str,
    year: int | str,
    symptom: str,
    snippets: list[str],
    source_urls: list[str],
) -> WebSearchResult:
    """Use LLM to extract structured causes from web snippets."""
    if not settings.ANTHROPIC_API_KEY:
        return _mock_search(make, model, year, symptom)

    try:
        import anthropic

        client = anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)
        prompt = f"""Based on these web search snippets about "{make} {model} {year} {symptom}":

{chr(10).join(f'- {s}' for s in snippets if s)}

Extract:
1. likely_causes: list of 3-5 probable causes
2. recommended_services: list of service categories needed (e.g., "engine diagnostic", "brake service")

Return ONLY a JSON object: {{"likely_causes": [...], "recommended_services": [...]}}"""

        message = await client.messages.create(
            model=settings.RAG_LLM_MODEL,
            max_tokens=400,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = message.content[0].text.strip()
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[1] if "\n" in raw else raw[3:]
            raw = raw.rsplit("```", 1)[0]

        parsed = json.loads(raw)
        return WebSearchResult(
            likely_causes=parsed.get("likely_causes", []),
            recommended_services=parsed.get("recommended_services", []),
            source_urls=source_urls,
        )
    except Exception as e:
        logger.warning("LLM extraction failed: %s", e)
        return WebSearchResult(likely_causes=[], recommended_services=[], source_urls=source_urls)


def _mock_search(
    make: str, model: str, year: int | str, symptom: str
) -> WebSearchResult:
    """Dev mode mock — returns plausible causes based on symptom keywords."""
    s = symptom.lower()

    cause_map: dict[str, tuple[list[str], list[str]]] = {
        "noise": (
            ["Worn timing chain", "Low engine oil pressure", "Loose heat shield"],
            ["engine diagnostic", "engine repair", "oil change"],
        ),
        "brake": (
            ["Worn brake pads", "Warped brake rotors", "Low brake fluid"],
            ["brake service"],
        ),
        "ac": (
            ["Low refrigerant", "Faulty compressor", "Clogged condenser"],
            ["ac service"],
        ),
        "vibrat": (
            ["Unbalanced wheels", "Worn engine mounts", "Misaligned wheels"],
            ["wheel alignment", "suspension", "engine diagnostic"],
        ),
        "start": (
            ["Dead battery", "Faulty starter motor", "Fuel pump failure"],
            ["battery replacement", "electrical", "engine diagnostic"],
        ),
        "smoke": (
            ["Oil leak onto exhaust", "Head gasket failure", "Worn piston rings"],
            ["engine diagnostic", "engine repair"],
        ),
        "leak": (
            ["Coolant hose leak", "Oil pan gasket failure", "Transmission fluid leak"],
            ["engine diagnostic", "general service"],
        ),
    }

    for keyword, (causes, services) in cause_map.items():
        if keyword in s:
            return WebSearchResult(
                likely_causes=causes,
                recommended_services=services,
                source_urls=[],
            )

    return WebSearchResult(
        likely_causes=["General wear and tear", "Component degradation"],
        recommended_services=["general service", "engine diagnostic"],
        source_urls=[],
    )


def _cache_key(make: str, model: str, year: str, symptom: str) -> str:
    """Build Redis cache key for web search results."""
    raw = f"rag:web:{make}:{model}:{year}:{symptom}".lower()
    h = hashlib.md5(raw.encode()).hexdigest()[:12]
    return f"rag:web:{h}"


async def _cache_result(key: str, result: WebSearchResult) -> None:
    """Cache web search result in Redis."""
    try:
        await redis_client.set(key, json.dumps(result), ex=settings.RAG_SEARCH_CACHE_TTL)
    except Exception as e:
        logger.warning("Failed to cache web search result: %s", e)
