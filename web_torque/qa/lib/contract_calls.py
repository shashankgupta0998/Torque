#!/usr/bin/env python3
"""Frontend call table for the contract checker — a small scanner over frontend/src (no TypeScript toolchain needed).

  calls(tree) → [{'method', 'path' (full, e.g. /api/v1/providers/{param}) or None when it cannot be resolved,
                  'raw' (the first argument as written), 'file', 'line', 'function', 'fn_start', 'fn_end',
                  'response_type' (the <T> of api.get<T>), 'mappers' (map*() helpers called in the same function),
                  'dynamic' (reason the path is not a literal, else '')}]

What counts as a call: `<client>.get|post|put|patch|delete(` where <client> is the default import of services/api
(an axios instance with a baseURL) or bare `axios` (absolute path). Template parameters `${id}` become `{param}`,
query strings are dropped. Test files are skipped. Rules tested in test_contract_checker.py.
"""
import re

VERBS = ("get", "post", "put", "patch", "delete")
FN_START = re.compile(
    r"^(\s*)(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*(\w+)"
    r"|^(\s*)(?:export\s+)?(?:const|let)\s+(\w+)\s*(?::[^=]+)?=\s*(?:async\s*)?(?:\(|<|\w+\s*=>|function\b|use[A-Z]\w*\()")
DECL = re.compile(r"^(?:export\s+)?(?:declare\s+)?(interface|type|enum|class)\s+(\w+)")


def strip_comments(src):
    """Blank out // and /* */ comments (keeping every newline and column) without touching strings or templates."""
    out, i, n, stack = [], 0, len(src), []          # stack: '`' inside a template, '{' inside ${ … }
    quote = None
    while i < n:
        c, two = src[i], src[i:i + 2]
        if quote:
            out.append(c)
            if c == "\\": out.append(src[i + 1:i + 2]); i += 2; continue
            if c == quote or c == "\n": quote = None
            i += 1; continue
        if stack and stack[-1] == "`":               # template text
            out.append(c)
            if c == "\\": out.append(src[i + 1:i + 2]); i += 2; continue
            if c == "`": stack.pop()
            elif two == "${": out.append("{"); stack.append("{"); i += 2; continue
            i += 1; continue
        if two == "//":
            j = src.find("\n", i); j = n if j < 0 else j
            out.append(" " * (j - i)); i = j; continue
        if two == "/*":
            j = src.find("*/", i + 2); j = n if j < 0 else j + 2
            out.append(re.sub(r"[^\n]", " ", src[i:j])); i = j; continue
        if c in "'\"": quote = c
        elif c == "`": stack.append("`")
        elif c == "{" and stack: stack.append("{")
        elif c == "}" and stack and stack[-1] == "{": stack.pop()
        out.append(c); i += 1
    return "".join(out)


def _skip_ws(s, i):
    while i < len(s) and s[i].isspace(): i += 1
    return i


def _generic(s, i):
    """s[i] == '<' → (text inside the outermost <>, index after '>'). Arrow `=>` inside the type is not a closer."""
    depth, j = 0, i
    while j < len(s):
        c = s[j]
        if c in "'\"`":
            k = s.find(c, j + 1); j = (k if k > 0 else len(s)) + 1; continue
        if c == "=" and s[j + 1:j + 2] == ">": j += 2; continue
        if c in "<({[": depth += 1
        elif c in ">)}]":
            depth -= 1
            if depth == 0: return s[i + 1:j], j + 1
        j += 1
    return None, i


def _first_arg(s, i):
    """s[i] is just after '(' → (path template or None, raw text, reason-if-dynamic)."""
    i = _skip_ws(s, i)
    c = s[i:i + 1]
    if c in ("'", '"'):
        j = i + 1
        while j < len(s) and s[j] != c:
            j += 2 if s[j] == "\\" else 1
        lit, k = s[i + 1:j], _skip_ws(s, j + 1)
        if s[k:k + 1] not in (",", ")"):
            return None, s[i:j + 1], "string concatenation"
        return lit, s[i:j + 1], ""
    if c == "`":
        j, parts = i + 1, []
        while j < len(s) and s[j] != "`":
            if s[j] == "\\": parts.append(s[j + 1:j + 2]); j += 2; continue
            if s[j:j + 2] == "${":
                depth, k = 1, j + 2
                while k < len(s) and depth:
                    depth += (s[k] == "{") - (s[k] == "}"); k += 1
                parts.append("{param}"); j = k; continue
            parts.append(s[j]); j += 1
        tpl, raw = "".join(parts), s[i:j + 1]
        if tpl.startswith("{param}"):
            return None, raw, "path starts with an expression"
        return tpl, raw, ""
    m = re.match(r"[^,)\n]{0,60}", s[i:])
    return None, m.group(0).strip(), "path is not a literal"


def normalise(path, base=""):
    """'/driver/tasks/{param}/status?x=1' (+ base) → '/api/v1/driver/tasks/{param}/status'."""
    path = re.split(r"[?#]", path, 1)[0]
    if re.match(r"https?://", path):
        return None
    segs = [("{param}" if "{param}" in s else s) for s in path.split("/") if s]
    full = "/" + "/".join(segs)
    return ("/" + base.strip("/") + full if base.strip("/") else full).rstrip("/") or "/"


def clients(src, rel):
    """Names in this file that are HTTP clients → {name: has_base_url}."""
    out = {}
    for m in re.finditer(r"import\s+(\w+)\s*(?:,\s*\{[^}]*\}\s*)?from\s+[\"']([^\"']+)[\"']", src):
        name, mod = m.groups()
        if mod == "axios": out[name] = False
        elif re.search(r"(^|/)api$", mod): out[name] = True
    for m in re.finditer(r"import\s*\{([^}]*)\}\s*from\s+[\"']([^\"']*(?:^|/)api)[\"']", src):
        for part in m.group(1).split(","):
            a = part.strip().split(" as ")
            if a[0].strip() in ("api", "default"): out[a[-1].strip()] = True
    for m in re.finditer(r"(?:const|let)\s+(\w+)\s*=\s*axios\.create\(", src):
        out[m.group(1)] = True
    return out


def base_url(tree, api_file="frontend/src/services/api.ts"):
    m = re.search(r"baseURL:\s*[\"'`]([^\"'`]*)[\"'`]", tree.read(api_file) or "")
    return m.group(1) if m else ""


def functions(clean):
    """[(start_line, end_line, name)] — top-level-ish function regions, each ending where the next one at the same
    or a shallower indent begins."""
    lines, starts = clean.split("\n"), []
    for n, l in enumerate(lines, 1):
        m = FN_START.match(l)
        if m:
            starts.append((n, len(m.group(1) if m.group(1) is not None else m.group(3)), m.group(2) or m.group(4)))
    out = []
    for k, (n, ind, name) in enumerate(starts):
        end = next((s[0] - 1 for s in starts[k + 1:] if s[1] <= ind), len(lines))
        out.append((n, end, name))
    return out


def declarations(clean):
    """[(start_line, end_line, name)] of top-level interface / type / enum / class declarations."""
    lines = clean.split("\n")
    marks = [(n, DECL.match(l).group(2)) for n, l in enumerate(lines, 1) if DECL.match(l)]
    tops = [n for n, l in enumerate(lines, 1) if re.match(r"(?:export\s|const\s|let\s|function\s|async\s|interface\s|type\s|enum\s|class\s|declare\s|import\s)", l)]
    out = []
    for n, name in marks:
        end = next((t - 1 for t in tops if t > n), len(lines))
        out.append((n, end, name))
    return out


def scan_file(src, rel, base):
    clean = strip_comments(src)
    names = clients(clean, rel)
    if not names:
        return []
    fns, lines, out = functions(clean), clean.split("\n"), []
    pat = re.compile(r"(?<![\w.$])(" + "|".join(map(re.escape, names)) + r")\s*\.\s*(" + "|".join(VERBS) + r")\b")
    for m in pat.finditer(clean):
        i = _skip_ws(clean, m.end())
        rtype = None
        if clean[i:i + 1] == "<":
            rtype, i = _generic(clean, i)
            i = _skip_ws(clean, i)
        if clean[i:i + 1] != "(":
            continue
        line = clean.count("\n", 0, m.start()) + 1
        tpl, raw, why = _first_arg(clean, i + 1)
        path = None
        if tpl is not None:
            path = normalise(tpl, base if names[m.group(1)] else "")
            if path is None: why = "absolute URL (not this API)"
        inner = [f for f in fns if f[0] <= line <= f[1]]
        fn = max(inner, key=lambda f: f[0]) if inner else (line, line, "")
        body = "\n".join(lines[fn[0] - 1:fn[1]])
        out.append({"method": m.group(2).upper(), "path": path, "raw": raw, "file": rel, "line": line,
                    "function": fn[2], "fn_start": fn[0], "fn_end": fn[1],
                    "response_type": re.sub(r"\s+", " ", rtype).strip() if rtype else None,
                    "mappers": sorted(set(re.findall(r"\b(map[A-Z]\w*)\s*\(", body))), "dynamic": why})
    return out


def source_files(tree, prefix="frontend/src"):
    return [f for f in tree.files(prefix, (".ts", ".tsx"))
            if not re.search(r"\.(test|spec)\.tsx?$|\.d\.ts$|/__tests__/|/__mocks__/|/test/", f)]


def calls(tree, prefix="frontend/src"):
    base, out = base_url(tree), []
    for rel in source_files(tree, prefix):
        src = tree.read(rel) or ""
        if "axios" in src or "api" in src:
            out += scan_file(src, rel, base)
    return out
