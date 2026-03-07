"""
004 — MOD-023 DB tables (vehicle_documents, scrape pipeline, chat, memory)

Creates:
  - vehicle_documents table (knowledge base for Vehicle Maintenance Agent)
  - scrape_sources table (URLs to scrape per vehicle per source)
  - scrape_fingerprints table (SHA-256 content hashes for dedup)
  - scrape_approval_queue table (admin review before merge)
  - chat_sessions table (Agent spec §7.1)
  - customer_memory table (cross-session memory, Agent spec §7.2)

Revision ID: 004
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP


revision = "004"
down_revision = "003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── vehicle_documents — knowledge base for the agent ─────────────
    op.create_table(
        "vehicle_documents",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("make", sa.String(100), nullable=False),
        sa.Column("model", sa.String(100), nullable=False),
        sa.Column("year", sa.Integer, nullable=True),  # NULL for Type B (general) docs
        sa.Column("fuel_type", sa.String(50), nullable=True),
        sa.Column(
            "doc_type",
            sa.String(10),
            nullable=False,
            server_default="type_a",
        ),
        sa.Column("content", JSONB, nullable=False),  # full vehicle data JSON
        sa.Column(
            "status",
            sa.String(20),
            nullable=False,
            server_default="active",
        ),
        sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("1")),
        sa.Column(
            "created_at",
            TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "doc_type IN ('type_a','type_b')",
            name="ck_vehicle_documents_doc_type",
        ),
        sa.CheckConstraint(
            "status IN ('active','archived')",
            name="ck_vehicle_documents_status",
        ),
    )

    # Unique constraint — make + model + year + fuel_type (TASK-V1.1-003)
    # NULLs in year/fuel_type are treated as distinct by PostgreSQL,
    # so we also create a partial unique index for Type B docs (year IS NULL).
    op.create_unique_constraint(
        "uq_vehicle_documents_identity",
        "vehicle_documents",
        ["make", "model", "year", "fuel_type"],
    )
    op.create_index(
        "idx_vehicle_documents_lookup",
        "vehicle_documents",
        ["make", "model", "year", "status"],
    )
    op.create_index(
        "idx_vehicle_documents_type_b",
        "vehicle_documents",
        ["make", "model", "status"],
        postgresql_where=sa.text("year IS NULL"),
    )

    # ── scrape_sources — URLs to scrape for each vehicle ─────────────
    op.create_table(
        "scrape_sources",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("make", sa.String(100), nullable=False),
        sa.Column("model", sa.String(100), nullable=False),
        sa.Column("year", sa.Integer, nullable=True),
        sa.Column("fuel_type", sa.String(50), nullable=True),
        sa.Column(
            "source_type",
            sa.String(50),
            nullable=False,
        ),
        sa.Column("url", sa.Text, nullable=False),
        sa.Column("is_active", sa.Boolean, server_default=sa.text("TRUE"), nullable=False),
        sa.Column("last_scraped_at", TIMESTAMP(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "source_type IN ('manufacturer','carwale','zigwheels','teambhp')",
            name="ck_scrape_sources_source_type",
        ),
    )

    op.create_index(
        "idx_scrape_sources_vehicle",
        "scrape_sources",
        ["make", "model", "year"],
    )
    op.create_index(
        "idx_scrape_sources_active",
        "scrape_sources",
        ["is_active", "source_type"],
    )

    # ── scrape_fingerprints — SHA-256 hashes for dedup ───────────────
    op.create_table(
        "scrape_fingerprints",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "source_id",
            sa.Integer,
            sa.ForeignKey("scrape_sources.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("content_hash", sa.String(64), nullable=False),  # SHA-256 hex
        sa.Column("raw_content", sa.Text, nullable=True),
        sa.Column(
            "scraped_at",
            TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
    )

    op.create_index(
        "idx_scrape_fingerprints_source",
        "scrape_fingerprints",
        ["source_id", "scraped_at"],
    )
    op.create_index(
        "idx_scrape_fingerprints_hash",
        "scrape_fingerprints",
        ["source_id", "content_hash"],
    )

    # ── scrape_approval_queue — admin review before merge ────────────
    op.create_table(
        "scrape_approval_queue",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "vehicle_document_id",
            sa.Integer,
            sa.ForeignKey("vehicle_documents.id", ondelete="SET NULL"),
            nullable=True,  # NULL for brand new docs
        ),
        sa.Column(
            "source_id",
            sa.Integer,
            sa.ForeignKey("scrape_sources.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "fingerprint_id",
            sa.Integer,
            sa.ForeignKey("scrape_fingerprints.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("diff_data", JSONB, nullable=False),  # only changed fields
        sa.Column("full_data", JSONB, nullable=False),  # full scraped data
        sa.Column(
            "status",
            sa.String(20),
            nullable=False,
            server_default="pending",
        ),
        sa.Column("admin_notes", sa.Text, nullable=True),
        sa.Column(
            "reviewed_by",
            sa.Integer,
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("reviewed_at", TIMESTAMP(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('pending','approved','rejected')",
            name="ck_scrape_approval_queue_status",
        ),
    )

    op.create_index(
        "idx_scrape_approval_queue_status",
        "scrape_approval_queue",
        ["status"],
    )
    op.create_index(
        "idx_scrape_approval_queue_vehicle_doc",
        "scrape_approval_queue",
        ["vehicle_document_id"],
    )

    # ── chat_sessions — Agent spec §7.1 ──────────────────────────────
    op.create_table(
        "chat_sessions",
        sa.Column("id", sa.String(36), primary_key=True),  # UUID string
        sa.Column(
            "customer_id",
            sa.Integer,
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("vehicle_context", sa.String(200), nullable=True),
        sa.Column(
            "vehicle_id",
            sa.Integer,
            sa.ForeignKey("vehicles.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("messages", JSONB, server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column(
            "status",
            sa.String(20),
            nullable=False,
            server_default="active",
        ),
        sa.Column(
            "started_at",
            TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.Column(
            "last_active_at",
            TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.Column("ended_at", TIMESTAMP(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('active','ended','summarised')",
            name="ck_chat_sessions_status",
        ),
    )

    op.create_index("idx_chat_sessions_customer", "chat_sessions", ["customer_id"])
    op.create_index("idx_chat_sessions_status", "chat_sessions", ["status"])

    # ── customer_memory — cross-session memory, Agent spec §7.2 ─────
    op.create_table(
        "customer_memory",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "customer_id",
            sa.Integer,
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "session_id",
            sa.String(36),
            sa.ForeignKey("chat_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("summary", JSONB, nullable=False),
        sa.Column(
            "created_at",
            TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
    )

    op.create_index("idx_customer_memory_customer", "customer_memory", ["customer_id"])
    op.create_index("idx_customer_memory_session", "customer_memory", ["session_id"])


def downgrade() -> None:
    op.drop_table("customer_memory")
    op.drop_table("chat_sessions")
    op.drop_table("scrape_approval_queue")
    op.drop_table("scrape_fingerprints")
    op.drop_table("scrape_sources")
    op.drop_table("vehicle_documents")
