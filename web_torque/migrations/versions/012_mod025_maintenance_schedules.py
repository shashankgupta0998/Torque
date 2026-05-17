"""012 — MOD-025 maintenance_schedules table (SPECS §19.3).

Manufacturer baseline service schedules, Type A (make+model+year) and
Type B (year NULL).

Revision ID: 012
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import TIMESTAMP

revision = "012"
down_revision = "011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "maintenance_schedules",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("vehicle_type", sa.String(20), nullable=False),
        sa.Column("make", sa.String(100), nullable=False),
        sa.Column("model", sa.String(100), nullable=False),
        sa.Column("year", sa.Integer, nullable=True),
        sa.Column("task_code", sa.String(50), nullable=False),
        sa.Column("task_label", sa.String(150), nullable=False),
        sa.Column("normal_interval_km", sa.Integer, nullable=True),
        sa.Column("normal_interval_months", sa.Integer, nullable=True),
        sa.Column("severe_interval_km", sa.Integer, nullable=True),
        sa.Column("severe_interval_months", sa.Integer, nullable=True),
        sa.Column("typical_cost_min", sa.Numeric(12, 2), nullable=True),
        sa.Column("typical_cost_max", sa.Numeric(12, 2), nullable=True),
        sa.Column(
            "source_id", sa.Integer,
            sa.ForeignKey("knowledge_sources.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "created_at", TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"), nullable=False,
        ),
        sa.CheckConstraint(
            "vehicle_type IN ('car','two_wheeler')",
            name="ck_maintenance_schedules_vehicle_type",
        ),
    )
    op.create_index(
        "idx_maintenance_schedules_lookup",
        "maintenance_schedules",
        ["vehicle_type", "make", "model", "year"],
    )


def downgrade() -> None:
    op.drop_table("maintenance_schedules")
