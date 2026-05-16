# Phase 0 Foundation — Test Harness & Security Fixes — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give the Torque backend a working automated-test harness and close the two known security holes (wildcard CORS, placeholder JWT secret), so all later refactors and features can be built test-first.

**Architecture:** A `tests/` suite runs against a real throwaway PostgreSQL database (`torqe_test`), with per-test isolation by `TRUNCATE`. External services (Surepass, Razorpay) are mocked. An httpx `ASGITransport` client drives the FastAPI app with `get_db` overridden to the test session. Security fixes add fail-fast config validation and config-driven CORS.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2.x async, asyncpg, PostgreSQL 16, pytest, pytest-asyncio, httpx, GitHub Actions.

**Covers GitHub issues:** #2 (test harness), #1 (security fixes).

**Scope note:** This is plan 1 of a multi-plan effort. It is self-contained and produces working, testable software on its own. Subsequent plans (critical-path tests, the 6 architecture refactors, v1.2 features) are written just-in-time so they do not go stale.

---

### Task 1: pytest configuration and dev dependency

**Files:**
- Modify: `web_torque/requirements.txt`
- Create: `web_torque/pytest.ini`
- Create: `web_torque/tests/__init__.py`

- [ ] **Step 1: Add coverage dependency**

Append to `web_torque/requirements.txt` under the testing section:

```
pytest-cov>=5.0.0
```

- [ ] **Step 2: Install the dependency**

Run: `cd web_torque && pip install -r requirements.txt`
Expected: `pytest-cov` installs successfully.

- [ ] **Step 3: Create `web_torque/pytest.ini`**

```ini
[pytest]
asyncio_mode = auto
asyncio_default_fixture_loop_scope = session
testpaths = tests
python_files = test_*.py
addopts = -ra
```

- [ ] **Step 4: Create `web_torque/tests/__init__.py`**

Empty file (makes `tests` a package).

- [ ] **Step 5: Commit**

```bash
cd web_torque && git add requirements.txt pytest.ini tests/__init__.py
git commit -m "test: add pytest configuration and coverage dependency"
```

---

### Task 2: Test database engine and schema fixture

**Files:**
- Create: `web_torque/tests/conftest.py`

The session-scoped engine connects to a dedicated `torqe_test` database and builds the full schema once per run. Importing `app.models` registers every table on `Base.metadata`.

- [ ] **Step 1: Create the `torqe_test` database**

Run: `createdb -U torqe torqe_test || echo "already exists"`
Expected: the database exists (command succeeds or reports it already exists).

- [ ] **Step 2: Write the engine + schema fixture into `web_torque/tests/conftest.py`**

```python
"""Shared pytest fixtures for the Torque backend test suite."""
import os

import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.models import Base  # importing the package registers all tables on Base.metadata

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://torqe:torqe@localhost:5432/torqe_test",
)


@pytest_asyncio.fixture(scope="session")
async def test_engine():
    """Session-scoped engine; builds the full schema once, drops it at the end."""
    engine = create_async_engine(TEST_DATABASE_URL, echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()
```

- [ ] **Step 3: Verify the fixture imports cleanly**

Run: `cd web_torque && python -c "import tests.conftest"`
Expected: no error (imports resolve; `Base.metadata` is populated).

- [ ] **Step 4: Commit**

```bash
cd web_torque && git add tests/conftest.py
git commit -m "test: add session-scoped test database engine fixture"
```

---

### Task 3: Per-test database session fixture

**Files:**
- Modify: `web_torque/tests/conftest.py`

Each test gets a clean database via `TRUNCATE ... RESTART IDENTITY CASCADE` on every table, then a fresh `AsyncSession`.

- [ ] **Step 1: Append the `db` fixture to `web_torque/tests/conftest.py`**

```python
@pytest_asyncio.fixture
async def db(test_engine):
    """A clean AsyncSession per test. Truncates all tables before yielding."""
    async with test_engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            await conn.execute(
                text(f'TRUNCATE TABLE "{table.name}" RESTART IDENTITY CASCADE')
            )
    factory = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        yield session
```

- [ ] **Step 2: Verify the fixture imports cleanly**

Run: `cd web_torque && python -c "import tests.conftest"`
Expected: no error.

- [ ] **Step 3: Commit**

```bash
cd web_torque && git add tests/conftest.py
git commit -m "test: add per-test database session fixture with truncate isolation"
```

---

### Task 4: HTTP test client fixture

**Files:**
- Modify: `web_torque/tests/conftest.py`

The client drives the real FastAPI app in-process via httpx `ASGITransport`, with `get_db` overridden to the test session so requests and assertions share one database.

- [ ] **Step 1: Append imports and the `client` fixture to `web_torque/tests/conftest.py`**

Add to the import block at the top of the file:

```python
from httpx import ASGITransport, AsyncClient
```

Append the fixture:

```python
@pytest_asyncio.fixture
async def client(db):
    """httpx AsyncClient bound to the FastAPI app, sharing the test db session."""
    from app.core.database import get_db
    from app.main import app

    async def _override_get_db():
        yield db

    app.dependency_overrides[get_db] = _override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()
```

- [ ] **Step 2: Verify the fixture imports cleanly**

Run: `cd web_torque && python -c "import tests.conftest"`
Expected: no error.

- [ ] **Step 3: Commit**

```bash
cd web_torque && git add tests/conftest.py
git commit -m "test: add httpx ASGI test client fixture with get_db override"
```

---

### Task 5: Mocked Surepass and Razorpay fixtures

**Files:**
- Modify: `web_torque/tests/conftest.py`

Tests must never hit real KYC or payment services. These fixtures patch the integration functions with controllable fakes.

- [ ] **Step 1: Append imports and mock fixtures to `web_torque/tests/conftest.py`**

Add to the import block at the top of the file:

```python
from unittest.mock import AsyncMock

import pytest
```

Append the fixtures:

```python
@pytest.fixture
def mock_surepass(monkeypatch):
    """Patch Surepass integration calls with controllable async fakes."""
    rc_full = AsyncMock(return_value={
        "owner_name": "TEST OWNER",
        "make": "Maruti", "model": "Swift", "year_of_manufacture": 2021,
        "fuel_type": "petrol", "vehicle_class": "LMV",
        "rc_expiry_date": "2035-01-01",
    })
    aadhaar = AsyncMock(return_value={"consent_url": "https://mock", "session_id": "sess-test"})
    monkeypatch.setattr("app.integrations.surepass.get_rc_full", rc_full)
    monkeypatch.setattr("app.integrations.surepass.initiate_aadhaar_kyc", aadhaar)
    return {"get_rc_full": rc_full, "initiate_aadhaar_kyc": aadhaar}


@pytest.fixture
def mock_razorpay(monkeypatch):
    """Patch Razorpay integration calls with controllable fakes."""
    create_order = AsyncMock(return_value={"id": "order_testmock", "amount": 5000})
    monkeypatch.setattr(
        "app.integrations.razorpay_client.create_order", create_order, raising=False
    )
    return {"create_order": create_order}
```

- [ ] **Step 2: Verify the fixture imports cleanly**

Run: `cd web_torque && python -c "import tests.conftest"`
Expected: no error.

- [ ] **Step 3: Commit**

```bash
cd web_torque && git add tests/conftest.py
git commit -m "test: add mocked Surepass and Razorpay fixtures"
```

---

### Task 6: Smoke test — prove the harness works

**Files:**
- Create: `web_torque/tests/test_harness_smoke.py`

This is the first real test. It proves the client fixture, the app, and the test database all work together.

- [ ] **Step 1: Write the smoke test**

```python
"""Smoke tests proving the test harness is wired correctly."""
from sqlalchemy import text


async def test_health_endpoint_responds(client):
    resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


async def test_database_fixture_is_usable(db):
    result = await db.execute(text("SELECT 1"))
    assert result.scalar() == 1
```

- [ ] **Step 2: Run the smoke test**

Run: `cd web_torque && pytest tests/test_harness_smoke.py -v`
Expected: PASS — both tests green. (If `/health` fails, confirm `app.main:app` imports; if the db test fails, confirm `torqe_test` exists and is reachable.)

- [ ] **Step 3: Commit**

```bash
cd web_torque && git add tests/test_harness_smoke.py
git commit -m "test: add harness smoke test for health endpoint and db fixture"
```

---

### Task 7: Continuous integration workflow

**Files:**
- Create: `.github/workflows/ci.yml` (at the **repository root**, not under `web_torque/`)

CI spins up a PostgreSQL service, installs dependencies, and runs the suite on every push and pull request.

- [ ] **Step 1: Create `.github/workflows/ci.yml`**

```yaml
name: CI

on:
  push:
  pull_request:

jobs:
  backend-tests:
    runs-on: ubuntu-latest
    services:
      postgres:
        image: postgres:16
        env:
          POSTGRES_USER: torqe
          POSTGRES_PASSWORD: torqe
          POSTGRES_DB: torqe_test
        ports:
          - 5432:5432
        options: >-
          --health-cmd pg_isready
          --health-interval 10s
          --health-timeout 5s
          --health-retries 5
    env:
      TEST_DATABASE_URL: postgresql+asyncpg://torqe:torqe@localhost:5432/torqe_test
      ENCRYPTION_KEY: dGVzdC1mZXJuZXQta2V5LXRlc3QtZmVybmV0LWtleS0xMjM0NTY=
      JWT_SECRET_KEY: ci-test-secret-key-not-used-in-production-32
    defaults:
      run:
        working-directory: web_torque
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - name: Install dependencies
        run: pip install -r requirements.txt
      - name: Run tests
        run: pytest -v
```

- [ ] **Step 2: Verify the workflow file is valid YAML**

Run: `python -c "import yaml; yaml.safe_load(open('.github/workflows/ci.yml'))"`
Expected: no error.

- [ ] **Step 3: Commit**

```bash
git add .github/workflows/ci.yml
git commit -m "ci: add GitHub Actions workflow running backend tests on Postgres"
```

---

### Task 8: Security — fail fast on a placeholder JWT secret

**Files:**
- Modify: `web_torque/app/config.py`
- Test: `web_torque/tests/test_config_security.py`

The app currently ships `JWT_SECRET_KEY = "change-me-in-production"` as a default — tokens signed with it are forgeable. A validator makes the app refuse to start with a missing, placeholder, or too-short secret.

- [ ] **Step 1: Write the failing test**

Create `web_torque/tests/test_config_security.py`:

```python
"""Tests for security-related configuration validation."""
import pytest
from pydantic import ValidationError

from app.config import Settings

_VALID_ENCRYPTION_KEY = "dGVzdC1mZXJuZXQta2V5LXRlc3QtZmVybmV0LWtleS0xMjM0NTY="


def test_placeholder_jwt_secret_is_rejected():
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            ENCRYPTION_KEY=_VALID_ENCRYPTION_KEY,
            JWT_SECRET_KEY="change-me-in-production",
        )


def test_short_jwt_secret_is_rejected():
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            ENCRYPTION_KEY=_VALID_ENCRYPTION_KEY,
            JWT_SECRET_KEY="tooshort",
        )


def test_real_jwt_secret_is_accepted():
    s = Settings(
        _env_file=None,
        ENCRYPTION_KEY=_VALID_ENCRYPTION_KEY,
        JWT_SECRET_KEY="a-properly-long-real-secret-key-123456",
    )
    assert s.JWT_SECRET_KEY == "a-properly-long-real-secret-key-123456"
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd web_torque && pytest tests/test_config_security.py -v`
Expected: FAIL — `test_placeholder_jwt_secret_is_rejected` and `test_short_jwt_secret_is_rejected` fail (no validation exists yet).

- [ ] **Step 3: Add the validator to `Settings`**

In `web_torque/app/config.py`, add to the import line:

```python
from pydantic import field_validator
```

Inside the `Settings` class, after the JWT fields, add:

```python
    @field_validator("JWT_SECRET_KEY")
    @classmethod
    def _reject_insecure_jwt_secret(cls, v: str) -> str:
        if v in ("", "change-me-in-production"):
            raise ValueError("JWT_SECRET_KEY must be set to a real secret, not the placeholder")
        if len(v) < 32:
            raise ValueError("JWT_SECRET_KEY must be at least 32 characters")
        return v
```

Also change the field default so a missing value fails rather than silently using the placeholder:

```python
    JWT_SECRET_KEY: str  # required — no default; validated below
```

- [ ] **Step 4: Set a real secret in the local `.env` (required before `app.config` can import)**

Once the validator exists, the module-level `settings = Settings()` in `app/config.py` will reject the placeholder — so the local `.env` must be fixed before any further import of `app.config`.

Run: `cd web_torque && python -c "import secrets; print('JWT_SECRET_KEY=' + secrets.token_urlsafe(48))"`
Append the printed line to `web_torque/.env`, replacing any existing `JWT_SECRET_KEY` line.
Verify: `cd web_torque && python -c "from app.config import settings; print('ok')"` prints `ok`.

- [ ] **Step 5: Run the test to verify it passes**

Run: `cd web_torque && pytest tests/test_config_security.py -v`
Expected: PASS — all three tests green.

- [ ] **Step 6: Commit**

```bash
cd web_torque && git add app/config.py tests/test_config_security.py
git commit -m "fix: reject placeholder or weak JWT_SECRET_KEY at startup"
```

---

### Task 9: Security — lock down CORS to configured origins

**Files:**
- Modify: `web_torque/app/config.py`
- Modify: `web_torque/app/main.py:38-44`
- Test: `web_torque/tests/test_config_security.py`

`main.py` currently sets `allow_origins=["*"]` with `allow_credentials=True`. Origins must come from config and exclude the wildcard.

- [ ] **Step 1: Write the failing test**

Append to `web_torque/tests/test_config_security.py`:

```python
async def test_cors_does_not_allow_unknown_origin(client):
    resp = await client.options(
        "/health",
        headers={
            "Origin": "https://evil.example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    allow_origin = resp.headers.get("access-control-allow-origin")
    assert allow_origin != "*"
    assert allow_origin != "https://evil.example.com"


async def test_cors_allows_a_configured_origin(client):
    resp = await client.options(
        "/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd web_torque && pytest tests/test_config_security.py -v -k cors`
Expected: FAIL — `test_cors_does_not_allow_unknown_origin` fails (wildcard currently reflects any origin).

- [ ] **Step 3: Add the CORS origins setting**

In `web_torque/app/config.py`, inside `Settings`, after the Redis section add:

```python
    # ── CORS ───────────────────────────────────────────────────────────────
    CORS_ALLOWED_ORIGINS: str = "http://localhost:5173"  # comma-separated origin list

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ALLOWED_ORIGINS.split(",") if o.strip()]
```

- [ ] **Step 4: Update the CORS middleware in `main.py`**

In `web_torque/app/main.py`, replace the `CORSMiddleware` block (lines 38-44):

```python
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

Add the settings import near the top of `main.py` if not already present:

```python
from app.config import settings
```

- [ ] **Step 5: Run the test to verify it passes**

Run: `cd web_torque && pytest tests/test_config_security.py -v -k cors`
Expected: PASS — both CORS tests green.

- [ ] **Step 6: Commit**

```bash
cd web_torque && git add app/config.py app/main.py tests/test_config_security.py
git commit -m "fix: restrict CORS to configured origins, remove wildcard"
```

---

### Task 10: Security — clean up committed secret defaults

**Files:**
- Modify: `web_torque/.env.example`

`.env.example` must document every required variable without shipping an insecure default that could be copied to production.

- [ ] **Step 1: Update `web_torque/.env.example`**

Ensure the JWT and CORS entries read exactly:

```
# ── JWT ───────────────────────────────────────────────────────────────
# Generate: python -c "import secrets; print(secrets.token_urlsafe(48))"
JWT_SECRET_KEY=
JWT_ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=15
REFRESH_TOKEN_EXPIRE_DAYS=7

# ── CORS ──────────────────────────────────────────────────────────────
# Comma-separated list of allowed browser origins (no wildcard)
CORS_ALLOWED_ORIGINS=http://localhost:5173
```

- [ ] **Step 2: Verify no real secret is committed**

Run: `cd web_torque && grep -nE "change-me-in-production|SECRET.*=.+" .env.example`
Expected: no line shows a populated secret value (`JWT_SECRET_KEY=` is empty).

- [ ] **Step 3: Run the full suite**

Run: `cd web_torque && pytest -v`
Expected: PASS — every test green (smoke + config security).

- [ ] **Step 4: Commit**

```bash
cd web_torque && git add .env.example
git commit -m "chore: remove insecure default secrets from .env.example"
```

---

## Definition of Done

- [ ] `cd web_torque && pytest -v` runs green against the real `torqe_test` database
- [ ] CI runs the suite on push and pull request
- [ ] The app refuses to start with a missing, placeholder, or weak `JWT_SECRET_KEY`
- [ ] CORS allows only configured origins; the `*` wildcard is gone
- [ ] `.env.example` ships no populated secret values
- [ ] GitHub issues #1 and #2 can be closed
