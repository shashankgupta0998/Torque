"""015 — MOD-026 maintenance_insights table (SPECS §19.4, ARCH-021).

Per-vehicle proactive maintenance insights, precomputed by a scheduled Celery
job. The maintenance decision comes from the deterministic rules engine; the
recommendation/reason text is rendered by a cheap-tier model. Request handlers
read these rows — they never compute an insight live.

Revision ID: 015
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import TIMESTAMP

revision = "015"
down_revision = "014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "maintenance_insights",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "vehicle_id", sa.Integer,
            sa.ForeignKey("vehicles.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("task_code", sa.String(50), nullable=False),
        sa.Column("task_label", sa.String(150), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("schedule_variant", sa.String(20), nullable=False),
        sa.Column("recommendation", sa.Text, nullable=False),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("interval_km", sa.Integer, nullable=True),
        sa.Column("interval_months", sa.Integer, nullable=True),
        sa.Column(
            "generated_at", TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"), nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('due','due_soon','not_due','not_needed')",
            name="ck_maintenance_insights_status",
        ),
        sa.UniqueConstraint(
            "vehicle_id", "task_code", name="uq_maintenance_insights_vehicle_task"
        ),
    )
    op.create_index(
        "idx_maintenance_insights_vehicle", "maintenance_insights", ["vehicle_id"]
    )


def downgrade() -> None:
    op.drop_table("maintenance_insights")
