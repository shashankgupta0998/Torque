"""
Review retriever — MOD-022, §6.3 + §5.

Semantic search on rag_chunks using pgvector cosine similarity.
Retrieves reviews most relevant to the customer's query/vehicle/issue.

Dev mode: When OPENAI_API_KEY is empty, returns mock review matches.
"""

from __future__ import annotations

import logging
from typing import TypedDict

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings

logger = logging.getLogger(__name__)


class RetrievedChunk(TypedDict):
    id: int
    source_id: int  # review ID
    provider_id: int
    content: str
    similarity: float
    metadata: dict  # make, model, service_category, rating


async def retrieve_relevant_reviews(
    db: AsyncSession,
    query_text: str,
    provider_ids: list[int] | None = None,
    top_k: int | None = None,
) -> list[RetrievedChunk]:
    """Retrieve semantically relevant review chunks using pgvector.

    Args:
        db: Database session
        query_text: The search query to embed and match against
        provider_ids: Optional list of provider IDs to filter (pre-filtered candidates)
        top_k: Number of results to return (defaults to RAG_TOP_K_CHUNKS)

    Returns:
        List of matching chunks sorted by similarity score DESC.
    """
    if top_k is None:
        top_k = settings.RAG_TOP_K_CHUNKS

    # Dev mode — return mock chunks
    if not settings.OPENAI_API_KEY:
        return _mock_retrieve(query_text, provider_ids, top_k)

    try:
        # Generate embedding for the query
        embedding = await _embed_text(query_text)
        if embedding is None:
            return []

        # Build pgvector cosine similarity query
        embedding_str = "[" + ",".join(str(v) for v in embedding) + "]"

        query = """
            SELECT id, source_id, provider_id, content, metadata,
                   1 - (embedding <=> :embedding::vector) as similarity
            FROM rag_chunks
            WHERE 1=1
        """
        params: dict = {"embedding": embedding_str, "top_k": top_k}

        if provider_ids:
            query += " AND provider_id = ANY(:provider_ids)"
            params["provider_ids"] = provider_ids

        query += """
            ORDER BY embedding <=> :embedding2::vector
            LIMIT :top_k
        """
        params["embedding2"] = embedding_str

        result = await db.execute(text(query), params)
        rows = result.fetchall()

        chunks = []
        for row in rows:
            chunks.append(
                RetrievedChunk(
                    id=row.id,
                    source_id=row.source_id,
                    provider_id=row.provider_id,
                    content=row.content,
                    similarity=float(row.similarity),
                    metadata=row.metadata or {},
                )
            )
        return chunks

    except Exception as e:
        logger.warning("Review retrieval failed: %s", e)
        return []


async def embed_text(text_content: str) -> list[float] | None:
    """Public wrapper for embedding text — used by both retriever and indexer."""
    return await _embed_text(text_content)


async def _embed_text(text_content: str) -> list[float] | None:
    """Generate embedding vector using OpenAI text-embedding-3-small."""
    if not settings.OPENAI_API_KEY:
        return None

    try:
        import openai

        client = openai.AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
        response = await client.embeddings.create(
            model=settings.RAG_EMBEDDING_MODEL,
            input=text_content,
            dimensions=settings.RAG_EMBEDDING_DIMENSIONS,
        )
        return response.data[0].embedding
    except Exception as e:
        logger.warning("Embedding generation failed: %s", e)
        return None


def _mock_retrieve(
    query_text: str,
    provider_ids: list[int] | None,
    top_k: int,
) -> list[RetrievedChunk]:
    """Dev mode — return mock review chunks matching keywords."""
    q = query_text.lower()

    mock_reviews = [
        {
            "content": "Great engine diagnostic work. They found the timing chain issue quickly.",
            "metadata": {"make": "Honda", "model": "City", "service_category": "engine diagnostic", "rating": 5},
            "keywords": ["engine", "noise", "diagnostic"],
        },
        {
            "content": "Excellent brake service. Replaced pads and rotors, car stops perfectly now.",
            "metadata": {"make": "Maruti", "model": "Swift", "service_category": "brake service", "rating": 5},
            "keywords": ["brake", "stop", "pad"],
        },
        {
            "content": "AC was blowing hot air. They recharged the gas and it's ice cold now.",
            "metadata": {"make": "Hyundai", "model": "Creta", "service_category": "ac service", "rating": 4},
            "keywords": ["ac", "cool", "air condition"],
        },
        {
            "content": "Very thorough general service. Changed oil, filters, and checked everything.",
            "metadata": {"make": "Toyota", "model": "Fortuner", "service_category": "general service", "rating": 5},
            "keywords": ["service", "oil", "general", "maintenance"],
        },
        {
            "content": "Fixed the suspension noise. Turns out the shock absorbers were worn out.",
            "metadata": {"make": "Honda", "model": "City", "service_category": "suspension", "rating": 4},
            "keywords": ["noise", "suspension", "shock", "vibrat"],
        },
        {
            "content": "Battery died suddenly. They replaced it within 30 minutes. Very fast service.",
            "metadata": {"make": "Maruti", "model": "Baleno", "service_category": "battery replacement", "rating": 5},
            "keywords": ["battery", "start", "dead"],
        },
    ]

    # Match reviews by keyword overlap
    matches = []
    for i, review in enumerate(mock_reviews):
        score = sum(1 for kw in review["keywords"] if kw in q) / max(len(review["keywords"]), 1)
        if score > 0:
            matches.append(
                RetrievedChunk(
                    id=i + 1,
                    source_id=i + 1,
                    provider_id=(i % 3) + 1 if not provider_ids else provider_ids[i % len(provider_ids)],
                    content=review["content"],
                    similarity=min(0.7 + score * 0.2, 0.95),
                    metadata=review["metadata"],
                )
            )

    # Sort by similarity descending
    matches.sort(key=lambda c: c["similarity"], reverse=True)
    return matches[:top_k]
