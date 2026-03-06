"""
003 — AI Search RAG tables (MOD-022)

Creates:
  - pgvector extension (if already installed by DBA)
  - rag_chunks table (embedded review chunks for semantic search)
  - search_sessions table (analytics for every AI search)

Note: In dev environments without pgvector, the embedding column uses
JSONB as fallback.  The review_retriever module detects dev mode and
uses keyword-based mock matching instead of cosine similarity.

Production: DBA must run `CREATE EXTENSION vector` as superuser before
running this migration to get vector column type and IVFFlat index.

Revision ID: 003
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP, ARRAY


revision = "003"
down_revision = "002"
branch_labels = None
depends_on = None


def _pgvector_loaded(connection) -> bool:
    """Check if pgvector extension is already loaded in the database."""
    result = connection.execute(
        sa.text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")
    )
    return result.fetchone() is not None


def upgrade() -> None:
    connection = op.get_bind()
    pgvector = _pgvector_loaded(connection)

    # ── rag_chunks — embedded review chunks for semantic search ────
    op.create_table(
        "rag_chunks",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("source_type", sa.String(50), nullable=False),  # 'review'
        sa.Column("source_id", sa.Integer, nullable=False),  # FK to reviews.id
        sa.Column(
            "provider_id",
            sa.Integer,
            sa.ForeignKey("service_providers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("content", sa.Text, nullable=False),
        # Dev fallback: JSONB when pgvector is not available
        sa.Column("embedding", JSONB, nullable=True),
        sa.Column("metadata", JSONB, server_default="{}"),
        sa.Column("created_at", TIMESTAMP(timezone=True), server_default=sa.text("NOW()"), nullable=False),
        sa.Column("updated_at", TIMESTAMP(timezone=True), server_default=sa.text("NOW()"), nullable=False),
    )

    if pgvector:
        # Upgrade column to real vector type
        op.execute(
            "ALTER TABLE rag_chunks ALTER COLUMN embedding "
            "TYPE vector(1536) USING embedding::vector(1536)"
        )
        op.execute(
            "CREATE INDEX rag_chunks_embedding_idx ON rag_chunks "
            "USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100)"
        )

    op.create_index("rag_chunks_provider_idx", "rag_chunks", ["provider_id"])
    op.create_index("rag_chunks_source_idx", "rag_chunks", ["source_type", "source_id"])

    # ── search_sessions — analytics per AI search ──────────────────
    op.create_table(
        "search_sessions",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "customer_id",
            sa.Integer,
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("raw_query", sa.Text, nullable=False),
        sa.Column(
            "vehicle_id",
            sa.Integer,
            sa.ForeignKey("vehicles.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("vehicle_hint", sa.String(200), nullable=True),
        sa.Column("inferred_causes", ARRAY(sa.Text), nullable=True),
        sa.Column("inferred_categories", ARRAY(sa.String(100)), nullable=True),
        sa.Column("provider_ids_returned", ARRAY(sa.Integer), nullable=True),
        sa.Column("reasoning_text", sa.Text, nullable=True),
        sa.Column("created_at", TIMESTAMP(timezone=True), server_default=sa.text("NOW()"), nullable=False),
    )

    op.create_index("search_sessions_customer_idx", "search_sessions", ["customer_id"])


def downgrade() -> None:
    op.drop_table("search_sessions")
    op.drop_table("rag_chunks")
    op.execute("DROP EXTENSION IF EXISTS vector")
