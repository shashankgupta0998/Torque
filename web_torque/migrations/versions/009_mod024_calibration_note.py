"""009 — MOD-024 vehicle_usage.calibration_note column (SPECS §19.2, BR-USAGE-003).

Holds the gentle message shown to a customer when odometer calibration has
corrected their self-reported monthly-km estimate.

Revision ID: 009
"""
from alembic import op
import sqlalchemy as sa

revision = "009"
down_revision = "008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "vehicle_usage",
        sa.Column("calibration_note", sa.String(300), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("vehicle_usage", "calibration_note")
