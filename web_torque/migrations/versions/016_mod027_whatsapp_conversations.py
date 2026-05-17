"""016 — MOD-027 whatsapp_conversations table (SPECS §19.5, ARCH-024).

One row per customer: WhatsApp opt-in state and the 24-hour customer-service
window. `window_expires_at` in the future means a free-form message may be
sent; otherwise a pre-approved template must be used.

Revision ID: 016
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import TIMESTAMP

revision = "016"
down_revision = "015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "whatsapp_conversations",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "customer_id", sa.Integer,
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False, unique=True,
        ),
        sa.Column("wa_phone", sa.String(20), nullable=False),
        sa.Column(
            "opted_in", sa.Boolean,
            server_default=sa.text("false"), nullable=False,
        ),
        sa.Column("opted_in_at", TIMESTAMP(timezone=True), nullable=True),
        sa.Column("last_inbound_at", TIMESTAMP(timezone=True), nullable=True),
        sa.Column("window_expires_at", TIMESTAMP(timezone=True), nullable=True),
        sa.Column(
            "created_at", TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"), nullable=False,
        ),
    )
    op.create_index(
        "idx_whatsapp_conversations_wa_phone",
        "whatsapp_conversations", ["wa_phone"],
    )


def downgrade() -> None:
    op.drop_table("whatsapp_conversations")
