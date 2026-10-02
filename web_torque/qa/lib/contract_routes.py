#!/usr/bin/env python3
"""Backend route table for the contract checker — static AST parsing, no import of the app, no database, no server.

  routes(tree) → [{'method', 'path' (full: include prefix + router prefix + decorator path), 'file', 'line', 'end_line',
                   'handler', 'response_model', 'returns', 'param_types': {name: annotation}}]
  problems     → router files that are never mounted in app/main.py, and decorators whose path is not a string literal

`Tree` reads either a directory on disk or a git ref (`git show ref:path`), so the same code builds the table for a PR's
head (a worktree) and for its base (a ref) without checking anything out. Rules tested in test_contract_checker.py.
"""
import ast, os, re, subprocess

METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}


class Tree:
    """web_torque/ as a directory (root=…) or as a git ref (repo=…, ref=…, sub='web_torque')."""

    def __init__(self, root=None, repo=None, ref=None, sub="web_torque", files=None):
        self.root, self.repo, self.ref, self.sub, self._mem = root, repo, ref, sub, files
        self._ls = None

    def _git(self, *a):
        return subprocess.run(["git", "-C", self.repo, *a], capture_output=True, text=True, errors="replace")

    def files(self, prefix, exts):
        """Paths relative to web_torque/, under `prefix`, ending in one of `exts` — sorted."""
        if self._mem is not None:
            names = list(self._mem)
        elif self.root:
            names = []
            for r, ds, fs in os.walk(os.path.join(self.root, prefix)):
                ds[:] = [d for d in ds if d not in ("node_modules", "__pycache__", "dist", ".venv")]
                names += [os.path.relpath(os.path.join(r, f), self.root) for f in fs]
        else:
            if self._ls is None:
                out = self._git("ls-tree", "-r", "--name-only", self.ref, "--", self.sub).stdout.split("\n")
                self._ls = [p[len(self.sub) + 1:] for p in out if p.startswith(self.sub + "/")]
            names = self._ls
        return sorted(n for n in names if n.startswith(prefix.rstrip("/") + "/") and n.endswith(tuple(exts)))

    def read(self, rel):
        if self._mem is not None:
            return self._mem.get(rel)
        if self.root:
            p = os.path.join(self.root, rel)
            return open(p, errors="replace").read() if os.path.isfile(p) else None
        r = self._git("show", f"{self.ref}:{self.sub}/{rel}")
        return r.stdout if r.returncode == 0 else None


def _str(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _kw(call, name):
    return next((k.value for k in call.keywords if k.arg == name), None)


def parse_router_file(src, rel):
    """One router module → ({router_var: prefix}, [route without the include prefix], [problem])."""
    mod = ast.parse(src)
    routers, routes, problems = {}, [], []
    for n in mod.body:
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call) and getattr(n.value.func, "id", getattr(n.value.func, "attr", "")) == "APIRouter":
            for t in n.targets:
                if isinstance(t, ast.Name):
                    routers[t.id] = _str(_kw(n.value, "prefix")) or ""
    for fn in ast.walk(mod):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for d in fn.decorator_list:
            if not (isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and isinstance(d.func.value, ast.Name)):
                continue
            owner, verb = d.func.value.id, d.func.attr
            if owner not in routers and owner != "app":
                continue
            if verb in METHODS:
                methods = [verb.upper()]
            elif verb == "api_route":
                m = _kw(d, "methods")
                methods = [_str(e).upper() for e in m.elts if _str(e)] if isinstance(m, (ast.List, ast.Tuple)) else ["GET"]
            else:
                continue                                           # .websocket, .on_event, .middleware …
            path = _str(d.args[0]) if d.args else _str(_kw(d, "path"))
            if path is None:
                problems.append({"kind": "dynamic-route", "file": rel, "line": d.lineno, "detail": f"{owner}.{verb}(…) path is not a string literal"})
                continue
            rm = _kw(d, "response_model")
            args = fn.args.posonlyargs + fn.args.args + fn.args.kwonlyargs
            for m in methods:
                routes.append({
                    "method": m, "local_path": path, "router": owner, "file": rel, "line": d.lineno, "def_line": fn.lineno,
                    "end_line": fn.end_lineno, "handler": fn.name,
                    "response_model": ast.unparse(rm) if rm is not None else None,
                    "returns": ast.unparse(fn.returns) if fn.returns is not None else None,
                    "param_types": {a.arg: ast.unparse(a.annotation) for a in args if a.annotation is not None},
                })
    return routers, routes, problems


def parse_main(src):
    """app/main.py → {(router file, router var): include prefix}. Handles `from app.routers.x import router as y`
    + `app.include_router(y, prefix="/api/v1")`."""
    mod, imported, mounts = ast.parse(src), {}, {}
    for n in ast.walk(mod):
        if isinstance(n, ast.ImportFrom) and n.module and n.module.startswith("app."):
            for a in n.names:
                imported[a.asname or a.name] = (n.module.replace(".", "/") + ".py", a.name)
        elif isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "include_router" and n.args and isinstance(n.args[0], ast.Name):
            if n.args[0].id in imported:
                mounts[imported[n.args[0].id]] = _str(_kw(n, "prefix")) or ""
    return mounts


def join(*parts):
    p = "/" + "/".join(s.strip("/") for s in parts if s and s.strip("/"))
    return p


def routes(tree, main="app/main.py", routers_dir="app/routers"):
    """Full route table of the app in `tree` → (routes, problems)."""
    out, problems = [], []
    main_src = tree.read(main)
    if main_src is None:
        return [], [{"kind": "no-main", "file": main, "line": 1, "detail": "app/main.py not found"}]
    mounts = parse_main(main_src)
    files = [f for f in tree.files(routers_dir, (".py",)) if not f.endswith("__init__.py")]
    for rel in [main] + files:
        try:
            routers, found, probs = parse_router_file(tree.read(rel), rel)
        except SyntaxError as e:
            problems.append({"kind": "syntax-error", "file": rel, "line": e.lineno or 1, "detail": str(e.msg)}); continue
        problems += probs
        for var in routers:
            if (rel, var) not in mounts and any(r["router"] == var for r in found):
                problems.append({"kind": "unmounted-router", "file": rel, "line": 1,
                                 "detail": f"`{var}` has routes but app/main.py never includes it — none of them is reachable"})
        for r in found:
            if r["router"] == "app" and rel == main:
                r["path"] = join(r["local_path"])
            elif (rel, r["router"]) in mounts:
                r["path"] = join(mounts[(rel, r["router"])], routers[r["router"]], r["local_path"])
            else:
                continue                                           # not mounted → not part of the API
            out.append(r)
    return out, problems


def classes(tree, prefix="app"):
    """Every class in the backend → [{'name', 'file', 'line', 'end_line', 'refs': names mentioned in its body}]
    (used to find which response models a diff touches, including models nested in other models)."""
    out = []
    for rel in tree.files(prefix, (".py",)):
        if "/routers/" in rel or "/tests/" in rel:
            continue
        try:
            mod = ast.parse(tree.read(rel) or "")
        except SyntaxError:
            continue
        for n in mod.body:
            if isinstance(n, ast.ClassDef):
                refs = {x.id for x in ast.walk(n) if isinstance(x, ast.Name)} | {x.attr for x in ast.walk(n) if isinstance(x, ast.Attribute)}
                out.append({"name": n.name, "file": rel, "line": n.lineno, "end_line": n.end_lineno, "refs": sorted(refs - {n.name})})
    return out


def words(text):
    return set(re.findall(r"[A-Za-z_]\w*", text or ""))
