"""008 — MOD-024 odometer_readings table (SPECS §19.2, BR-USAGE-002).

Append-only odometer readings.

Revision ID: 008
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import TIMESTAMP

revision = "008"
down_revision = "007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "odometer_readings",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "vehicle_id",
            sa.Integer,
            sa.ForeignKey("vehicles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("reading_km", sa.Integer, nullable=False),
        sa.Column("source", sa.String(20), nullable=False),
        sa.Column(
            "booking_id",
            sa.Integer,
            sa.ForeignKey("bookings.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "recorded_at",
            TIMESTAMP(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "source IN ('service_visit','self_report','buddy_agent')",
            name="ck_odometer_readings_source",
        ),
        sa.CheckConstraint("reading_km >= 0", name="ck_odometer_readings_km"),
    )
    op.create_index(
        "idx_odometer_readings_vehicle", "odometer_readings", ["vehicle_id"]
    )
    op.create_index(
        "idx_odometer_readings_booking", "odometer_readings", ["booking_id"]
    )


def downgrade() -> None:
    op.drop_table("odometer_readings")
