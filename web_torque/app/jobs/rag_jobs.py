"""
RAG indexing jobs — MOD-022, §6.4.

Celery tasks for embedding reviews into rag_chunks for semantic search.

index_reviews_for_rag():
  - Scheduled: nightly at 2 AM IST (20:30 UTC)
  - Finds all published reviews not yet in rag_chunks
  - Generates embedding via OpenAI text-embedding-3-small
  - Inserts into rag_chunks with metadata
  - Idempotent: safe to re-run

reindex_provider_reviews(provider_id):
  - Triggered: when a new review is submitted (MOD-015)
  - Re-embeds all published reviews for that provider
  - Upserts rag_chunks rows
"""

from __future__ import annotations

import asyncio
import json
import logging

from app.jobs.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="app.jobs.rag_jobs.index_reviews_for_rag")
def index_reviews_for_rag() -> dict:
    """Nightly job: embed all un-indexed published reviews into rag_chunks.

    Idempotent — skips reviews that already have entries in rag_chunks.
    """
    return asyncio.get_event_loop().run_until_complete(_index_reviews())


@celery_app.task(name="app.jobs.rag_jobs.reindex_provider_reviews")
def reindex_provider_reviews(provider_id: int) -> dict:
    """Re-embed all published reviews for a specific provider.

    Called after a new review is submitted.
    """
    return asyncio.get_event_loop().run_until_complete(_reindex_provider(provider_id))


async def _index_reviews() -> dict:
    """Async implementation of review indexing."""
    from sqlalchemy import text
    from app.core.database import async_session_factory
    from app.config import settings

    if not settings.OPENAI_API_KEY:
        logger.info("RAG indexing skipped: OPENAI_API_KEY not set (dev mode)")
        return {"status": "skipped", "reason": "dev_mode"}

    async with async_session_factory() as db:
        # Find reviews not yet indexed
        result = await db.execute(
            text("""
                SELECT r.id, r.reviewee_id, r.rating, r.comment,
                       r.reviewee_type
                FROM reviews r
                WHERE r.status = 'published'
                  AND r.comment IS NOT NULL
                  AND r.comment != ''
                  AND NOT EXISTS (
                    SELECT 1 FROM rag_chunks rc
                    WHERE rc.source_type = 'review'
                      AND rc.source_id = r.id
                  )
                ORDER BY r.created_at DESC
                LIMIT 500
            """)
        )
        reviews = result.fetchall()

        if not reviews:
            logger.info("No new reviews to index")
            return {"status": "ok", "indexed": 0}

        indexed = 0
        for review in reviews:
            try:
                success = await _embed_and_store_review(
                    db, review.id, review.reviewee_id,
                    review.rating, review.comment, review.reviewee_type,
                )
                if success:
                    indexed += 1
            except Exception as e:
                logger.warning("Failed to index review %d: %s", review.id, e)

        await db.commit()
        logger.info("Indexed %d new reviews into rag_chunks", indexed)
        return {"status": "ok", "indexed": indexed}


async def _reindex_provider(provider_id: int) -> dict:
    """Async implementation of provider re-indexing."""
    from sqlalchemy import text
    from app.core.database import async_session_factory
    from app.config import settings

    if not settings.OPENAI_API_KEY:
        return {"status": "skipped", "reason": "dev_mode"}

    async with async_session_factory() as db:
        # Delete existing chunks for this provider
        await db.execute(
            text("DELETE FROM rag_chunks WHERE provider_id = :pid"),
            {"pid": provider_id},
        )

        # Fetch all published reviews for provider
        result = await db.execute(
            text("""
                SELECT r.id, r.reviewee_id, r.rating, r.comment,
                       r.reviewee_type
                FROM reviews r
                WHERE r.reviewee_type = 'provider'
                  AND r.reviewee_id = :pid
                  AND r.status = 'published'
                  AND r.comment IS NOT NULL
                  AND r.comment != ''
            """),
            {"pid": provider_id},
        )
        reviews = result.fetchall()

        indexed = 0
        for review in reviews:
            try:
                success = await _embed_and_store_review(
                    db, review.id, review.reviewee_id,
                    review.rating, review.comment, review.reviewee_type,
                )
                if success:
                    indexed += 1
            except Exception as e:
                logger.warning("Failed to index review %d: %s", review.id, e)

        await db.commit()
        return {"status": "ok", "indexed": indexed, "provider_id": provider_id}


async def _embed_and_store_review(
    db,
    review_id: int,
    provider_id: int,
    rating: int,
    comment: str,
    reviewee_type: str,
) -> bool:
    """Embed a single review and store it in rag_chunks."""
    from sqlalchemy import text
    from app.rag.review_retriever import embed_text

    if reviewee_type != "provider":
        return False

    embedding = await embed_text(comment)
    if embedding is None:
        return False

    embedding_str = "[" + ",".join(str(v) for v in embedding) + "]"
    metadata = json.dumps({"rating": rating})

    await db.execute(
        text("""
            INSERT INTO rag_chunks (source_type, source_id, provider_id,
                                    content, embedding, metadata)
            VALUES ('review', :source_id, :provider_id,
                    :content, :embedding::vector, :metadata::jsonb)
            ON CONFLICT DO NOTHING
        """),
        {
            "source_id": review_id,
            "provider_id": provider_id,
            "content": comment,
            "embedding": embedding_str,
            "metadata": metadata,
        },
    )
    return True
