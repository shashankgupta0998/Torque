"""013 — MOD-025 maintenance status thresholds (SPECS §19.3, BR-MAINT-005).

Seeds the PlatformConfig keys the rules engine reads for due/due_soon banding.

Revision ID: 013
"""
from alembic import op

revision = "013"
down_revision = "012"
branch_labels = None
depends_on = None

_KEYS = ("maintenance_due_soon_km", "maintenance_due_soon_months")


def upgrade() -> None:
    op.execute(
        """
        INSERT INTO platform_config (key, value) VALUES
            ('maintenance_due_soon_km', '1000'),
            ('maintenance_due_soon_months', '1')
        ON CONFLICT (key) DO NOTHING
        """
    )


def downgrade() -> None:
    keys = ", ".join(f"'{k}'" for k in _KEYS)
    op.execute(f"DELETE FROM platform_config WHERE key IN ({keys})")
