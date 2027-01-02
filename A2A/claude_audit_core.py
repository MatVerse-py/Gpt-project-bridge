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
def redact(text):
    """Every string of the report passes here, whole, before any shortening."""
    for _, rx in SECRETS: text = rx.sub("[REDACTED]", text)
    text = URL_LOGIN.sub("[REDACTED]", text)
    return LONG.sub(lambda m: "[REDACTED]" if re.search(r"[0-9]", m.group()) and re.search(r"[A-Za-z]", m.group()) and "/" not in m.group() else m.group(), text)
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
    declared, manifest = set(), False
    for n, t in texts.items():
        b = n.rsplit("/", 1)[-1].lower()
        if re.search(r"(^|/)requirements/[^/]+\.(txt|in)\Z", n.lower()) or re.match(r"(.*requirements.*\.(txt|in)|pyproject\.toml|setup\.(py|cfg)|pipfile|environment\.ya?ml)\Z", b):
            manifest = True; declared |= dependencies(b, t)
    local = {norm(part) for n in names if n.endswith(".py") for part in n[:-3].split("/")}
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
                        add("UNDECLARED_DEPENDENCY", "MEDIUM", "INFERRED", n, line, f"imports {mod}; " + ("no declaration found in the dependency files" if manifest else "the project has no dependency file"))
        if n.endswith(".json"):
            try: json.loads(t, object_pairs_hook=unique)
            except KeyError as e: add("DUPLICATE_JSON_KEY", "MEDIUM", "COMPUTED", n, 1, f"key {e.args[0]!r} appears twice in one object")
            except json.JSONDecodeError as e:
                if json_comments(t): skipped.append({"file": n, "reason": "JSON with comments, not checked"})
                else: add("INVALID_JSON", "HIGH", "COMPUTED", n, e.lineno, e.msg)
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
    return {"tool": "claude_audit_core/3", "files_read": len(texts), "skipped": sorted(skipped, key=lambda s: s["file"]), "findings": findings,
            "limits": "secret detection and masking follow known patterns, review before sharing; working files only, no git history; INFERRED needs human confirmation; absence of findings is not proof of safety"}

if __name__ == "__main__":
    if len(sys.argv) != 2 or not Path(sys.argv[1]).is_dir(): raise SystemExit(__doc__)
    print(json.dumps(audit(sys.argv[1]), indent=1, ensure_ascii=False))
