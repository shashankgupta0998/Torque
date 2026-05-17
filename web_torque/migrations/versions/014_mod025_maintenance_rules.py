"""014 — MOD-025 maintenance_rules table (SPECS §19.3, ARCH-027).

Expert-authored override rules layered on top of the manufacturer baseline
(maintenance_schedules). Each row is one immutable version of a logical rule
keyed by (vehicle_type, make, model, year, task_code); an edit supersedes the
active row and inserts version+1.

Revision ID: 014
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import TIMESTAMP

revision = "014"
down_revision = "013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "maintenance_rules",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("vehicle_type", sa.String(20), nullable=False),
        sa.Column("make", sa.String(100), nullable=False),
        sa.Column("model", sa.String(100), nullable=False),
        sa.Column("year", sa.Integer, nullable=True),
        sa.Column("task_code", sa.String(50), nullable=False),
        sa.Column(
            "is_not_needed", sa.Boolean,
            server_default=sa.text("false"), nullable=False,
        ),
        sa.Column("override_interval_km", sa.Integer, nullable=True),
        sa.Column("override_interval_months", sa.Integer, nullable=True),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column(
            "status", sa.String(20),
            server_default="active", nullable=False,
        ),
        sa.Column(
            "created_by", sa.Integer,
            sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
        ),
        sa.Column(
            "created_at", TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"), nullable=False,
        ),
        sa.CheckConstraint(
            "vehicle_type IN ('car','two_wheeler')",
            name="ck_maintenance_rules_vehicle_type",
        ),
        sa.CheckConstraint(
            "status IN ('active','retired','superseded')",
            name="ck_maintenance_rules_status",
        ),
    )
    op.create_index(
        "idx_maintenance_rules_lookup",
        "maintenance_rules",
        ["vehicle_type", "make", "model", "status"],
    )


def downgrade() -> None:
    op.drop_table("maintenance_rules")
