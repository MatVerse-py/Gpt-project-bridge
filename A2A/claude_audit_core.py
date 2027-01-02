#!/usr/bin/env python3
"""Local, read-only audit of a repository folder. Standard library only, no network; the
audited code is parsed, never run. Usage: claude_audit_core.py FOLDER
COMPUTED = observed directly in the file. INFERRED = a rule of thumb, confirm by hand.
It does not read git history, judge architecture or prove that a project is secure."""
import ast, json, os, re, sys, tomllib, warnings
from pathlib import Path
from urllib.parse import unquote
MAX_BYTES = 2_000_000
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".tox", "vendor"}
SECRETS = [("GitHub token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{60,})")),
           ("AWS access key id", re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b")),
           ("private key", re.compile(r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----")),
           ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{20,}")),
           ("Google API key", re.compile(r"\bAIza[A-Za-z0-9_-]{35}\b")),
           ("Hugging Face token", re.compile(r"\bhf_[A-Za-z]{34}\b"))]
KEY_BODY = re.compile(r"(\\[nr]|\s)*([A-Za-z0-9+/=]{4}|Proc-Type|DEK-Info)")
LINK = re.compile(r"!?\[[^\]]*\]\((?:<([^>]+)>|([^)\s]+))(?:\s+[\"'][^)]*)?\)")
LICENSE_FILE = re.compile(r"(licen[sc]e|copying|unlicense)([.-].*)?\Z", re.I)
LICENSE_CLAIM = re.compile(r"\b(?:MIT|Apache|GPL|BSD|MPL)\b.*\blicen[sc]e\b|\blicen[sc](?:e|a|ed)\b.*\b(?:MIT|Apache|GPL|BSD|MPL)\b", re.I)
ALIAS = {"yaml": "pyyaml", "sklearn": "scikit-learn", "cv2": "opencv-python", "pil": "pillow", "bs4": "beautifulsoup4", "dotenv": "python-dotenv",
         "jwt": "pyjwt", "nacl": "pynacl", "dateutil": "python-dateutil", "crypto": "pycryptodome", "git": "gitpython", "serial": "pyserial", "fitz": "pymupdf", "docx": "python-docx", "pptx": "python-pptx", "psycopg2": "psycopg2-binary", "attr": "attrs", "telebot": "pytelegrambotapi", "telegram": "python-telegram-bot", "pkg_resources": "setuptools"}
URL_LOGIN = re.compile(r"(?<=://)[^/\s:@]+:[^/\s@]+(?=@)")
LONG = re.compile(r"[A-Za-z0-9+/_=-]{32,}")
JSON_PART = re.compile(r'"(?:\\.|[^"\\\n])*"|//[^\n]*|/\*.*?\*/', re.S)
EMPTY = re.compile(r"\s*\Z")
HEX = re.compile(r"[0-9a-fA-F_-]+\Z")
NEAR_SECRET = re.compile(r"senha|passw|pwd|secret|segredo|token|credencia|credential|(?<![a-z])(?:api)?key(?![a-z])|chave", re.I)
def readable(s):
    """Is a long run of letters and digits an ordinary name? Most of it must be words; in doubt the answer is no."""
    if HEX.match(s): return False
    if NEAR_SECRET.search(s): return False                                  # "senha_..." : what follows may be the password
    pieces = [p for p in re.split(r"[-_+=]+", s) if p]; words = total = same = 0; last = None
    for p in pieces:
        same = same + 1 if len(p) == last else 1; last = len(p)
        if same == 4: return False                                          # groups of one size: a licence key
        numbers, humps = re.findall(r"\d+", p), re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+", p)
        if len(numbers) > 1 or any(len(n) > 8 for n in numbers) or sum(len(h) < 3 for h in humps) > 1: return False
        good = 0
        for h in humps:
            word = len(h) > 3 and re.search(r"[aeiouy]", h, re.I) and not re.search(r"[^aeiouy]{5}|[aeiou]{4}", h, re.I)
            if len(h) > 20: return False
            good += len(h) if word else 0
        if len(p) > 4 and not p.isdigit() and (good * 4 < len(p) * 3 or re.search(r"[A-Z]{2}", p) and re.search(r"[a-z]", p)): return False              # five or more characters must be words almost whole
        words += good; total += len(p)
    return len(pieces) + len(re.findall(r"[a-z][A-Z]", s)) > 2 and words * 2 >= total
def mask(m):
    s = m.group(); mixed = lambda x: re.search(r"[0-9]", x) and re.search(r"[A-Za-z]", x) and not readable(x)
    if "/" not in s: return "[REDACTED]" if mixed(s) else s
    return "/".join("[REDACTED]" if len(x) >= 32 and mixed(x) and not HEX.match(x) else x for x in s.split("/"))   # a hash in a path stays: it is how the file is found
def redact(text):
    """Every string of the report passes here, whole, before any shortening."""
    for _, rx in SECRETS: text = rx.sub("[REDACTED]", text)
    text = URL_LOGIN.sub("[REDACTED]", text)
    return LONG.sub(mask, text)
def json_comments(t): return any(m.group()[0] == "/" for m in JSON_PART.finditer(t))
norm = lambda s: re.sub(r"[-_.]+", "-", s).lower()

def unique(pairs):
    o = {}
    for k, v in pairs:
        if k in o: raise KeyError(k)
        o[k] = v
    return o

def dependencies(name, t):
    """Names declared in a dependency file; comments never count."""
    if name.endswith((".txt", ".in")):
        out = set()
        for l in t.split("\n"):
            out.update(norm(x) for x in re.findall(r"[#&]egg=([A-Za-z0-9._-]+)", l))
            m = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", l)
            if m: out.add(norm(m.group(1)))
        return out
    if name.endswith(".toml"):
        try: d = tomllib.loads(t)
        except tomllib.TOMLDecodeError: d = None
        if d is not None:
            proj, poetry = d.get("project") or {}, (d.get("tool") or {}).get("poetry") or {}; specs = []
            def take(x):
                if isinstance(x, str): specs.append(x)
                elif isinstance(x, list): [take(y) for y in x]
                elif isinstance(x, dict): [take(y) for y in x.values()]
            for x in (proj.get("dependencies"), proj.get("optional-dependencies"), d.get("dependency-groups"), (d.get("build-system") or {}).get("requires")): take(x)
            for g in [poetry, *(poetry.get("group") or {}).values()]:
                for k in ("dependencies", "dev-dependencies"): specs += list(g.get(k) or {})
            return {norm(m.group(1)) for x in specs if (m := re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", x))}
    return {norm(w) for l in t.split("\n") for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9._-]*", l.split("#")[0])}

def imports(tree):
    """Third-party candidates. An import inside try is optional by convention, so it is left out."""
    def walk(node, guarded):
        for c in ast.iter_child_nodes(node):
            if isinstance(c, ast.Import) and not guarded: yield from ((a.name.split(".")[0], c.lineno) for a in c.names)
            elif isinstance(c, ast.ImportFrom) and not guarded and not c.level and c.module: yield c.module.split(".")[0], c.lineno
            else: yield from walk(c, guarded or isinstance(c, ast.Try))
    return walk(tree, False)

NAMED = re.compile(r"(?<![\w.-])([A-Za-z_]\w*)\.py(?!\w)")
STARTED = re.compile(r"\bpython3?[ \t]+(?:-[A-Za-z]+[ \t]+)*(?:\.[/\\])?([A-Za-z_]\w*)[/\\][\w./\\-]*\.py(?!\w)")
ELSEWHERE = re.compile(r"://|(?:site|dist)-packages|[/\\]lib[/\\]python", re.I)
LIBRARY_PY = {"discord", "web", "bottle", "six", "peewee", "sh", *ALIAS}      # libraries called name.py, or well known under another name
def own_names(t):
    """Modules that a pyproject.toml calls part of the project itself."""
    try: d = tomllib.loads(t)
    except tomllib.TOMLDecodeError: return set()
    def at(x, *keys):
        for k in keys: x = x.get(k) if isinstance(x, dict) else None
        return x
    out = [at(d, "project", "name"), at(d, "tool", "poetry", "name")]
    for k in (("tool", "setuptools", "py-modules"), ("tool", "setuptools", "packages"), ("tool", "poetry", "packages")):
        if isinstance(v := at(d, *k), list): out += [at(x, "include") if isinstance(x, dict) else x for x in v]
    for k in (("project", "scripts"), ("project", "gui-scripts"), ("tool", "poetry", "scripts")):
        if isinstance(v := at(d, *k), dict): out += v.values()
    return {norm(re.split(r"[.:/]", x)[0]) for x in out if isinstance(x, str) and x}
def signs(texts):
    """{module: where the project itself speaks of it as its own file}, the first place in order of name and line."""
    out = {}
    for n in sorted(texts):
        for i, l in enumerate(texts[n].split("\n"), 1):
            if ".py" not in l: continue
            for m in NAMED.finditer(l):
                if m.group(1) not in out and not ELSEWHERE.search(re.split(r"[\s\"'()<>]", l[max(0, m.start() - 300):m.start()])[-1]): out[m.group(1)] = f"{n}, line {i}"
            for m in STARTED.finditer(l): out.setdefault(m.group(1), f"{n}, line {i}")
    return out
def project_module(mod, named, own, declared, hidden):
    """Where the project calls this absent module its own, or None. Nothing is said of a module that may be behind a shortcut or compiled."""
    if mod in hidden or mod.lower() in LIBRARY_PY or norm(mod + ".py") in declared: return None
    return re.sub("[\ud800-\udfff]", "\ufffd", named[mod]) if mod in named else "pyproject.toml" if norm(mod) in own else None

def audit(root):
    root = Path(root).resolve(); texts, skipped, findings, names = {}, [], [], set()
    def add(rule, sev, cls, file, line, evidence): findings.append({"rule": rule, "severity": sev, "class": cls, "file": file, "line": line, "evidence": redact(evidence)[:140]})
    for base, dirs, files in os.walk(root):
        for x in sorted(dirs):
            if (Path(base) / x).is_symlink(): skipped.append({"file": (Path(base) / x).relative_to(root).as_posix(), "reason": "symlink"})
        dirs[:] = sorted(x for x in dirs if x not in SKIP_DIRS and not (Path(base) / x).is_symlink())
        names.update(Path(base, x).relative_to(root).as_posix() for x in dirs)
        for n in sorted(files):
            p = Path(base) / n; rel = p.relative_to(root).as_posix(); names.add(rel)
            if p.is_symlink(): skipped.append({"file": rel, "reason": "symlink"}); continue
            if not p.is_file(): skipped.append({"file": rel, "reason": "not a regular file"}); continue
            if p.stat().st_size > MAX_BYTES: skipped.append({"file": rel, "reason": "larger than 2 MB"}); continue
            raw = p.read_bytes()
            if b"\0" in raw: skipped.append({"file": rel, "reason": "binary"}); continue
            texts[rel] = raw.decode("utf-8-sig", errors="replace")
    has_license = any("/" not in n and LICENSE_FILE.match(n) for n in names); claimed = False
    declared, manifest, own, named = set(), False, set(), None
    for n, t in texts.items():
        b = n.rsplit("/", 1)[-1].lower()
        if re.search(r"(^|/)requirements/[^/]+\.(txt|in)\Z", n.lower()) or re.match(r"(.*requirements.*\.(txt|in)|pyproject\.toml|setup\.(py|cfg)|pipfile|environment\.ya?ml)\Z", b):
            manifest = True; declared |= dependencies(b, t)
            if b == "pyproject.toml": own |= own_names(t)
    local = {norm(part) for n in names if n.endswith(".py") for part in n[:-3].split("/")}
    hidden = {s["file"].rsplit("/", 1)[-1] for s in skipped if s["reason"] == "symlink"} | {n.rsplit("/", 1)[-1].split(".")[0] for n in names if n.endswith((".so", ".pyd", ".pyx"))}
    for n, t in texts.items():
        lines, b = t.split("\n"), n.rsplit("/", 1)[-1]
        for i, l in enumerate(lines, 1):
            near = None
            for what, rx in SECRETS:
                real = []                                                   # every match counts: a sample or a bare header never hides a key after it
                for m in rx.finditer(l):
                    if "EXAMPLE" in m.group(): continue
                    if what == "private key":                               # a header alone is a pattern or a doc; the key starts here or on the next line
                        near = near or "\n".join(lines[i - 1:i + 1])
                        if not KEY_BODY.match(near, m.end()): continue
                    real.append(m.group())
                if real: add("SECRET", "HIGH", "INFERRED", n, i, f"{what} pattern, {len(real[0])} characters, starts with {real[0][:4]}…" + (f"; {len(real)} matches in this line" if len(real) > 1 else ""))
        if b == ".env" or b.startswith(".env.") and not re.search(r"example|sample|template|dist", b): add("ENV_FILE", "MEDIUM", "INFERRED", n, 1, "environment file stored in the folder")
        start = next((i for i, l in enumerate(lines, 1) if re.match(r"<{7} ", l)), 0)
        conflict = start and any(re.match(r">{7} ", l) for l in lines[start:])
        if conflict: add("MERGE_CONFLICT", "HIGH", "COMPUTED", n, start, "unresolved conflict markers")
        if n.endswith(".py") and not conflict:
            try:
                with warnings.catch_warnings(): warnings.simplefilter("ignore"); tree = ast.parse(t)
            except SyntaxError as e: add("PYTHON_SYNTAX", "HIGH", "COMPUTED", n, e.lineno or 1, f"{e.msg} (Python {sys.version_info[0]}.{sys.version_info[1]})")
            except (ValueError, RecursionError, MemoryError) as e: skipped.append({"file": n, "reason": "not parsed: " + type(e).__name__})
            else:
                seen = set()
                for mod, line in imports(tree):
                    if mod in seen or mod in sys.stdlib_module_names or norm(mod) in local: continue
                    seen.add(mod)
                    if norm(mod) not in declared and ALIAS.get(mod.lower(), norm(mod)) not in declared:
                        if named is None: named = signs(texts)
                        if place := project_module(mod, named, own, declared, hidden): add("MODULE_NOT_FOUND", "MEDIUM", "INFERRED", n, line, f"imports {mod}; no such file was read, and the project names it in {place}"); continue
                        add("UNDECLARED_DEPENDENCY", "MEDIUM", "INFERRED", n, line, f"imports {mod}; " + ("no declaration found in the dependency files" if manifest else "the project has no dependency file"))
        if n.endswith(".json"):
            try: json.loads(t, object_pairs_hook=unique)
            except KeyError as e: add("DUPLICATE_JSON_KEY", "MEDIUM", "COMPUTED", n, 1, f"key {e.args[0]!r} appears twice in one object")
            except json.JSONDecodeError as e:
                if json_comments(t): skipped.append({"file": n, "reason": "JSON with comments, not checked"})
                else: add("INVALID_JSON", "HIGH", "COMPUTED", n, e.lineno, "the file is empty" if EMPTY.match(t) else e.msg)
            except RecursionError: skipped.append({"file": n, "reason": "not parsed: RecursionError"})
        if n.lower().endswith(".md"):
            fence = False
            for i, l in enumerate(lines, 1):
                if re.match(r"\s*(```|~~~)", l): fence = not fence; continue
                if fence: continue
                if "/" not in n and b.lower().startswith("readme") and not has_license and not claimed and LICENSE_CLAIM.search(l):
                    claimed = True; add("LICENSE_CLAIM_WITHOUT_FILE", "HIGH", "COMPUTED", n, i, l.strip())
                for m in LINK.finditer(re.sub(r"`[^`]*`", "", l)):
                    target = unquote((m.group(1) or m.group(2)).split("#")[0].split("?")[0])
                    if not target or re.match(r"[a-z][a-z0-9+.-]*:|//", target, re.I): continue
                    rel = os.path.normpath(target.lstrip("/") if target.startswith("/") else os.path.join(os.path.dirname(n), target)).replace(os.sep, "/")
                    if rel != "." and not rel.startswith("..") and rel not in names and not set(rel.split("/")) & SKIP_DIRS: add("BROKEN_LINK", "LOW", "COMPUTED", n, i, f"target not found: {target}")
    if not has_license and not claimed: add("NO_LICENSE", "MEDIUM", "COMPUTED", ".", 0, "no license file at the root")
    for f in findings + skipped: f["file"] = redact(f["file"])
    findings.sort(key=lambda f: ({"HIGH": 0, "MEDIUM": 1, "LOW": 2}[f["severity"]], f["file"], f["line"], f["rule"], f["evidence"]))
    return {"tool": "claude_audit_core/4", "files_read": len(texts), "skipped": sorted(skipped, key=lambda s: s["file"]), "findings": findings,
            "limits": "secret detection and masking follow known patterns, review before sharing; working files only, no git history; INFERRED needs human confirmation; absence of findings is not proof of safety"}

if __name__ == "__main__":
    if len(sys.argv) != 2 or not Path(sys.argv[1]).is_dir(): raise SystemExit(__doc__)
    print(json.dumps(audit(sys.argv[1]), indent=1, ensure_ascii=False))
