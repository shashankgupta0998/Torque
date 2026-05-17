"""011 — MOD-029 knowledge ingestion gate tables (SPECS §19.7, ARCH-028).

knowledge_sources, knowledge_items, expert_curation_log.

Revision ID: 011
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP

revision = "011"
down_revision = "010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "knowledge_sources",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("source_type", sa.String(30), nullable=False),
        sa.Column("trust_tier", sa.String(20), nullable=False),
        sa.Column(
            "created_at", TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"), nullable=False,
        ),
        sa.CheckConstraint(
            "source_type IN ('manufacturer','owner_community','torqe_data','editorial')",
            name="ck_knowledge_sources_type",
        ),
        sa.CheckConstraint(
            "trust_tier IN ('gold','high','baseline','low')",
            name="ck_knowledge_sources_tier",
        ),
    )

    op.create_table(
        "knowledge_items",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "source_id", sa.Integer,
            sa.ForeignKey("knowledge_sources.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("claim_type", sa.String(20), nullable=False),
        sa.Column("trust_tier", sa.String(20), nullable=False),
        sa.Column("make", sa.String(100), nullable=True),
        sa.Column("model", sa.String(100), nullable=True),
        sa.Column("year", sa.Integer, nullable=True),
        sa.Column(
            "ingestion_status", sa.String(20),
            server_default="pending", nullable=False,
        ),
        sa.Column(
            "classifier_flags", JSONB,
            server_default=sa.text("'[]'::jsonb"), nullable=False,
        ),
        sa.Column(
            "approved_by", sa.Integer,
            sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
        ),
        sa.Column("approved_at", TIMESTAMP(timezone=True), nullable=True),
        sa.Column(
            "created_at", TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"), nullable=False,
        ),
        sa.CheckConstraint(
            "claim_type IN ('spec','reliability','cost','subjective','marketing')",
            name="ck_knowledge_items_claim_type",
        ),
        sa.CheckConstraint(
            "trust_tier IN ('gold','high','baseline','low')",
            name="ck_knowledge_items_tier",
        ),
        sa.CheckConstraint(
            "ingestion_status IN ('pending','approved','rejected')",
            name="ck_knowledge_items_status",
        ),
    )
    op.create_index("idx_knowledge_items_status", "knowledge_items", ["ingestion_status"])
    op.create_index(
        "idx_knowledge_items_scope", "knowledge_items", ["make", "model", "year"]
    )

    op.create_table(
        "expert_curation_log",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "expert_id", sa.Integer,
            sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
        ),
        sa.Column("action", sa.String(30), nullable=False),
        sa.Column("entity_type", sa.String(30), nullable=False),
        sa.Column("entity_id", sa.Integer, nullable=False),
        sa.Column("note", sa.Text, nullable=True),
        sa.Column(
            "created_at", TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"), nullable=False,
        ),
        sa.CheckConstraint(
            "action IN ('rule_create','rule_edit','rule_retire',"
            "'knowledge_approve','knowledge_reject')",
            name="ck_expert_curation_log_action",
        ),
    )
    op.create_index(
        "idx_expert_curation_log_expert", "expert_curation_log", ["expert_id"]
    )


def downgrade() -> None:
    op.drop_table("expert_curation_log")
    op.drop_table("knowledge_items")
    op.drop_table("knowledge_sources")
