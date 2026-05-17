"""010 — MOD-029 add the `expert` role to the users.role CHECK (SPECS §2, §19.7).

Revision ID: 010
"""
from alembic import op

revision = "010"
down_revision = "009"
branch_labels = None
depends_on = None

_ROLES_WITH_EXPERT = (
    "role IN ('customer','provider_owner','provider_pricing_manager',"
    "'provider_operations_manager','driver','admin','expert')"
)
_ROLES_WITHOUT_EXPERT = (
    "role IN ('customer','provider_owner','provider_pricing_manager',"
    "'provider_operations_manager','driver','admin')"
)


def upgrade() -> None:
    op.drop_constraint("ck_users_role", "users", type_="check")
    op.create_check_constraint("ck_users_role", "users", _ROLES_WITH_EXPERT)


def downgrade() -> None:
    op.drop_constraint("ck_users_role", "users", type_="check")
    op.create_check_constraint("ck_users_role", "users", _ROLES_WITHOUT_EXPERT)
