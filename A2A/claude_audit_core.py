#!/usr/bin/env python3
"""Local, read-only audit of a repository folder. Standard library only, no network; the
audited code is parsed, never run. Usage: claude_audit_core.py FOLDER
COMPUTED = observed directly in the file. INFERRED = a rule of thumb, confirm by hand.
It does not read git history, judge architecture or prove that a project is secure."""
import ast, json, os, re, sys, warnings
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
LINK = re.compile(r"!?\[[^\]]*\]\((?:<([^>]+)>|([^)\s]+))(?:\s+[\"'][^)]*)?\)")
LICENSE_FILE = re.compile(r"(licen[sc]e|copying|unlicense)([.-].*)?\Z", re.I)
LICENSE_CLAIM = re.compile(r"\b(?:MIT|Apache|GPL|BSD|MPL)\b.*\blicen[sc]e\b|\blicen[sc](?:e|a|ed)\b.*\b(?:MIT|Apache|GPL|BSD|MPL)\b", re.I)
ALIAS = {"yaml": "pyyaml", "sklearn": "scikit-learn", "cv2": "opencv-python", "pil": "pillow", "bs4": "beautifulsoup4", "dotenv": "python-dotenv",
         "jwt": "pyjwt", "nacl": "pynacl", "dateutil": "python-dateutil", "crypto": "pycryptodome", "git": "gitpython", "serial": "pyserial", "fitz": "pymupdf", "docx": "python-docx", "pptx": "python-pptx", "psycopg2": "psycopg2-binary", "attr": "attrs", "telebot": "pytelegrambotapi", "telegram": "python-telegram-bot", "pkg_resources": "setuptools"}
norm = lambda s: re.sub(r"[-_.]+", "-", s).lower()

def unique(pairs):
    o = {}
    for k, v in pairs:
        if k in o: raise KeyError(k)
        o[k] = v
    return o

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
    def add(rule, sev, cls, file, line, evidence): findings.append({"rule": rule, "severity": sev, "class": cls, "file": file, "line": line, "evidence": evidence})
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
            manifest = True; declared.update(norm(w) for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9._-]*", t))
    local = {norm(part) for n in names if n.endswith(".py") for part in n[:-3].split("/")}
    for n, t in texts.items():
        lines, b = t.split("\n"), n.rsplit("/", 1)[-1]
        for i, l in enumerate(lines, 1):
            for what, rx in SECRETS:
                m = rx.search(l)
                if what == "private key" and m and not re.match(r"(\\[nr]|\s)*([A-Za-z0-9+/=]{4}|Proc-Type|DEK-Info)", l[m.end():] + "\n" + "\n".join(lines[i:i + 1])): continue  # a header alone is a pattern or a doc
                if m and "EXAMPLE" not in m.group(): add("SECRET", "HIGH", "INFERRED", n, i, f"{what} pattern, {len(m.group())} characters, starts with {m.group()[:4]}…")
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
            except KeyError as e: add("DUPLICATE_JSON_KEY", "MEDIUM", "COMPUTED", n, 1, f"key {e.args[0]!r:.60} appears twice in one object")
            except json.JSONDecodeError as e:
                if not re.search(r"(^|\s)//|/\*", t): add("INVALID_JSON", "HIGH", "COMPUTED", n, e.lineno, e.msg)
            except RecursionError: skipped.append({"file": n, "reason": "not parsed: RecursionError"})
        if n.lower().endswith(".md"):
            fence = False
            for i, l in enumerate(lines, 1):
                if re.match(r"\s*(```|~~~)", l): fence = not fence; continue
                if fence: continue
                if "/" not in n and b.lower().startswith("readme") and not has_license and not claimed and LICENSE_CLAIM.search(l):
                    claimed = True; add("LICENSE_CLAIM_WITHOUT_FILE", "HIGH", "COMPUTED", n, i, l.strip()[:100])
                for m in LINK.finditer(re.sub(r"`[^`]*`", "", l)):
                    target = unquote((m.group(1) or m.group(2)).split("#")[0].split("?")[0])
                    if not target or re.match(r"[a-z][a-z0-9+.-]*:|//", target, re.I): continue
                    rel = os.path.normpath(target.lstrip("/") if target.startswith("/") else os.path.join(os.path.dirname(n), target)).replace(os.sep, "/")
                    if rel != "." and not rel.startswith("..") and rel not in names and not set(rel.split("/")) & SKIP_DIRS: add("BROKEN_LINK", "LOW", "COMPUTED", n, i, f"target not found: {target[:80]}")
    if not has_license and not claimed: add("NO_LICENSE", "MEDIUM", "COMPUTED", ".", 0, "no license file at the root")
    findings.sort(key=lambda f: ({"HIGH": 0, "MEDIUM": 1, "LOW": 2}[f["severity"]], f["file"], f["line"], f["rule"], f["evidence"]))
    return {"tool": "claude_audit_core/1", "files_read": len(texts), "skipped": sorted(skipped, key=lambda s: s["file"]), "findings": findings,
            "limits": "working files only, no git history; INFERRED needs human confirmation; absence of findings is not proof of safety"}

if __name__ == "__main__":
    if len(sys.argv) != 2 or not Path(sys.argv[1]).is_dir(): raise SystemExit(__doc__)
    print(json.dumps(audit(sys.argv[1]), indent=1, ensure_ascii=False))
