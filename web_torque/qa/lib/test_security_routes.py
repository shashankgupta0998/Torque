#!/usr/bin/env python3
"""Tests for security_routes.py + security_rules.py on a synthetic mini app (no server, no app import).
Run: python3 qa/lib/test_security_routes.py"""
import json, os, sys, tempfile, textwrap

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import security_routes as sr, security_rules as rules  # noqa: E402

AUTH = '''
from fastapi import Depends
_bearer = HTTPBearer(auto_error=False)
async def get_current_user(credentials=Depends(_bearer), db=Depends(get_db)): ...
def require_role(*allowed_roles):
    async def _check(user=Depends(get_current_user)):
        if user.role not in allowed_roles: raise X
        return user
    return _check
require_expert = require_role("expert")
async def require_password_changed(user=Depends(get_current_user)): return user
async def require_email_verified(user=Depends(require_password_changed)):
    if user.role == "customer" and not user.is_email_verified: raise X
    return user
async def require_kyc_verified(user=Depends(require_email_verified)):
    if user.role == "customer" and user.kyc_status != "verified": raise X
    return user
async def require_driver_kyc_cleared(user=Depends(require_password_changed), db=Depends(get_db)):
    if user.role != "driver": raise X
    return user
'''
RATE = '''
def rate_limit(k, n, w):
    async def _check(request): ...
    return _check
def rate_limit_user(k, n, w):
    async def _check(user=Depends(get_current_user)): ...
    return _check
'''
MAIN = '''
from app.routers.things import router as things_router
from app.routers.hooks import router as hooks_router
app = FastAPI()
app.include_router(things_router, prefix="/api/v1")
app.include_router(hooks_router, prefix="/api/v1")
@app.get("/health")
async def health(): return {}
'''
THINGS = '''
router = APIRouter(tags=["x"])
require_admin = require_role("admin")

def _require_customer(user):
    if user.role != "customer": raise X

@router.get("/admin/users")
async def admin_users(user=Depends(require_role("admin"))): ...

@router.get("/admin/stats")
async def admin_stats(user=Depends(require_admin)): ...

@router.get("/admin/leak")
async def admin_leak(user=Depends(get_current_user)): ...

@router.post("/admin/notes/{note_id}")
async def admin_note(note_id: int, user=Depends(get_current_user)):
    if user.role != "admin" and user.id != 3: raise X

@router.get("/expert/queue")
async def expert_queue(user=Depends(require_expert)): ...

@router.get("/customers/me/cars")
async def cars(user=Depends(require_kyc_verified)): ...

@router.get("/customers/me/profile")
async def profile(user=Depends(get_current_user)):
    _require_customer(user)

@router.get("/orders/{order_id}")
async def order(order_id: int, user=Depends(get_current_user), db=Depends(get_db)):
    if user.role == "customer":
        await _verify_owner(o, user)
    elif user.role in ("provider_owner", "provider_operations_manager"):
        pass
    else:
        raise X

@router.get("/things/{thing_id}")
async def thing(thing_id: int, user=Depends(require_role("provider_owner")), db=Depends(get_db)):
    return await thing_repo.get_or_404(db, thing_id)

@router.put("/things/{thing_id}")
async def thing_put(thing_id: int, user=Depends(require_role("provider_owner")), db=Depends(get_db)):
    t = await thing_repo.get_or_404(db, thing_id)
    if t.provider_id != user.provider_id: raise X

@router.put("/notes/{note_id}/read")
async def note_read(note_id: int, user=Depends(get_current_user), db=Depends(get_db)):
    return await note_repo.mark_read(db, note_id, user.id)

@router.post("/disputes")
async def dispute(body: DTO, user=Depends(get_current_user), db=Depends(get_db)):
    allowed_roles = ("customer", "provider_operations_manager")
    if user.role not in allowed_roles: raise X
    b = await booking_repo.get_or_404(db, body.booking_id)
    return await dispute_repo.create(db, booking_id=body.booking_id, raised_by_user_id=user.id)

@router.get("/driver/tasks")
async def tasks(user=Depends(require_driver_kyc_cleared)): ...

@router.get("/driver/tasks/{task_id}")
async def task(task_id: int, user=Depends(require_role("driver"))):
    if t.driver_id != user.id: raise X

@router.get("/ping", dependencies=[Depends(rate_limit("p", 1, 1))])
async def ping(): ...

@router.post("/search", dependencies=[Depends(rate_limit_user("s", 1, 1))])
async def search(): ...

@router.get("/notifications")
async def notifications(user=Depends(get_current_user)): ...

@router.get("/providers/{provider_id}")
async def provider(provider_id: int, db=Depends(get_db)): ...

@router.post("/bookings/hold-slot")
async def hold(user=Depends(require_kyc_verified)): ...

@router.get("/odd")
async def odd(user=Depends(mystery_dep)): ...
'''
HOOKS = '''
router = APIRouter(prefix="/webhooks")

@router.post("/good")
async def good(request, db=Depends(get_db)):
    raw = await request.body()
    if not pay_client.verify_webhook_signature(raw, sig, settings.PAY_SECRET):
        raise X
    payload = await request.json()
    if await payment_repo.event_exists(db, 1): return {}
    await payment_service.handle(payload, db)

@router.post("/emptykey")
async def emptykey(request, db=Depends(get_db)):
    raw = await request.body()
    expected = hmac_mod.new(settings.KYC_SECRET.encode(), raw, hashlib.sha256).hexdigest()
    if not hmac_mod.compare_digest(expected, sig):
        raise X
    payload = await request.json()
    await kyc_service.process(payload, db)

@router.post("/late")
async def late(request, db=Depends(get_db)):
    payload = await request.json()
    await kyc_service.process(payload, db)
    if not pay_client.verify_webhook_signature(raw, sig, settings.PAY_SECRET):
        raise X

@router.post("/none")
async def none(request, db=Depends(get_db)):
    payload = await request.json()
    await kyc_service.process(payload, db)
'''
CONFIG = '''
class Settings(BaseSettings):
    PAY_SECRET: str = ""
    KYC_SECRET: str = ""
'''
PAY_CLIENT = '''
def verify_webhook_signature(raw_body, signature, secret):
    if not signature or not secret:
        return False
    return True
'''
SERVICE = '''
async def do(user, db):
    if user.role == "admin":
        return 1
'''
ALLOW = {"public": [
    {"method": "GET", "path": "/health", "reason": "liveness"},
    {"method": "GET", "path": "/api/v1/providers/*", "reason": "public discovery"},
    {"method": "POST", "path": "/api/v1/webhooks/good", "reason": "signed", "requires": "signature"},
    {"method": "POST", "path": "/api/v1/webhooks/emptykey", "reason": "signed", "requires": "signature"},
    {"method": "POST", "path": "/api/v1/webhooks/late", "reason": "signed", "requires": "signature"},
    {"method": "POST", "path": "/api/v1/webhooks/none", "reason": "signed", "requires": "signature"},
    {"method": "GET", "path": "/api/v1/gone", "reason": "stale on purpose"},
]}


def make_app(things=THINGS) -> str:
    root = tempfile.mkdtemp(prefix="sec-routes-")
    files = {"app/main.py": MAIN, "app/config.py": CONFIG, "app/dependencies/auth.py": AUTH, "app/dependencies/rate_limit.py": RATE,
             "app/routers/things.py": things, "app/routers/hooks.py": HOOKS, "app/integrations/pay_client.py": PAY_CLIENT,
             "app/services/x_service.py": SERVICE, "allow.json": json.dumps(ALLOW)}
    for rel, src in files.items():
        os.makedirs(os.path.dirname(os.path.join(root, rel)), exist_ok=True)
        open(os.path.join(root, rel), "w").write(textwrap.dedent(src))
    return root


ROOT = make_app()
INV = sr.inventory(ROOT)
R = {(r["method"], r["path"]): r for r in INV}
A = "/api/v1"

# ---- inventory: paths, prefixes, resolved chains
assert ("GET", "/health") in R and R[("GET", "/health")]["authenticated"] is False                     # @app.get in main.py
assert ("POST", f"{A}/webhooks/good") in R                                                             # include prefix + router prefix
assert R[("GET", f"{A}/admin/users")]["roles"] == ["admin"]                                            # require_role("admin") inline
assert R[("GET", f"{A}/admin/stats")]["roles"] == ["admin"]                                            # module-level shorthand alias
assert R[("GET", f"{A}/expert/queue")]["roles"] == ["expert"]                                          # alias defined in dependencies/auth.py
leak = R[("GET", f"{A}/admin/leak")]
assert leak["authenticated"] and leak["roles"] is None                                                 # authenticated, but any role
cars = R[("GET", f"{A}/customers/me/cars")]
assert cars["authenticated"] and cars["kyc_gate"] and "require_email_verified" in cars["deps"] and cars["roles"] is None   # chain followed; kyc gate is not a role gate
tasks = R[("GET", f"{A}/driver/tasks")]
assert tasks["driver_kyc_gate"] and tasks["roles"] == ["driver"]                                        # role guard inside the dependency
assert R[("GET", f"{A}/ping")]["authenticated"] is False                                                # IP rate limit is not auth
assert R[("POST", f"{A}/search")]["authenticated"] is True                                              # rate_limit_user → get_current_user (decorator dependencies=[…])
assert R[("GET", f"{A}/odd")]["unresolved"] == ["mystery_dep"]
assert all(not r["unresolved"] for k, r in R.items() if k != ("GET", f"{A}/odd"))                       # HTTPBearer/get_db are not "unresolved"

# ---- inline role checks (ARCH-001) and effective roles
prof = R[("GET", f"{A}/customers/me/profile")]
assert prof["roles"] is None and prof["effective_roles"] == ["customer"] and prof["inline_roles"][0]["kind"] == "helper"
order = R[("GET", f"{A}/orders/{{order_id}}")]
assert order["inline_roles"][0]["kind"] == "branch" and order["inline_roles"][0]["closed"] and len(order["inline_roles"]) == 1
assert order["effective_roles"] == ["customer", "provider_operations_manager", "provider_owner"]
disp = R[("POST", f"{A}/disputes")]
assert disp["effective_roles"] == ["customer", "provider_operations_manager"]                           # `not in allowed_roles` via a local tuple
note = R[("POST", f"{A}/admin/notes/{{note_id}}")]
assert note["inline_roles"][0]["kind"] == "other" and note["effective_roles"] is None                   # mixed condition is not a role gate

# ---- ownership heuristics
assert R[("GET", f"{A}/things/{{thing_id}}")]["id_refs"] == ["thing_id"] and R[("GET", f"{A}/things/{{thing_id}}")]["scoped"] == []
assert R[("PUT", f"{A}/things/{{thing_id}}")]["scoped"]                                                  # compares with user.provider_id
assert R[("PUT", f"{A}/notes/{{note_id}}/read")]["scoped"]                                               # repo call gets id AND user.id
assert order["scoped"]                                                                                   # _verify_owner(o, user)
assert disp["id_refs"] == ["body.booking_id"] and disp["scoped"] == []                                   # create(…, user.id) is an actor call, not a scope check

# ---- rules
allow = rules.load_allowlist(os.path.join(ROOT, "allow.json"))
found, notes = rules.run_all(ROOT, INV, allow)
def has(rule, method, path): return any(f["rule"] == rule and f["route"] == f"{method} {A}{path}" for f in found)
def sev(rule, method, path): return next(f["severity"] for f in found if f["rule"] == rule and f["route"] == f"{method} {A}{path}")

# unauthenticated: only the non-allowlisted ones
assert has("R-UNAUTH", "GET", "/ping")
assert not any(f["rule"] == "R-UNAUTH" and ("/health" in f["route"] or "/providers/" in f["route"] or "/webhooks/" in f["route"]) for f in found)   # NEGATIVE: public by design
assert sev("R-UNAUTH", "GET", "/ping") == "HIGH"
# admin
assert has("R-ADMIN", "GET", "/admin/leak") and has("R-ADMIN", "POST", "/admin/notes/{note_id}") and sev("R-ADMIN", "GET", "/admin/leak") == "HIGH"
assert not has("R-ADMIN", "GET", "/admin/users") and not has("R-ADMIN", "GET", "/admin/stats")           # NEGATIVE: correctly protected
# KYC gates
assert has("R-KYC-CUSTOMER", "GET", "/customers/me/profile") and sev("R-KYC-CUSTOMER", "GET", "/customers/me/profile") == "MEDIUM"
assert has("R-KYC-CUSTOMER", "GET", "/orders/{order_id}") and has("R-KYC-CUSTOMER", "POST", "/disputes")  # mixed-role: customer branch ungated
assert not has("R-KYC-CUSTOMER", "GET", "/customers/me/cars")                                             # NEGATIVE
assert has("R-KYC-DRIVER", "GET", "/driver/tasks/{task_id}") and not has("R-KYC-DRIVER", "GET", "/driver/tasks")
assert has("R-ANYROLE", "GET", "/notifications") and not has("R-ANYROLE", "GET", "/admin/leak")
# ownership
assert has("R-OWNERSHIP", "GET", "/things/{thing_id}") and has("R-OWNERSHIP", "POST", "/disputes")
assert not has("R-OWNERSHIP", "PUT", "/things/{thing_id}") and not has("R-OWNERSHIP", "PUT", "/notes/{note_id}/read")
assert not any(f["rule"] == "R-OWNERSHIP" and "/admin/" in f["route"] and "notes" not in f["route"] for f in found)
# misc
assert has("R-HOLD-SLOT", "POST", "/bookings/hold-slot") and has("R-UNRESOLVED", "GET", "/odd")
inline = [f for f in found if f["rule"] == "R-INLINE-ROLE"]
assert {f["file"] for f in inline} == {"app/routers/things.py", "app/services/x_service.py"} and all(f["severity"] == "LOW" for f in inline)
# webhooks
assert not any("/webhooks/good" in f["route"] for f in found), [f for f in found if "/webhooks/good" in f["route"]]   # NEGATIVE: verified, guarded, idempotent
assert has("R-WEBHOOK-EMPTY", "POST", "/webhooks/emptykey") and has("R-WEBHOOK-IDEMPOTENCY", "POST", "/webhooks/emptykey")
assert not has("R-WEBHOOK-SIG", "POST", "/webhooks/emptykey")
late = [f for f in found if f["rule"] == "R-WEBHOOK-SIG" and f["route"].endswith("/webhooks/late")]
assert late and "before verifying" in late[0]["title"]
assert any(f["rule"] == "R-WEBHOOK-SIG" and f["route"].endswith("/webhooks/none") and "does not verify" in f["title"] for f in found)
# notes: stale allowlist entry
assert any("stale allowlist entry: GET /api/v1/gone" in n for n in notes)

# ---- allowlist hygiene
def bad_allow(entry):
    p = os.path.join(ROOT, "bad.json"); json.dump({"public": [entry]}, open(p, "w"))
    try: rules.load_allowlist(p)
    except ValueError: return True
    return False
assert bad_allow({"method": "GET", "path": "/api/v1/admin/users", "reason": "no"})                       # admin can never be public
assert bad_allow({"method": "GET", "path": "/api/v1/x", "reason": " "})                                  # a reason is mandatory
assert rules._path_match("/api/v1/providers/*", "/api/v1/providers/{provider_id}")
assert not rules._path_match("/api/v1/providers/*", "/api/v1/providers/{provider_id}/secret")            # * is ONE segment
assert not rules._path_match("/api/v1/providers/*", "/api/v1/providers")

# ---- baseline diff: a route that lost its gate is HIGH even when no other rule would see it
weaker = THINGS.replace('async def admin_users(user=Depends(require_role("admin"))): ...', 'async def admin_users(user=Depends(get_current_user)): ...') \
               .replace('async def cars(user=Depends(require_kyc_verified)): ...', 'async def cars(user=Depends(get_current_user)): ...') \
               .replace('async def thing(thing_id: int, user=Depends(require_role("provider_owner")), db=Depends(get_db)):', 'async def thing(thing_id: int, db=Depends(get_db)):')
INV2 = sr.inventory(make_app(weaker))
d = {f["route"]: f["detail"] for f in rules.diff_inventories(INV, INV2)}
assert "role restriction" in d[f"GET {A}/admin/users"] and "require_kyc_verified" in d[f"GET {A}/customers/me/cars"] and "authentication" in d[f"GET {A}/things/{{thing_id}}"]
assert len(d) == 3 and rules.diff_inventories(INV, INV) == []                                             # NEGATIVE: no change, no finding
f2, _ = rules.run_all(ROOT, INV2, allow)
assert any(f["rule"] == "R-ADMIN" and f["route"] == f"GET {A}/admin/users" for f in f2)                   # planted: admin route lost require_admin
assert any(f["rule"] == "R-KYC-CUSTOMER" and f["route"] == f"GET {A}/customers/me/cars" for f in f2)      # planted: customer route lost the KYC gate
assert any(f["rule"] == "R-UNAUTH" and f["route"] == f"GET {A}/things/{{thing_id}}" for f in f2)

print(f"test_security_routes: all assertions passed ({len(INV)} synthetic routes, {len(found)} candidates)")
