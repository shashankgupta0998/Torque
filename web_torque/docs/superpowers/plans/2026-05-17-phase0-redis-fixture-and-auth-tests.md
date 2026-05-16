# Phase 0 — Redis Test Fixture & Auth Flow Tests — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a Redis test fixture to the harness, then add automated coverage for the authentication flow (register, login, refresh, lockout, token security).

**Architecture:** A `fake_redis` fixture provides an in-memory async Redis (`fakeredis`) and patches every module-level `redis_client` reference — `app.core.redis.redis_client` (which `get_redis()` returns) and `app.dependencies.rate_limit.redis_client` (the rate limiter imports it directly). The `client` fixture depends on `fake_redis` so every API test runs against the fake. The auth tests are **characterization tests** — they assert the *existing* behavior of `app/routers/auth.py` + `app/services/auth_service.py`; a failing test means a real bug to investigate, not a TDD red step.

**Tech Stack:** Python 3.12, FastAPI, `fakeredis`, pytest, httpx.

**Covers:** the Redis test-infra prerequisite, and the auth portion of GitHub issue #3.

**Scope note:** Plan 3 of the staged effort. The remaining #3/#4 flow tests (booking, payment webhooks, KYC, quotes, cancellation, driver tasks, invoices) are later plans, each written just-in-time once the routers are read in depth.

---

### Task 1: Redis test fixture (`fake_redis`)

**Files:**
- Modify: `web_torque/requirements.txt`
- Modify: `web_torque/tests/conftest.py`

The auth/booking/KYC flows depend on Redis. `app/core/redis.py` exposes a module-level `redis_client` (returned by the `get_redis` dependency); `app/dependencies/rate_limit.py` imports that same `redis_client` directly. The fixture must patch **both** references with one shared fake.

- [ ] **Step 1: Add the `fakeredis` dependency**

Append to `web_torque/requirements.txt` under the testing section:

```
fakeredis>=2.26.0
```

- [ ] **Step 2: Install it**

Run: `cd web_torque && pip install -r requirements.txt`
Expected: `fakeredis` installs successfully.

- [ ] **Step 3: Add the `fake_redis` fixture to `web_torque/tests/conftest.py`**

Add to the import block at the top of the file:

```python
import fakeredis.aioredis
```

Append this fixture to the end of the file:

```python
@pytest.fixture
def fake_redis(monkeypatch):
    """In-memory async Redis fake, fresh per test.

    Patches every module-level `redis_client` reference: the source global in
    `app.core.redis` (which `get_redis()` returns) and the direct import in
    `app.dependencies.rate_limit`.
    """
    fake = fakeredis.aioredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr("app.core.redis.redis_client", fake)
    monkeypatch.setattr("app.dependencies.rate_limit.redis_client", fake)
    return fake
```

- [ ] **Step 4: Wire `fake_redis` into the `client` fixture and use an `https` base URL**

In `web_torque/tests/conftest.py`, make two changes to the `client` fixture:

1. Add `fake_redis` to the signature so every API test activates the fake:
```python
@pytest_asyncio.fixture
async def client(db, fake_redis):
```

2. Change the `AsyncClient` base URL from `http://test` to `https://test`. The auth refresh-token cookie is set `Secure`, so it only round-trips over an `https` URL:
```python
    async with AsyncClient(transport=transport, base_url="https://test") as c:
```

(No other change to the fixture body.)

- [ ] **Step 5: Verify the fixture imports cleanly and the suite still passes**

Run: `cd web_torque && python3 -m pytest -v`
Expected: PASS — all existing tests still green (10 tests).

- [ ] **Step 6: Commit**

```bash
cd web_torque && git add requirements.txt tests/conftest.py
git commit -m "test: add fake_redis fixture for Redis-dependent flow tests"
```

---

### Task 2: Registration flow tests

**Files:**
- Create: `web_torque/tests/test_auth_flow.py`

Characterization tests for `POST /api/v1/auth/register`. The endpoint creates a `customer` account (`kyc_status='pending'`), returns `AuthResult` with status 201, and rejects duplicate emails and weak passwords.

- [ ] **Step 1: Write the registration tests**

Create `web_torque/tests/test_auth_flow.py`:

```python
"""Characterization tests for the authentication flow (SPECS §4.3)."""

_REGISTER = "/api/v1/auth/register"


def _new_user(email="newcustomer@test.com"):
    return {
        "name": "Test Customer",
        "email": email,
        "phone": "9876543210",
        "password": "Secure1!pass",
    }


async def test_register_creates_a_customer(client):
    resp = await client.post(_REGISTER, json=_new_user())
    assert resp.status_code == 201
    body = resp.json()
    assert body["user"]["role"] == "customer"
    assert body["user"]["kyc_status"] == "pending"
    assert body["user"]["email"] == "newcustomer@test.com"
    assert body["access_token"]
    assert body["token_type"] == "bearer"


async def test_register_rejects_duplicate_email(client):
    first = await client.post(_REGISTER, json=_new_user("dupe@test.com"))
    assert first.status_code == 201
    second = await client.post(_REGISTER, json=_new_user("dupe@test.com"))
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "EMAIL_EXISTS"


async def test_register_rejects_weak_password(client):
    payload = _new_user("weakpw@test.com")
    payload["password"] = "alllowercase"  # no digit, no special char
    resp = await client.post(_REGISTER, json=payload)
    assert resp.status_code == 422
```

- [ ] **Step 2: Run the tests**

Run: `cd web_torque && python3 -m pytest tests/test_auth_flow.py -v`
Expected: PASS — all 3 tests green (they characterize existing behavior).

If a test FAILS: that is a real bug or a wrong assumption. Investigate — read `app/routers/auth.py` and `app/services/auth_service.py`, determine whether the code or the test is wrong, and report it. Do not paper over a failure.

- [ ] **Step 3: Commit**

```bash
cd web_torque && git add tests/test_auth_flow.py
git commit -m "test: add registration flow characterization tests"
```

---

### Task 3: Login flow tests

**Files:**
- Modify: `web_torque/tests/test_auth_flow.py`

Characterization tests for `POST /api/v1/auth/login`: success, wrong password (`401 INVALID_CREDENTIALS`), and the 5-failure lockout (`423 ACCOUNT_LOCKED`, per BR-AUTH-004).

- [ ] **Step 1: Append the login tests**

Append to `web_torque/tests/test_auth_flow.py`:

```python
_LOGIN = "/api/v1/auth/login"


async def test_login_succeeds_with_correct_password(client):
    await client.post(_REGISTER, json=_new_user("loginok@test.com"))
    resp = await client.post(
        _LOGIN, json={"email": "loginok@test.com", "password": "Secure1!pass"}
    )
    assert resp.status_code == 200
    assert resp.json()["access_token"]
    assert resp.json()["user"]["email"] == "loginok@test.com"


async def test_login_rejects_wrong_password(client):
    await client.post(_REGISTER, json=_new_user("loginbad@test.com"))
    resp = await client.post(
        _LOGIN, json={"email": "loginbad@test.com", "password": "Wrong1!pass"}
    )
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "INVALID_CREDENTIALS"


async def test_login_locks_account_after_five_failures(client):
    await client.post(_REGISTER, json=_new_user("lockme@test.com"))
    for _ in range(5):
        await client.post(
            _LOGIN, json={"email": "lockme@test.com", "password": "Wrong1!pass"}
        )
    # 6th attempt — even with the CORRECT password — is locked out
    resp = await client.post(
        _LOGIN, json={"email": "lockme@test.com", "password": "Secure1!pass"}
    )
    assert resp.status_code == 423
    assert resp.json()["error"]["code"] == "ACCOUNT_LOCKED"
```

- [ ] **Step 2: Run the tests**

Run: `cd web_torque && python3 -m pytest tests/test_auth_flow.py -v -k login`
Expected: PASS — all 3 login tests green.

If a test FAILS, investigate as in Task 2 — real bug vs. wrong assumption — and report; do not paper over it.

- [ ] **Step 3: Commit**

```bash
cd web_torque && git add tests/test_auth_flow.py
git commit -m "test: add login flow + lockout characterization tests"
```

---

### Task 4: Refresh-token rotation test

**Files:**
- Modify: `web_torque/tests/test_auth_flow.py`

`POST /api/v1/auth/refresh` is cookie-based: registration sets an HttpOnly `refresh_token` cookie; refresh rotates it. Per AC-AUTH-004, reusing the *old* token after rotation must return 401.

- [ ] **Step 1: Append the refresh test**

Append to `web_torque/tests/test_auth_flow.py`:

```python
_REFRESH = "/api/v1/auth/refresh"


async def test_refresh_rotates_token_and_old_token_is_rejected(client):
    # Register — sets the HttpOnly refresh_token cookie on the client
    await client.post(_REGISTER, json=_new_user("refresh@test.com"))
    old_token = client.cookies.get("refresh_token")
    assert old_token is not None

    # First refresh — succeeds, rotates the cookie
    first = await client.post(_REFRESH)
    assert first.status_code == 200
    assert first.json()["access_token"]

    # Reusing the OLD token must be rejected (AC-AUTH-004)
    reused = await client.post(_REFRESH, cookies={"refresh_token": old_token})
    assert reused.status_code == 401
```

- [ ] **Step 2: Run the test**

Run: `cd web_torque && python3 -m pytest tests/test_auth_flow.py -v -k refresh`
Expected: PASS.

If it FAILS, investigate — read `auth_service.refresh_tokens` — and report real bug vs. test assumption. Do not paper over it.

- [ ] **Step 3: Commit**

```bash
cd web_torque && git add tests/test_auth_flow.py
git commit -m "test: add refresh-token rotation characterization test"
```

---

### Task 5: Security test — `password_hash` never leaked

**Files:**
- Modify: `web_torque/tests/test_auth_flow.py`

ARCH-006 / BR-SEC-002: `password_hash` must never appear in any API response.

- [ ] **Step 1: Append the security test**

Append to `web_torque/tests/test_auth_flow.py`:

```python
async def test_password_hash_never_appears_in_auth_responses(client):
    register = await client.post(_REGISTER, json=_new_user("nohash@test.com"))
    assert "password_hash" not in register.text

    login = await client.post(
        _LOGIN, json={"email": "nohash@test.com", "password": "Secure1!pass"}
    )
    assert "password_hash" not in login.text
```

- [ ] **Step 2: Run the test**

Run: `cd web_torque && python3 -m pytest tests/test_auth_flow.py -v -k password_hash`
Expected: PASS.

- [ ] **Step 3: Run the full suite to confirm no regression**

Run: `cd web_torque && python3 -m pytest -v`
Expected: PASS — every test green.

- [ ] **Step 4: Commit**

```bash
cd web_torque && git add tests/test_auth_flow.py
git commit -m "test: assert password_hash never leaks in auth responses"
```

---

## Definition of Done

- [ ] `fake_redis` fixture exists; `client` uses it; Redis-dependent endpoints work in tests
- [ ] Registration covered: success, duplicate email, weak password
- [ ] Login covered: success, wrong password, 5-failure lockout
- [ ] Refresh-token rotation covered, including old-token rejection
- [ ] `password_hash` asserted absent from auth responses
- [ ] `cd web_torque && pytest -v` runs green (full suite)
- [ ] The auth portion of GitHub issue #3 is satisfied
