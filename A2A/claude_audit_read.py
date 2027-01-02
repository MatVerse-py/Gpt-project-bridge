#!/usr/bin/env python3
"""Audit a folder and say what could not be read. Local, read-only, in front of claude_audit_core and claude_audit_report.
  claude_audit_read.py FOLDER                       report in Portuguese; keep it OUTSIDE the folder
  claude_audit_read.py FOLDER --json                the findings as JSON, always valid UTF-8
  claude_audit_read.py FOLDER --verify report.md    rebuild the report and compare
Exit code: 0 = done or equal, 1 = different, 2 = nothing could be produced. Gaps are also told on stderr.
- A file or folder that cannot be read becomes an entry "... not readable: why" in `skipped`, the JSON gains
  "complete": false, and the report opens with a warning. The rest is audited as usual.
- A thing is not called missing if it may be in what was not read: such a link is listed as not checked, and an
  undeclared dependency says that the declaration may be there.
- A name that is not UTF-8 is shown with U+FFFD; `file_bytes` has its bytes in hex, after masking.
- If everything can be read and every name is UTF-8, the output is byte for byte that of the two older tools.
The rules are those of claude_audit_core, run unchanged over one reading of the folder kept in memory; the folder is
read twice and must give the same content and the same gaps.
Limits: the result depends on who runs it, since permissions differ. A file that reads as something else than what
is on the disk is not noticed. Folders ignored by rule (node_modules, build, ...) are named in the report, not in the
JSON. Mistakes of claude_audit_core and its pattern-based masking stay: a person reviews before sharing."""
import contextlib, hashlib, importlib.util, json, os, re, stat, sys
from collections import Counter
from pathlib import Path, PurePosixPath
from types import SimpleNamespace
import claude_audit_core, claude_audit_report
from claude_audit_report import Refused, code, count
WHY = {"permission denied": "sem permissão de leitura", "read error": "erro de leitura"}
UNREAD = {f"{kind} not readable: {w}": f"{nome} que não pôde ser lid{fim}: {pt}" for kind, nome, fim in (("folder", "pasta", "a"), ("file", "arquivo", "o")) for w, pt in WHY.items()}
LINK_GAP = "link into an unread folder, not checked"
SHOWN = 10

def private(module):
    """A second instance of a module, so that what is changed here does not reach the original."""
    spec = importlib.util.spec_from_file_location(module.__name__ + "_private", module.__file__); new = importlib.util.module_from_spec(spec); spec.loader.exec_module(new); return new
core, paper = private(claude_audit_core), private(claude_audit_report)
paper.REASONS = {**paper.REASONS, **UNREAD, LINK_GAP: "tem link para dentro de uma pasta que não pôde ser lida; o link não foi verificado"}

class View:
    """One reading of a folder: what the core asks of the disk, answered from memory."""
    def __init__(self): self.folders, self.kind, self.data, self.size = {"": ([], [])}, {}, {}, {}
    def add(self, rel, folder=False):
        base, _, name = rel.rpartition("/"); self.folders[base][not folder].append(name)
    def audit(self):
        view = self
        class Seen(PurePosixPath):
            def rel(self): return self.relative_to("/r").as_posix()
            def resolve(self): return self
            def is_symlink(self): return view.kind.get(self.rel()) in ("symlink", "gap")      # an unread file: its name exists, its content does not
            def is_file(self): return self.rel() in view.size
            def stat(self): return SimpleNamespace(st_size=view.size[self.rel()])
            def read_bytes(self): return view.data[self.rel()]
        def walk(_):
            todo = [""]
            while todo:
                rel = todo.pop(); dirs, files = map(list, view.folders[rel]); yield "/r/" + rel, dirs, files
                todo += [f"{rel}/{x}" if rel else x for x in reversed(dirs)]
        core.Path, core.os = Seen, SimpleNamespace(walk=walk, path=os.path, sep=os.sep); return core.audit("/r")

def reason(kind, e): return f"{kind} not readable: " + ("permission denied" if isinstance(e, PermissionError) else "read error")

def content(path):
    """(bytes or None if large, size, sha256), or None if it is not a regular file. Never follows a shortcut, never waits for a pipe."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode): return None
        h, kept, size = hashlib.sha256(), [], 0
        while block := os.read(fd, 1 << 20):
            h.update(block); size += len(block)
            if size <= core.MAX_BYTES: kept.append(block)
        return (b"".join(kept) if size <= core.MAX_BYTES else None), size, h.hexdigest()
    finally: os.close(fd)

def scan(root):
    """(view, gaps {name: reason}, fingerprint, ignored folders). Without gaps, the fingerprint is the one of claude_audit_report."""
    view, gaps, rows, ignored, todo = View(), {}, [], [], [""]
    while todo:
        here = todo.pop(); join = lambda n: f"{here}/{n}" if here else n
        try:
            with os.scandir(root / here) as it: entries = sorted(it, key=lambda e: e.name)
        except OSError as e:
            if not here: raise Refused("cannot read the folder: " + type(e).__name__) from None
            gaps[here] = reason("folder", e); rows.append((here, "unread")); continue
        for e in entries:
            rel = join(e.name)
            try: link = e.is_symlink()
            except OSError as x: link = False; gaps[rel] = reason("file", x); view.add(rel); view.kind[rel] = "gap"; rows.append((rel, "unread")); continue
            try: folder = e.is_dir()        # a shortcut to a folder counts as one, as in os.walk
            except OSError: folder = False
            view.add(rel, folder)
            if link: view.kind[rel] = "symlink"; rows.append((rel, "symlink")); folder and view.folders.setdefault(rel, ([], [])); continue
            if folder:
                view.folders[rel] = ([], [])
                if e.name in core.SKIP_DIRS: ignored.append(rel)
                else: todo.append(rel); rows.append((rel, "folder"))
                continue
            try: got = content(root / rel) if e.is_file(follow_symlinks=False) else None
            except OSError as x: gaps[rel] = reason("file", x); view.kind[rel] = "gap"; rows.append((rel, "unread")); continue
            if got is None: rows.append((rel, "special")); continue
            view.data[rel], view.size[rel] = got[:2]; rows.append((rel, got[2]))
    return view, gaps, hashlib.sha256(json.dumps(sorted(rows)).encode()).hexdigest(), sorted(ignored)

def declares(rel):
    """Would the core read dependencies from a file with this name? Asked to the core itself."""
    v = View(); parts = rel.split("/")
    for i in range(1, len(parts)): p = "/".join(parts[:i]); v.add(p, True); v.folders[p] = ([], [])
    for n, t in ((rel, b"x\n"), ("probe.py", b"import zz_probe\n")):
        if n not in v.size: v.add(n); v.data[n], v.size[n] = t, len(t)
    return any(f["rule"] == "UNDECLARED_DEPENDENCY" and "no dependency file" not in f["evidence"] for f in v.audit()["findings"])

def hidden_links(view, folders):
    """Links of the documents that were read whose target is inside an unread folder, as the core would report them."""
    found = Counter()
    for n, raw in view.data.items():
        if not folders or raw is None or not n.lower().endswith(".md"): continue
        for i, l in enumerate(raw.decode("utf-8-sig", errors="replace").split("\n"), 1):
            for x in core.LINK.finditer(re.sub(r"`[^`]*`", "", l)):
                target = core.unquote((x.group(1) or x.group(2)).split("#")[0].split("?")[0])
                rel = os.path.normpath(target.lstrip("/") if target.startswith("/") else os.path.join(os.path.dirname(n), target))
                if any(rel.startswith(f + "/") for f in folders): found[core.redact(n), i, core.redact(f"target not found: {target}")[:140]] += 1
    return found

def examine(folder):
    if sys.getfilesystemencoding() != "utf-8": raise Refused("file names must be read as UTF-8: run with PYTHONUTF8=1")
    root = Path(folder).resolve(); view, gaps, mark, ignored = scan(root)
    if scan(root)[1:] != (gaps, mark, ignored): raise Refused("the folder changed during the audit")
    r = view.audit()
    if gaps:
        for rel, why in gaps.items():
            if view.kind.get(rel) == "gap": r["skipped"].remove({"file": core.redact(rel), "reason": "symlink"})
            r["skipped"].append({"file": core.redact(rel), "reason": why})
        folders = [g for g in gaps if view.kind.get(g) != "gap"]; links = hidden_links(view, folders); doubt = bool(folders) or any(map(declares, gaps)); kept = []
        for f in r["findings"]:
            at = f["file"], f["line"], f["evidence"]
            if f["rule"] == "BROKEN_LINK" and links[at] > 0:
                links[at] -= 1; entry = {"file": f["file"], "reason": LINK_GAP}
                if entry not in r["skipped"]: r["skipped"].append(entry)
                continue
            if f["rule"] == "UNDECLARED_DEPENDENCY" and doubt: f["evidence"] = f["evidence"].split(";")[0] + "; the declaration may be in what was not read"
            if f["rule"] == "MODULE_NOT_FOUND" and folders: f["evidence"] = f["evidence"].split(";")[0] + "; it looks like a file of the project and may be in what was not read"
            kept.append(f)
        r["findings"] = kept; r["skipped"].sort(key=lambda s: (s["file"], s["reason"])); r["complete"] = False
    return r, gaps, mark, ignored

def audit(folder): return examine(folder)[0]

def odd(r): return any(re.search("[\ud800-\udfff]", x["file"]) for x in r["findings"] + r["skipped"])
def dumps(r):
    def clean(x):
        raw = x["file"].encode("utf-8", "surrogateescape")
        try: raw.decode("utf-8"); return x
        except UnicodeDecodeError: return {**x, "file": re.sub("[\ud800-\udfff]", "\ufffd", x["file"]), "file_bytes": raw.hex()}
    return (json.dumps({**r, "findings": [*map(clean, r["findings"])], "skipped": [*map(clean, r["skipped"])]}, indent=1, ensure_ascii=False) + "\n").encode("utf-8")

def tally(gaps):
    n = sum(w.startswith("folder") for w in gaps.values()); files = len(gaps) - n; parts = [count(n, "pasta", "pastas")] * bool(n) + [count(files, "arquivo", "arquivos")] * bool(files)
    return " e ".join(parts) + (" não pôde ser lid" if len(gaps) == 1 else " não puderam ser lid") + ("o" if files else "a") + "s" * (len(gaps) > 1)

def report(folder):
    r, gaps, mark, ignored = examine(folder); text = paper.render(r, mark, ignored)
    if not gaps and not odd(r): return text
    # Lines written by the template are replaced whole. Text of the repository cannot form any of them: it is always inside a code span.
    lines, out = text.split("\n"), []; sha = lambda b: hashlib.sha256(b).hexdigest()
    for l in lines:
        if l.startswith("- Resultado do segundo comando: "): l = f"- Resultado do segundo comando: {code(sha(dumps(r)))}"
        elif l == "python3 claude_audit_report.py PASTA --verify relatorio.md": l = "python3 claude_audit_read.py PASTA --verify relatorio.md"
        elif l == "python3 claude_audit_core.py PASTA | sha256sum": l = "python3 claude_audit_read.py PASTA --json | sha256sum"
        elif gaps and l.startswith("Nenhum achado nas regras verificadas."): l = f"Nenhum achado no que foi lido, mas {tally(gaps)}. O resultado está incompleto e não prova que o repositório seja seguro."
        elif gaps and l.startswith("Com a mesma pasta, as mesmas ferramentas"): l = l.replace("Com a mesma pasta,", "Com a mesma pasta, as mesmas permissões de leitura,", 1)
        out.append(l)
        if l.startswith("- Gerador deste relatório: "): out.append(f"- Leitor da pasta {code('claude_audit_read.py')}: {code(sha(Path(__file__).read_bytes()))}")
        if gaps and l == "## Resumo":
            out += ["", f"**Auditoria incompleta:** {tally(gaps)}. Pode haver problemas ali que este relatório não mostra. Dê permissão de leitura, ou corrija o erro, e repita.", ""]
            out += [f"- {code(core.redact(g))}: {UNREAD[gaps[g]]}" for g in sorted(gaps)[:SHOWN]]
            if len(gaps) > SHOWN: out.append(f"- e mais {len(gaps) - SHOWN}, na seção “O que não foi examinado”.")
    return "\n".join(out)

def main(a):
    if not a or not Path(a[0]).is_dir() or a[1:] not in ([], ["--json"]) and (len(a) != 3 or a[1] != "--verify"): print(__doc__, file=sys.stderr); return 2
    try:
        before = Path(a[2]).read_bytes() if len(a) == 3 else None
        if len(a) == 2: r = audit(a[0]); new = dumps(r); partial = "complete" in r
        else: new = report(a[0]).encode(); partial = b"\n**Auditoria incompleta:**" in new
    except (Refused, OSError) as e: print(f"HOLD: {e}", file=sys.stderr); return 2
    if partial: print("WARNING: part of the folder could not be read; the result says which part", file=sys.stderr)
    if before is None: sys.stdout.buffer.write(new); return 0
    if before == new: print("IGUAL: o relatório corresponde a esta pasta e a estas ferramentas"); return 0
    x, y = before.split(b"\n"), new.split(b"\n"); n = next((i for i, (p, q) in enumerate(zip(x, y), 1) if p != q), min(len(x), len(y)) + 1)
    print(f"DIFERENTE: primeira diferença na linha {n}"); return 1

if __name__ == "__main__":
    with contextlib.suppress(AttributeError): sys.stdout.reconfigure(encoding="utf-8"); sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    if sys.getfilesystemencoding() != "utf-8" and not sys.flags.utf8_mode: os.execv(sys.executable, [sys.executable, "-X", "utf8", *sys.orig_argv[1:]])
    raise SystemExit(main(sys.argv[1:]))
