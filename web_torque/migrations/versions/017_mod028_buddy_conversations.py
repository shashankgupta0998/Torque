"""017 — MOD-028 buddy_conversations table (SPECS §19.6).

Persists the buddy conversation engine's state per customer. A partial unique
index enforces at most one OPEN buddy conversation per customer at a time.

Revision ID: 017
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP

revision = "017"
down_revision = "016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "buddy_conversations",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "customer_id", sa.Integer,
            sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column(
            "vehicle_id", sa.Integer,
            sa.ForeignKey("vehicles.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column(
            "status", sa.String(20),
            server_default="open", nullable=False,
        ),
        sa.Column("state", JSONB, nullable=False),
        sa.Column(
            "started_at", TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"), nullable=False,
        ),
        sa.Column("completed_at", TIMESTAMP(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('open','completed')",
            name="ck_buddy_conversations_status",
        ),
    )
    # At most one open buddy conversation per customer (AC4).
    op.create_index(
        "uq_buddy_conversations_open_per_customer",
        "buddy_conversations", ["customer_id"],
        unique=True, postgresql_where=sa.text("status = 'open'"),
    )


def downgrade() -> None:
    op.drop_table("buddy_conversations")
