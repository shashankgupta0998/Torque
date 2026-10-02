"""Rule tests for the contract checker — run: python3 qa/lib/test_contract_checker.py  (no server, no DB, no agents, $0)"""
import json, os, tempfile
from contract_routes import Tree, routes, parse_router_file, classes
from contract_calls import calls, strip_comments, normalise, scan_file
from contract_match import classify, table, changed_ranges, touched, worklist, worklist_md, table_md, path_matches, load_allowlist, key
from contract_report import check, assemble, findings, rows, claimed_missing

MAIN = '''
from fastapi import FastAPI
from app.routers.bookings import router as bookings_router
from app.routers.provider_portal import router as provider_router
from app.routers.orphan import router as orphan_router
app = FastAPI()
app.include_router(bookings_router, prefix="/api/v1")
app.include_router(provider_router, prefix="/api/v1")

@app.get("/health")
async def health(): return {}
'''
BOOKINGS = '''
from fastapi import APIRouter
router = APIRouter(tags=["Booking"])

@router.post(
    "/bookings",
    response_model=BookingSummary,
)
async def create_booking(body: dict): ...

@router.get("/customers/me/bookings", response_model=PaginatedResponse)
async def list_my_bookings(page: int = 1): ...

@router.get("/bookings/{booking_id}/quote", response_model=QuoteOut)
async def get_quote(booking_id: int): ...

@router.api_route("/bookings/{booking_id}/cancel", methods=["POST", "PUT"])
async def cancel(booking_id: int): ...

@router.get(PATH_CONST)
async def dynamic(): ...
'''
PROVIDER = '''
from fastapi import APIRouter
router = APIRouter(prefix="/provider", tags=["Provider Portal"])

@router.get("/profile", response_model=ProviderPublicProfile)
async def get_profile() -> ProviderPublicProfile: ...

@router.get("/drivers", response_model=list[dict])
async def list_drivers(): ...
'''
ORPHAN = '''
from fastapi import APIRouter
router = APIRouter()
@router.get("/orphan")
async def orphan(): ...
'''
SCHEMAS = '''
from pydantic import BaseModel
class Money(BaseModel):
    amount: str
class QuoteOut(BaseModel):
    total: Money
class BookingSummary(BaseModel):
    id: int
    status: str
'''
API_TS = '''
import axios from "axios";
const api = axios.create({ baseURL: "/api/v1" });
export async function refresh() {
  const { data } = await axios.post<{
    access_token: string;
  }>("/api/v1/auth/refresh", {});
  return data;
}
export default api;
'''
SERVICE_TS = '''
import api from "./api";
import type { Booking, Quote } from "@/types";

export interface BackendPaginated<T> { data: T[]; meta: { page: number } }
export interface Quote { total: Money }
export interface Money { amount: string }

export function mapPaginated<T>(raw: BackendPaginated<T>) {
  return { items: raw.data };
}

/** GET /bookings — api.get("/in-a-comment") must be ignored */
export async function getBookings(params?: object) {
  const { data } = await api.get<BackendPaginated<Booking>>(
    "/customers/me/bookings",
    { params },
  );
  return mapPaginated(data);
}

export async function getQuote(id: number): Promise<Quote> {
  const { data } = await api.get<Quote>(`/bookings/${id}/quote?fresh=1`);
  return data;
}

// wrong prefix: the router is mounted at /provider
export async function getProfile() {
  const { data } = await api.get<Profile>("/provider-portal/profile");
  return data;
}

export async function deleteBooking(id: number) {
  await api.delete(`/bookings/${id}/cancel`);
}

export async function getMine() {
  return (await api.get<Quote>("/bookings/mine/quote")).data;
}

export async function getDrivers() {
  const { data } = await api.get<Driver[]>("/provider/drivers");
  return data;
}

export async function byUrl(url: string) {
  return api.get(url);
}
'''
USE_TS = '''
import { getBookings, getQuote, getProfile, deleteBooking, getDrivers, byUrl } from "@/services/bookings";
export const all = [getBookings, getQuote, getProfile, deleteBooking, getDrivers, byUrl];
'''
FILES = {"app/main.py": MAIN, "app/routers/bookings.py": BOOKINGS, "app/routers/provider_portal.py": PROVIDER,
         "app/routers/orphan.py": ORPHAN, "app/routers/__init__.py": "", "app/schemas/booking.py": SCHEMAS,
         "frontend/src/services/api.ts": API_TS, "frontend/src/services/bookings.ts": SERVICE_TS,
         "frontend/src/hooks/use.ts": USE_TS, "frontend/src/services/bookings.test.ts": 'api.get("/only-in-a-test")'}

def tree(**over): return Tree(files={**FILES, **over})
def by_fn(tab): return {c["function"]: c for c in tab["calls"]}
def line_of(src, needle): return next(n for n, l in enumerate(src.split("\n"), 1) if needle in l)

# ---------- backend route table ----------
def test_routes_join_include_prefix_router_prefix_and_path():
    rs, probs = routes(tree())
    got = {(r["method"], r["path"]) for r in rs}
    assert ("POST", "/api/v1/bookings") in got and ("GET", "/api/v1/provider/profile") in got and ("GET", "/health") in got
    assert ("POST", "/api/v1/bookings/{booking_id}/cancel") in got and ("PUT", "/api/v1/bookings/{booking_id}/cancel") in got, "api_route(methods=[…])"
    r = next(r for r in rs if r["handler"] == "get_quote")
    assert r["response_model"] == "QuoteOut" and r["param_types"] == {"booking_id": "int"} and r["file"] == "app/routers/bookings.py"
    assert next(r for r in rs if r["handler"] == "get_profile")["returns"] == "ProviderPublicProfile"

def test_unmounted_router_and_dynamic_path_are_problems_not_routes():
    rs, probs = routes(tree())
    assert not any(r["path"].endswith("/orphan") for r in rs), "a router main.py never includes is not part of the API"
    kinds = {(p["kind"], p["file"]) for p in probs}
    assert ("unmounted-router", "app/routers/orphan.py") in kinds and ("dynamic-route", "app/routers/bookings.py") in kinds

def test_multiline_decorator_line_is_the_decorator():
    _, rs, _ = parse_router_file(BOOKINGS, "x.py")
    assert rs[0]["line"] == line_of(BOOKINGS, "@router.post(") and rs[0]["def_line"] == line_of(BOOKINGS, "async def create_booking")

# ---------- frontend call table ----------
def test_calls_method_path_line_type_and_mappers():
    cs = {c["function"]: c for c in calls(tree())}
    b = cs["getBookings"]
    assert (b["method"], b["path"]) == ("GET", "/api/v1/customers/me/bookings") and b["line"] == line_of(SERVICE_TS, "await api.get<BackendPaginated<Booking>>(")
    assert b["response_type"] == "BackendPaginated<Booking>" and b["mappers"] == ["mapPaginated"] and b["file"] == "frontend/src/services/bookings.ts"
    assert cs["getQuote"]["path"] == "/api/v1/bookings/{param}/quote", "${id} → {param}, query string dropped"
    assert cs["deleteBooking"]["method"] == "DELETE"

def test_comments_tests_and_non_literal_paths():
    cs = calls(tree())
    assert not any("comment" in (c["raw"] or "") or "only-in-a-test" in (c["raw"] or "") for c in cs), "comments and test files are not calls"
    d = next(c for c in cs if c["function"] == "byUrl")
    assert d["path"] is None and d["dynamic"], "a path built at runtime is recorded as unresolvable, never guessed"

def test_bare_axios_uses_the_absolute_path_and_multiline_generic():
    r = next(c for c in calls(tree()) if c["function"] == "refresh")
    assert r["path"] == "/api/v1/auth/refresh" and r["method"] == "POST", "no baseURL is added to a bare axios call"

def test_normalise_and_strip_comments_keep_strings():
    assert normalise("/a/{param}-x/b/", "/api/v1") == "/api/v1/a/{param}/b"
    assert normalise("https://x.io/a") is None
    s = strip_comments('const u = "http://x//y"; // gone\n/* a\n b */ api.get(`/x/${a /* in */}`)')
    assert '"http://x//y"' in s and "gone" not in s and s.count("\n") == 2

# ---------- matching ----------
def test_classify_ok_no_route_method_mismatch_param_type_dynamic():
    t = by_fn(table(tree()))
    assert t["getBookings"]["status"] == "ok" and t["getBookings"]["route"]["handler"] == "list_my_bookings"
    assert t["getProfile"]["status"] == "no-route", "wrong prefix (/provider-portal) → 404"
    assert t["getProfile"]["suggest"][0]["path"] == "/api/v1/provider/profile", "the near-miss names the real route"
    assert t["deleteBooking"]["status"] == "method-mismatch" and {s["method"] for s in t["deleteBooking"]["suggest"]} == {"POST", "PUT"}
    assert t["getMine"]["status"] == "param-type", "'mine' lands in booking_id: int → 422"
    assert t["byUrl"]["status"] == "dynamic"

def test_path_parameters_match_structurally():
    assert path_matches("/a/{id}/b", "/a/{param}/b") and path_matches("/a/{id}", "/a/me")
    assert not path_matches("/a/me", "/a/{param}"), "a call parameter never satisfies a route literal"
    assert not path_matches("/a/{id}", "/a/{param}/b") and not path_matches("/a/{id}/b", "/a/{param}")
    assert classify({"path": "/api/v1/customers/me/bookings", "method": "GET"}, routes(tree())[0])[0] == "ok"

def test_allowlist_needs_a_reason_and_reports_stale_entries():
    allow = [{"method": "GET", "path": "/api/v1/provider-portal/profile", "reason": "served by the legacy proxy"},
             {"method": "GET", "path": "/api/v1/gone", "reason": "old"}]
    tab = table(tree(), allow)
    assert by_fn(tab)["getProfile"]["status"] == "allowed" and [e["path"] for e in tab["stale_allow"]] == ["/api/v1/gone"]
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump({"entries": [{"method": "GET", "path": "/x"}]}, f)
    try: load_allowlist(f.name); raise SystemExit("an allowlist entry without a reason must be refused")
    except ValueError: pass
    finally: os.unlink(f.name)

def test_unreferenced_function_is_flagged_as_dead_code():
    t = by_fn(table(tree()))
    assert t["getProfile"]["referenced"] and not t["getMine"]["referenced"]

# ---------- what does a change touch? ----------
def diff(path, a, n): return f"--- a/web_torque/{path}\n+++ b/web_torque/{path}\n@@ -{a},{n} +{a},{n} @@\n"

def test_changed_ranges_parses_hunks_and_ignores_other_dirs():
    ch = changed_ranges(diff("app/x.py", 10, 3) + "@@ -40,2 +41,0 @@\n" + "--- a/README.md\n+++ b/README.md\n@@ -1 +1 @@\n")
    assert ch == {"app/x.py": [(10, 12), (41, 42)]}, "a pure deletion still touches the place it was removed from"

def test_touched_by_handler_schema_service_type_and_mapper():
    tr = tree(); tab = table(tr)
    def items(ch):
        its, _ = worklist(tab, *touched(tr, tab, changed_ranges(ch)))
        return {(it["kind"], it["call"]["function"]): it for it in its}
    assert items("") == {}, "a change that touches no endpoint gives the agent nothing to do"
    assert items(diff("frontend/src/portals/Page.tsx", 1, 50)) == {}, "frontend-only UI change → no work"
    h = items(diff("app/routers/provider_portal.py", line_of(PROVIDER, "async def list_drivers"), 1))
    assert set(h) == {("W", "getDrivers")} and "handler `list_drivers` changed" in h[("W", "getDrivers")]["why"]
    m = items(diff("app/schemas/booking.py", line_of(SCHEMAS, "amount: str"), 1))
    assert set(m) == {("W", "getQuote")}, "Money is nested in QuoteOut → the route returning QuoteOut is touched"
    s = items(diff("frontend/src/services/bookings.ts", line_of(SERVICE_TS, '"/customers/me/bookings"'), 1))
    assert set(s) == {("W", "getBookings")}
    t = items(diff("frontend/src/services/bookings.ts", line_of(SERVICE_TS, "export interface Money"), 1))
    assert set(t) == {("W", "getQuote")}, "TS type Money is nested in Quote → the call typed Quote is touched"
    p = items(diff("frontend/src/services/bookings.ts", line_of(SERVICE_TS, "return { items: raw.data }"), 1))
    assert ("W", "getBookings") in p, "a changed mapper touches every call that uses it"

def test_only_new_mismatches_count_in_diff_mode():
    base = table(tree()); before = {key(c) for c in base["calls"]}
    head_files = {"frontend/src/services/bookings.ts": SERVICE_TS.replace('"/customers/me/bookings"', '"/bookings"')}
    tr = tree(**head_files); tab = table(tr)
    for c in tab["calls"]: c["new"] = c["status"] in ("no-route", "method-mismatch", "param-type") and key(c) not in before
    new = [c["function"] for c in tab["calls"] if c["new"]]
    assert new == ["getBookings"], "GET /bookings → 405 is new; the old mismatches are not blamed on this change"
    its, _ = worklist(tab, set(), set(), {})
    assert [(i["id"], i["call"]["function"]) for i in its] == [("M1", "getBookings")]

def test_full_worklist_is_bounded_and_puts_leads_first():
    tab = table(tree())
    its, dropped = worklist(tab, max_items=1)
    w = [i for i in its if i["kind"] == "W"]
    assert len(w) == 1 and dropped == 2 and w[0]["hint"], "hinted pairs first, the rest dropped by the cap"
    assert w[0]["call"]["function"] == "getDrivers" and "no typed response_model" in w[0]["hint"]
    assert [i["id"] for i in its if i["kind"] == "M"] == ["M1"], "mismatches are capped too, referenced ones first"
    md = worklist_md(its, "x", dropped)
    assert "## W1 · GET /api/v1/provider/drivers" in md and "`app/routers/provider_portal.py:" in md and "## M1 " in md

# ---------- the agent's findings are checked ----------
def fixture():
    d = tempfile.mkdtemp()
    for rel, src in FILES.items():
        os.makedirs(os.path.dirname(os.path.join(d, rel)), exist_ok=True); open(os.path.join(d, rel), "w").write(src)
    tab = table(Tree(root=d))
    its, dropped = worklist(tab, max_items=2)
    tab.update(mode="full", worklist=its, counts={"calls": len(tab["calls"]), "routes": len(tab["routes"]), "matched": 3, "mismatches": 3,
                                                  "new": 0, "allowed": 0, "dynamic": 1})
    return json.loads(json.dumps(tab)), d

GOOD = """## 🔌 Contract findings

| # | Endpoint | Result | Detail |
|---|---|---|---|
| W1 | GET /api/v1/provider/drivers | MISMATCH | handler returns `name`, UI reads `full_name` |
| W2 | GET /api/v1/customers/me/bookings | MATCH | {data, meta} unwrapped by mapPaginated |
| M1 | GET /api/v1/provider-portal/profile | FRONTEND-FIX | call GET /api/v1/provider/profile instead |
| M2 | DELETE /api/v1/bookings/{param}/cancel | FRONTEND-FIX | use POST |

### Findings
**BLOCKING**
- W1 — `frontend/src/services/bookings.ts:45` ↔ `app/routers/provider_portal.py:8` — UI reads `full_name`, handler sends `name` → map it in the service
**SHOULD-FIX**
- None
**NOTE**
- GET /api/v1/provider-portal/profile has no route; the closest is GET /api/v1/provider/profile.
"""

def test_good_report_passes_and_is_parsed():
    tab, root = fixture()
    assert [i["id"] for i in tab["worklist"]] == ["W1", "W2", "M1", "M2"]
    assert check(tab, GOOD, root) == [], check(tab, GOOD, root)
    assert rows(GOOD)[0] == ("W1", "MISMATCH") and len(findings(GOOD)["BLOCKING"]) == 1 and findings(GOOD)["SHOULD-FIX"] == []

def test_every_item_answered_once_with_a_valid_result():
    tab, root = fixture()
    bad = check(tab, GOOD.replace("| W2 | GET /api/v1/customers/me/bookings | MATCH | {data, meta} unwrapped by mapPaginated |\n", ""), root)
    assert any(b.startswith("W2: no table row") for b in bad)
    assert any("W9: not a work item" in b for b in check(tab, GOOD.replace("| M2 |", "| W9 | x | MATCH | y |\n| M2 |"), root))
    assert any("M1: result 'MATCH'" in b for b in check(tab, GOOD.replace("| FRONTEND-FIX | call", "| MATCH | call"), root))

def test_findings_need_both_sides_and_real_citations():
    tab, root = fixture()
    one_side = GOOD.replace(" ↔ `app/routers/provider_portal.py:8`", "")
    assert any("BOTH sides" in b for b in check(tab, one_side, root))
    assert any("file has" in b for b in check(tab, GOOD.replace("provider_portal.py:8", "provider_portal.py:800"), root))
    assert any("file not found" in b for b in check(tab, GOOD.replace("app/routers/provider_portal.py:8", "app/routers/nope.py:8"), root))
    no_finding = GOOD.replace("- W1 — `frontend/src/services/bookings.ts:45` ↔ `app/routers/provider_portal.py:8` — UI reads `full_name`, handler sends `name` → map it in the service", "- None")
    assert any("W1: marked MISMATCH but no" in b for b in check(tab, no_finding, root))
    assert any("W2: marked MATCH but a BLOCKING" in b for b in check(tab, GOOD.replace("- W1 — `frontend", "- W1, W2 — `frontend"), root))

def test_agent_may_not_invent_a_route_mismatch():
    tab, root = fixture()
    lie = GOOD.replace("- None", "- W2 — `frontend/src/services/bookings.ts:20` ↔ `app/routers/bookings.py:11` — GET /customers/me/bookings does not exist on the backend → add it", 1)
    assert any("claims GET /api/v1/customers/me/bookings is missing" in b for b in check(tab, lie, root)), "the route table says it exists"
    tag = GOOD + "\nNO-ROUTE: GET /api/v1/provider/drivers\n"
    assert any("claims GET /api/v1/provider/drivers" in b for b in check(tab, tag, root))
    assert claimed_missing("GET /a/${id} has no route; closest is GET /b") == {("GET", "/api/v1/a/{}")}, "only the endpoint before the claim"
    assert claimed_missing("backend sends `name`; the UI reads `full_name`") == set()

def test_verdict_is_computed_by_code():
    tab, root = fixture()
    md, verdict, n = assemble(tab, GOOD, "full scan")
    assert verdict == "CONTRACT BROKEN" and n == {"blocking": 5, "should_fix": 0, "notes": 1}, "4 route mismatches + 1 checked BLOCKING finding"
    assert md.startswith("## 🔌 Contract check — full scan") and "| W1 |" in md and "no such route → 404" in md
    clean = dict(tab, calls=[c for c in tab["calls"] if c["status"] in ("ok", "dynamic")], worklist=[])
    assert assemble(clean, None, "x")[1] == "CONTRACT OK"
    # diff mode: mismatches that were already on the base branch do not break the verdict
    old = dict(tab, mode="diff", worklist=[]); [c.update(new=False) for c in old["calls"]]
    md, verdict, n = assemble(old, None, "PR #1")
    assert verdict == "CONTRACT OK" and n["blocking"] == 0 and "already on the base branch" in md
    warn = GOOD.replace("**BLOCKING**\n- W1", "**BLOCKING**\n- None\n**SHOULD-FIX**\n- W1").replace("**SHOULD-FIX**\n- None\n", "")
    assert assemble(dict(old, worklist=tab["worklist"]), warn, "PR #1")[1] == "WARNINGS"

if __name__ == "__main__":
    tests = [t for n, t in sorted(globals().items()) if n.startswith("test_")]
    for t in tests: t()
    print(f"all {len(tests)} contract-checker rules pass")
