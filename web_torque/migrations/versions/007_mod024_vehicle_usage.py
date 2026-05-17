"""007 — MOD-024 vehicle_usage table (SPECS §19.2).

One row per vehicle: the driving profile.

Revision ID: 007
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import TIMESTAMP

revision = "007"
down_revision = "006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "vehicle_usage",
        sa.Column(
            "vehicle_id",
            sa.Integer,
            sa.ForeignKey("vehicles.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("terrain_profile", sa.String(20), nullable=False),
        sa.Column("monthly_km_band", sa.String(20), nullable=False),
        sa.Column("trip_pattern", sa.String(50), nullable=True),
        sa.Column("use_type", sa.String(50), nullable=True),
        sa.Column(
            "profile_source",
            sa.String(20),
            nullable=False,
            server_default="registration",
        ),
        sa.Column(
            "profile_updated_at",
            TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "terrain_profile IN ('city','highway','mixed','rough')",
            name="ck_vehicle_usage_terrain",
        ),
        sa.CheckConstraint(
            "monthly_km_band IN ('lt_500','500_1500','1500_3000','gt_3000')",
            name="ck_vehicle_usage_km_band",
        ),
        sa.CheckConstraint(
            "profile_source IN ('registration','buddy_agent')",
            name="ck_vehicle_usage_source",
        ),
    )


def downgrade() -> None:
    op.drop_table("vehicle_usage")
