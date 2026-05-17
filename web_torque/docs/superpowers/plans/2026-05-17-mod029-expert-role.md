# MOD-029 — Expert Role + RBAC — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add the independent `expert` role with its RBAC dependency and a protected `/expert` route namespace, so an expert can authenticate and reach expert-only routes while every other role is forbidden.

**Architecture:** Per SPECS §19.7, §2 and ARCH-027, the `expert` role is an independent automotive expert — no servicing income, not a provider sub-role — who will own the maintenance rules and gate scraped knowledge. This issue stands up the role itself: `expert` is added to the `users.role` CHECK constraint; a named `require_expert` RBAC dependency is added; a new `app/routers/expert.py` exposes the protected `/expert` namespace with a stub section endpoint. The expert's actual curation tools (the queue, rule editing) arrive with issue #14 and later — and the Expert *section UI* inside the Admin portal lands then too, alongside real content.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy async, Alembic, pytest.

**Covers:** GitHub issue #13 (MOD-029: Expert role + RBAC + Admin portal section) — the role, the RBAC dependency, the protected route namespace, and the RBAC-matrix documentation.

**Scope note:** Backend only, and purely additive — it changes no existing behaviour. The visible Expert *section* in the Admin-portal frontend is intentionally deferred to land with issue #14 (knowledge curation), when the section has real content and the expert login-routing can be designed and verified as one coherent change.

---

### Task 1: Add the `expert` role to the role constraint

**Files:**
- Modify: `web_torque/app/models/user.py`
- Create: `web_torque/migrations/versions/010_mod029_expert_role.py`

The `users.role` CHECK constraint enumerates the valid roles. It lives both in the `User` model `__table_args__` (the test harness builds the schema from this) and in migration `001` (real deployments). Both must gain `expert`.

- [ ] **Step 1: Add `expert` to the model's role CHECK**

In `web_torque/app/models/user.py`, in the `User.__table_args__`, change the `ck_users_role` constraint:

```python
        CheckConstraint(
            "role IN ('customer','provider_owner','provider_pricing_manager',"
            "'provider_operations_manager','driver','admin','expert')",
            name="ck_users_role",
        ),
```

(only `,'expert'` is added before the closing paren of the role list — the `'provider_operations_manager','driver','admin'` line gains `,'expert'`).

- [ ] **Step 2: Create the migration**

Create `web_torque/migrations/versions/010_mod029_expert_role.py`:

```python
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
```

- [ ] **Step 3: Verify**

Run:
```
cd web_torque && python3 -c "import ast; ast.parse(open('migrations/versions/010_mod029_expert_role.py').read()); print('migration OK')"
cd web_torque && python3 -m pytest -q
```
Expected: `migration OK`, full suite green (112, unchanged). The `kyc_status` CHECK already maps any non-`customer`/`driver` role (so `expert`) to `kyc_status IS NULL` — no change needed there.

- [ ] **Step 4: Commit**

```bash
cd web_torque && git add app/models/user.py migrations/versions/010_mod029_expert_role.py
git commit -m "feat: add the expert role to the users.role constraint (MOD-029)"
```

---

### Task 2: `require_expert` dependency + the `/expert` route namespace

**Files:**
- Modify: `web_torque/app/dependencies/auth.py`
- Create: `web_torque/app/routers/expert.py`
- Modify: `web_torque/app/main.py`
- Modify: `web_torque/CLAUDE.md` (the RBAC Summary in Part 11)
- Create: `web_torque/tests/test_expert_role.py`

- [ ] **Step 1: Add the `require_expert` dependency**

In `web_torque/app/dependencies/auth.py`, after the `require_role` factory definition, add a named dependency:

```python
# MOD-029: the independent expert role (SPECS §19.7, ARCH-027)
require_expert = require_role("expert")
```

- [ ] **Step 2: Create the `/expert` router**

Create `web_torque/app/routers/expert.py`:

```python
"""Expert router — MOD-029 (SPECS §19.7).

The protected `/expert` namespace for the independent expert role. This issue
stands up the namespace with a stub section endpoint; the curation queue and
maintenance-rule tools arrive with later MOD-029 issues.
"""
from fastapi import APIRouter, Depends

from app.dependencies.auth import require_expert
from app.models.user import User

router = APIRouter(tags=["Expert"])


@router.get("/expert/section")
async def expert_section(user: User = Depends(require_expert)):
    """GET /expert/section — the expert's landing section.

    Stub: confirms the authenticated user is an expert and names the tools
    that later MOD-029 issues will fill in.
    """
    return {
        "role": "expert",
        "section": "expert_curation",
        "tools": ["knowledge_curation_queue", "maintenance_rules"],
        "status": "stub",
    }
```

- [ ] **Step 3: Register the router in `web_torque/app/main.py`**

Add the import alongside the other router imports:
```python
from app.routers.expert import router as expert_router
```
Add the registration alongside the other `include_router` calls:
```python
app.include_router(expert_router, prefix="/api/v1")
```

- [ ] **Step 4: Document the role in the RBAC matrix**

In `web_torque/CLAUDE.md`, Part 11 "RBAC Summary" code block lists the role dependencies. Add a line for the expert role, after `require_admin`:

```python
require_expert          # role = expert (independent expert — MOD-029, no servicing income)
```

- [ ] **Step 5: Write the tests**

Create `web_torque/tests/test_expert_role.py`:

```python
"""Tests for the MOD-029 expert role + RBAC (SPECS §19.7, §2)."""
import pytest_asyncio

from app.dependencies.auth import get_current_user
from app.main import app
from app.models.user import User

_SECTION = "/api/v1/expert/section"


async def _make_user(db, role, email):
    """Persist a user of the given role (kyc_status omitted — NULL for
    non-customer/driver roles, per the kyc_status CHECK)."""
    user = User(
        name=f"{role} user", email=email, phone="9400000001",
        password_hash="x", role=role, status="active",
    )
    db.add(user)
    await db.flush()
    return user


@pytest_asyncio.fixture
async def act_as(client):
    """Helper: override get_current_user to act as a given user."""
    def _as(user):
        app.dependency_overrides[get_current_user] = lambda: user
        return client

    yield _as
    app.dependency_overrides.pop(get_current_user, None)


async def test_expert_role_can_be_persisted(db):
    # AC: the expert role exists — the users.role CHECK admits it
    expert = await _make_user(db, "expert", "expert1@test.com")
    assert expert.id is not None
    assert expert.role == "expert"


async def test_expert_can_open_the_expert_section(act_as, db):
    expert = await _make_user(db, "expert", "expert2@test.com")
    resp = await act_as(expert).get(_SECTION)
    assert resp.status_code == 200
    assert resp.json()["role"] == "expert"


async def test_non_expert_roles_are_forbidden_on_expert_routes(act_as, db):
    # AC: non-expert roles get 403 on expert routes
    for i, role in enumerate(("customer", "admin", "provider_owner", "driver")):
        user = await _make_user(db, role, f"nonexpert{i}@test.com")
        # customer/driver need a kyc_status; set one so the row is valid
        if role in ("customer", "driver"):
            user.kyc_status = "verified"
            await db.flush()
        resp = await act_as(user).get(_SECTION)
        assert resp.status_code == 403, f"{role} should be forbidden"


async def test_expert_section_requires_authentication(client):
    # No auth override — the route is protected
    resp = await client.get(_SECTION)
    assert resp.status_code in (401, 403)
```

- [ ] **Step 6: Run the tests, then the full suite**

Run:
```
cd web_torque && python3 -m pytest tests/test_expert_role.py -v
cd web_torque && python3 -m pytest -q
```
Expected: the 4 new tests pass; full suite green (116 passed: 112 + 4).

If `test_expert_role_can_be_persisted` fails with a CHECK violation, Task 1 Step 1 (the model constraint) was not applied — the test harness builds the schema from the model.

- [ ] **Step 7: Commit**

```bash
cd web_torque && git add app/dependencies/auth.py app/routers/expert.py app/main.py CLAUDE.md tests/test_expert_role.py
git commit -m "feat: add require_expert RBAC dependency + /expert namespace (MOD-029)"
```

---

## Definition of Done

- [ ] The `expert` role is admitted by the `users.role` CHECK (model + migration `010`)
- [ ] `require_expert` is a named RBAC dependency
- [ ] `GET /expert/section` returns 200 for an expert and 403 for every other role
- [ ] The expert role is documented in the CLAUDE.md RBAC Summary
- [ ] `cd web_torque && pytest -q` runs green (full suite)
- [ ] GitHub issue #13's backend is satisfied; the Expert-section UI is tracked to land with #14
