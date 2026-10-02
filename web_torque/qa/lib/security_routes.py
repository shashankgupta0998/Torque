#!/usr/bin/env python3
"""Route inventory for the Torqe API by static `ast` analysis — no running server, nothing imported from app/.

For every route: method, full path, file:line, and the RESOLVED auth dependency chain
(Depends on the handler, on the decorator, on the APIRouter and on include_router), reduced to:
  authenticated  — the chain reaches get_current_user
  roles          — set of roles enforced by Depends (require_role factory, aliases, role guards inside a dependency);
                   None = any authenticated user
  kyc_gate / driver_kyc_gate — require_kyc_verified / require_driver_kyc_cleared in the chain
  inline_roles   — role checks done INSIDE the handler (ARCH-001 forbids these) and the roles they leave
  id_refs / scoped — id path/body parameters and whether the handler visibly scopes them to the caller

Usage: security_routes.py <web_torque dir> [out.json]     (prints a one-line summary; table with --table)
"""
from __future__ import annotations

import ast, glob, json, os, re, sys

METHODS = {"get", "post", "put", "patch", "delete"}
AUTH_ROOT = "get_current_user"
ROLE_FACTORY = "require_role"
KYC_GATE, DRIVER_KYC_GATE = "require_kyc_verified", "require_driver_kyc_cleared"
# a call with one of these names + the caller's user as argument counts as an ownership check
SCOPE_CALL = re.compile(r"verify|owner|owned|authoriz|ensure|assert_|check_|for_user|for_ops_user|belongs")
# calls that take the user only as actor/author — passing an id AND the user to these proves nothing
ACTOR_CALL = re.compile(r"^_?(create|add|insert|log|record|notify|send|transition|enqueue|dispatch|audit)")


def _name(node) -> str | None:
    """`foo` or `mod.foo` → 'foo'."""
    if isinstance(node, ast.Name): return node.id
    if isinstance(node, ast.Attribute): return node.attr
    return None


def _depends_arg(node):
    """`Depends(x)` → x (ast node), else None. Also looks inside `Annotated[T, Depends(x)]`."""
    if isinstance(node, ast.Call) and _name(node.func) == "Depends" and node.args:
        return node.args[0]
    if isinstance(node, ast.Subscript) and _name(node.value) == "Annotated":
        elts = node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]
        for e in elts[1:]:
            d = _depends_arg(e)
            if d is not None: return d
    return None


def _param_deps(fn) -> list[tuple[str, ast.AST]]:
    """[(param name, dependency expr)] for every parameter of fn declared with Depends(...)."""
    a, out = fn.args, []
    pos = a.posonlyargs + a.args
    pairs = list(zip(pos[len(pos) - len(a.defaults):], a.defaults)) + [(k, d) for k, d in zip(a.kwonlyargs, a.kw_defaults) if d is not None]
    seen = set()
    for arg, default in pairs:
        d = _depends_arg(default)
        if d is not None: out.append((arg.arg, d)); seen.add(arg.arg)
    for arg in pos + a.kwonlyargs:
        if arg.arg not in seen and arg.annotation is not None:
            d = _depends_arg(arg.annotation)
            if d is not None: out.append((arg.arg, d))
    return out


def _list_deps(call: ast.Call) -> list[ast.AST]:
    """dependencies=[Depends(a), Depends(b)] keyword of a decorator / APIRouter() / include_router() call."""
    for kw in call.keywords:
        if kw.arg == "dependencies" and isinstance(kw.value, (ast.List, ast.Tuple)):
            return [d for d in (_depends_arg(e) for e in kw.value.elts) if d is not None]
    return []


def _str_kw(call: ast.Call, key: str) -> str:
    for kw in call.keywords:
        if kw.arg == key and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
            return kw.value.value
    return ""


def _walk_body(fn):
    """Walk a function body without descending into nested function definitions."""
    stack = list(fn.body)
    while stack:
        n = stack.pop()
        yield n
        for c in ast.iter_child_nodes(n):
            if not isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                stack.append(c)


def _const_strs(node, local_consts: dict) -> set[str] | None:
    """"a" | ("a","b") | NAME bound to one of those → {"a","b"}; None if not constant."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str): return {node.value}
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        vals = [e.value for e in node.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
        return set(vals) if len(vals) == len(node.elts) else None
    if isinstance(node, ast.Name): return local_consts.get(node.id)
    return None


def _is_role(node, users: set[str]) -> bool:
    return isinstance(node, ast.Attribute) and node.attr == "role" and isinstance(node.value, ast.Name) and node.value.id in users


def _raises(nodes) -> bool:
    return any(isinstance(n, ast.Raise) for s in nodes for n in ast.walk(s))


def role_checks(fn, users: set[str], helpers: dict | None = None) -> list[dict]:
    """Role checks inside a function body.
    kind: guard  — `if user.role != "x": raise` / `not in (...)` → only `roles` pass
          branch — `if user.role == "x": … elif user.role in (...): … else: raise` → `roles` pass (closed=True) or just branch (closed=False)
          helper — call to a same-file helper that contains a guard (e.g. _require_customer(user))
          other  — any other test on user.role (mixed with other conditions)"""
    consts, out, in_chain = {}, [], set()
    for n in _walk_body(fn):
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            v = _const_strs(n.value, {})
            if v: consts[n.targets[0].id] = v
    for n in sorted(_walk_body(fn), key=lambda x: (getattr(x, "lineno", 0), getattr(x, "col_offset", 0))):
        if isinstance(n, ast.Call) and helpers and _name(n.func) in helpers and any(isinstance(a, ast.Name) and a.id in users for a in n.args):
            h = helpers[_name(n.func)]
            if h: out.append({"line": n.lineno, "kind": "helper", "roles": sorted(h), "closed": True, "via": _name(n.func)})
        if not isinstance(n, ast.If) or id(n) in in_chain: continue
        t = n.test
        if isinstance(t, ast.Compare) and len(t.ops) == 1 and _is_role(t.left, users):
            vals = _const_strs(t.comparators[0], consts)
            if isinstance(t.ops[0], (ast.NotEq, ast.NotIn)) and vals and _raises(n.body):
                out.append({"line": n.lineno, "kind": "guard", "roles": sorted(vals), "closed": True}); continue
            if isinstance(t.ops[0], (ast.Eq, ast.In)) and vals:
                roles, cur, closed = set(vals), n, False
                while True:                                  # follow the elif chain
                    if len(cur.orelse) == 1 and isinstance(cur.orelse[0], ast.If):
                        cur = cur.orelse[0]; in_chain.add(id(cur)); ct = cur.test
                        v = _const_strs(ct.comparators[0], consts) if isinstance(ct, ast.Compare) and len(ct.ops) == 1 and _is_role(ct.left, users) and isinstance(ct.ops[0], (ast.Eq, ast.In)) else None
                        if v: roles |= v; continue
                        break
                    closed = bool(cur.orelse) and _raises(cur.orelse); break
                out.append({"line": n.lineno, "kind": "branch", "roles": sorted(roles), "closed": closed}); continue
        if any(_is_role(x, users) for x in ast.walk(t)):
            out.append({"line": n.lineno, "kind": "other", "roles": [], "closed": False})
    return out


class Deps:
    """Dependency functions / factories / aliases in app/dependencies/*.py, resolved to a chain."""

    def __init__(self, root: str):
        self.funcs, self.aliases, self.guard = {}, {}, {}      # name → [dep exprs] · name → call expr · name → implied roles
        for path in sorted(glob.glob(os.path.join(root, "app", "dependencies", "*.py"))):
            tree = ast.parse(open(path).read())
            for n in tree.body:
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    inner = [c for c in n.body if isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef))]
                    target = inner[0] if inner else n            # factory → the dependency is the inner function
                    self.funcs[n.name] = [d for _, d in _param_deps(target)]
                    users = {p for p, _ in _param_deps(target)}
                    g = [c for c in role_checks(target, users) if c["kind"] == "guard"]
                    if g and n.name != ROLE_FACTORY: self.guard[n.name] = set(g[0]["roles"])
                elif isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) and isinstance(n.value, ast.Call):
                    self.aliases[n.targets[0].id] = n.value

    def resolve(self, expr, local_aliases: dict | None = None, _depth: int = 0) -> dict:
        """Dependency expr → {names:[…], authenticated, roles:set|None, unresolved:[…]}.
        `unresolved` lists only dependencies a ROUTE names that are not defined in app/dependencies/ (depth 0)."""
        r = {"names": [], "authenticated": False, "roles": None, "unresolved": []}
        if _depth > 12: return r
        def merge(o):
            r["names"] += [x for x in o["names"] if x not in r["names"]]; r["authenticated"] |= o["authenticated"]; r["unresolved"] += o["unresolved"]
            if o["roles"] is not None: r["roles"] = o["roles"] if r["roles"] is None else r["roles"] & o["roles"]
        name = _name(expr.func) if isinstance(expr, ast.Call) else _name(expr)
        if name is None: r["unresolved"].append(ast.dump(expr)[:60]); return r
        if isinstance(expr, ast.Name) and local_aliases and name in local_aliases: return self.resolve(local_aliases[name], None, _depth)
        if isinstance(expr, ast.Name) and name in self.aliases: return self.resolve(self.aliases[name], None, _depth)
        if name in self.funcs or _depth == 0: r["names"].append(name)      # internals like HTTPBearer / get_db are noise
        if name == AUTH_ROOT: r["authenticated"] = True
        if name == ROLE_FACTORY and isinstance(expr, ast.Call):
            roles = [a.value for a in expr.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
            if len(roles) != len(expr.args) or not roles: r["unresolved"].append("require_role with non-literal roles")
            else: r["roles"] = set(roles)
        if name in self.guard: r["roles"] = set(self.guard[name])
        if name in self.funcs:
            for d in self.funcs[name]: merge(self.resolve(d, None, _depth + 1))
        elif _depth == 0 and name not in ("get_db", "get_redis"): r["unresolved"].append(name)
        return r


def _scoping(fn, users: set[str], path_ids: list[str], params: set[str]) -> tuple[list[str], list[str]]:
    """(id refs the handler uses, evidence that it scopes them to the caller)."""
    def userish(n):
        return (isinstance(n, ast.Name) and n.id in users) or (isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in users and n.attr in ("id", "provider_id"))
    body_ids = sorted({f"{n.value.id}.{n.attr}" for n in _walk_body(fn) if isinstance(n, ast.Attribute) and n.attr.endswith("_id")
                       and isinstance(n.value, ast.Name) and n.value.id in params - users - set(path_ids) and n.value.id not in ("db", "request", "r")})
    def is_id(n):
        return (isinstance(n, ast.Name) and n.id in path_ids) or (isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and f"{n.value.id}.{n.attr}" in body_ids)
    ev = []
    for n in _walk_body(fn):
        if isinstance(n, ast.Compare) and any(userish(x) and isinstance(x, ast.Attribute) for x in [n.left, *n.comparators]):
            ev.append(f"L{n.lineno}: compares with the caller's id")
        elif isinstance(n, ast.Call):
            fname, args = _name(n.func) or "", list(n.args) + [k.value for k in n.keywords]
            if SCOPE_CALL.search(fname) and any(userish(a) for a in args):
                ev.append(f"L{n.lineno}: {fname}(…user…)")
            elif not ACTOR_CALL.search(fname) and any(is_id(a) for a in args) and any(userish(a) for a in args):
                ev.append(f"L{n.lineno}: {fname}(id, user)")
    return path_ids + body_ids, sorted(set(ev))


def _routers(tree) -> dict[str, ast.Call]:
    return {n.targets[0].id: n.value for n in tree.body
            if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)
            and isinstance(n.value, ast.Call) and _name(n.value.func) == "APIRouter"}


def inventory(root: str) -> list[dict]:
    """Every route of the app under <root>/app, with its resolved auth chain."""
    deps, routes = Deps(root), []
    main = ast.parse(open(os.path.join(root, "app", "main.py")).read())
    alias_mod = {}                                              # main.py alias → router module file
    for n in ast.walk(main):
        if isinstance(n, ast.ImportFrom) and n.module and n.module.startswith("app.routers"):
            for a in n.names:
                mod = n.module if a.name == "router" else f"{n.module}.{a.name}"
                alias_mod[a.asname or a.name] = (mod.replace(".", "/") + ".py", a.name if a.name == "router" else "router")
    mounts = {}                                                 # module file → [(prefix, [dep exprs])]
    for n in ast.walk(main):
        if isinstance(n, ast.Call) and _name(n.func) == "include_router" and n.args and _name(n.args[0]) in alias_mod:
            mounts.setdefault(alias_mod[_name(n.args[0])][0], []).append((_str_kw(n, "prefix"), _list_deps(n)))

    files = [("app/main.py", main)] + [(os.path.relpath(p, root), ast.parse(open(p).read()))
                                       for p in sorted(glob.glob(os.path.join(root, "app", "routers", "*.py")))]
    for rel, tree in files:
        routers = _routers(tree)
        local_alias = {n.targets[0].id: n.value for n in tree.body if isinstance(n, ast.Assign) and len(n.targets) == 1
                       and isinstance(n.targets[0], ast.Name) and isinstance(n.value, ast.Call) and _name(n.value.func) != "APIRouter"}
        helper_fns = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not any(
            isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr in METHODS for d in n.decorator_list)]
        helpers = {}
        for h in helper_fns:                                    # same-file helpers holding a role guard
            g = [c for c in role_checks(h, {a.arg for a in h.args.args}) if c["kind"] == "guard"]
            helpers[h.name] = set(g[0]["roles"]) if g else None
        for fn in tree.body:
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)): continue
            for dec in fn.decorator_list:
                if not (isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute) and dec.func.attr in METHODS and isinstance(dec.func.value, ast.Name)): continue
                owner = dec.func.value.id
                sub = dec.args[0].value if dec.args and isinstance(dec.args[0], ast.Constant) else _str_kw(dec, "path")
                if owner in routers:
                    base = [(mp + _str_kw(routers[owner], "prefix"), md + _list_deps(routers[owner])) for mp, md in mounts.get(rel, [])]
                    mounted = bool(base)
                    base = base or [(_str_kw(routers[owner], "prefix"), _list_deps(routers[owner]))]
                elif rel == "app/main.py": base, mounted = [("", [])], True
                else: continue
                pdeps = _param_deps(fn)
                for prefix, shared in base:
                    chain = {"names": [], "authenticated": False, "roles": None, "unresolved": []}
                    users = set()
                    for pname, expr in [(None, e) for e in shared + _list_deps(dec)] + pdeps:
                        if _name(expr) in ("get_db", "get_redis"): continue
                        d = deps.resolve(expr, local_alias)
                        chain["names"] += [x for x in d["names"] if x not in chain["names"]]
                        chain["authenticated"] |= d["authenticated"]; chain["unresolved"] += d["unresolved"]
                        if d["roles"] is not None: chain["roles"] = d["roles"] if chain["roles"] is None else chain["roles"] & d["roles"]
                        if pname and d["authenticated"]: users.add(pname)
                    path = prefix + sub
                    path_ids = [p for p in re.findall(r"{(\w+)(?::[^}]*)?}", path) if p.endswith("_id") or p == "id"]
                    params = {a.arg for a in fn.args.args + fn.args.kwonlyargs}
                    inline = role_checks(fn, users, helpers)
                    closed = [set(c["roles"]) for c in inline if c["closed"]]
                    eff = chain["roles"]
                    for c in closed: eff = c if eff is None else eff & c
                    id_refs, scoped = _scoping(fn, users, path_ids, params)
                    routes.append({
                        "method": dec.func.attr.upper(), "path": path, "file": rel, "line": dec.lineno,
                        "handler": fn.name, "handler_line": fn.lineno, "end_line": fn.end_lineno, "mounted": mounted,
                        "deps": chain["names"], "authenticated": chain["authenticated"],
                        "roles": sorted(chain["roles"]) if chain["roles"] is not None else None,
                        "kyc_gate": KYC_GATE in chain["names"], "driver_kyc_gate": DRIVER_KYC_GATE in chain["names"],
                        "inline_roles": inline, "effective_roles": sorted(eff) if eff is not None else None,
                        "id_refs": id_refs, "scoped": scoped, "unresolved": sorted(set(chain["unresolved"])),
                    })
    return sorted(routes, key=lambda r: (r["file"], r["line"], r["path"]))


def auth_label(r: dict) -> str:
    if not r["authenticated"]: return "PUBLIC"
    s = "roles=" + ",".join(r["roles"]) if r["roles"] is not None else "any-authenticated"
    if r["kyc_gate"]: s += " +kyc"
    if r["driver_kyc_gate"]: s += " +driver-kyc"
    if r["inline_roles"]: s += " (inline→" + (",".join(r["effective_roles"]) if r["effective_roles"] is not None else "?") + ")"
    return s


def table(routes: list[dict]) -> str:
    rows = ["| Method | Path | Auth (resolved from Depends) | Where |", "|---|---|---|---|"]
    rows += [f"| {r['method']} | {r['path']} | {auth_label(r)} | `{r['file']}:{r['line']}` |" for r in routes]
    return "\n".join(rows)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    inv = inventory(args[0])
    if len(args) > 1: json.dump(inv, open(args[1], "w"), indent=1)
    if "--table" in sys.argv: print(table(inv))
    print(f"ROUTES={len(inv)} PUBLIC={sum(not r['authenticated'] for r in inv)} UNRESOLVED={sum(bool(r['unresolved']) for r in inv)}")
