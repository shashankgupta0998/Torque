"""Add must_change_password to users table.

HDQ-023: BR-AUTH-007 requires tracking auto-generated passwords
for provider staff and driver accounts. When True, the auth
dependency returns 403 PASSWORD_CHANGE_REQUIRED until the user
changes their password via POST /auth/change-password.

Revision ID: 002
Revises: 001
Create Date: 2025-01-01 00:00:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "002"
down_revision = "001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "must_change_password",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )


def downgrade() -> None:
    op.drop_column("users", "must_change_password")
