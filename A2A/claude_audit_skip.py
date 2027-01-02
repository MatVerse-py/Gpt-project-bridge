#!/usr/bin/env python3
"""Audit a folder, name what is ignored by rule, and look for keys in dist, build and vendor. Local, read-only, in front of claude_audit_read.
  claude_audit_skip.py FOLDER                       report in Portuguese; keep it OUTSIDE the folder
  claude_audit_skip.py FOLDER --json                the findings as JSON, always valid UTF-8
  claude_audit_skip.py FOLDER --verify report.md    rebuild the report and compare
Exit code: 0 = done or equal, 1 = different, 2 = nothing could be produced. What was not reached is also told on stderr.
- The JSON gains "ignored": each folder left out by rule, the topmost of each branch. dist, build and vendor are searched for
  keys, and only for keys: no other rule speaks about what is inside. The others (node_modules, .git, venv, ...) are
  named and not opened, also when they are inside dist, build or vendor.
- The search has limits: size of a file, entries and bytes of each folder, entries and bytes of the whole audit. Whatever a
  limit cuts is an entry of `skipped`, "complete" becomes false and the report opens with a warning. So does what cannot be read.
- If no folder is ignored, the output is byte for byte that of claude_audit_read.
Keys have the formats of claude_audit_core. Here every match of a line is examined, since a bundle is often one line.
Limits: binary files are counted, not searched; the content of a file above the limit and of a folder that is not opened is not
covered by --verify; a key in another format, split or encoded is not found; a person confirms each key and reviews
the report before sharing."""
import contextlib, hashlib, json, os, re, stat, sys
from collections import Counter
from pathlib import Path
import claude_audit_read
from claude_audit_report import Refused, code, count
SEARCH = {"dist", "build", "vendor"}
MAX_FILE, MAX_ENTRIES, MAX_BYTES, ALL_ENTRIES, ALL_BYTES = 20_000_000, 10_000, 50_000_000, 40_000, 200_000_000
base = claude_audit_read.private(claude_audit_read); core, examine_read = base.core, base.examine   # a private copy: the original is not altered
LARGE = "larger than the limit, not searched for keys"
FULL = "limit of one folder reached, the rest was not searched for keys"
SPENT = "limit of the whole audit reached, the rest was not searched for keys"
CUT = {LARGE: "maior que o limite; não se procuraram credenciais nele", FULL: "limite por pasta atingido; não se procuraram credenciais no restante dela",
       SPENT: "limite total da auditoria atingido; não se procuraram credenciais no restante dela"}
base.paper.REASONS = {**base.paper.REASONS, **CUT}
KIND = {"binary": ("arquivo binário", "arquivos binários"), "symlink": ("atalho", "atalhos"), "not a regular file": ("item que não é arquivo comum", "itens que não são arquivos comuns")}
BODY = re.compile(r"(\\[nr]|\s)*([A-Za-z0-9+/=]{4}|Proc-Type|DEK-Info)")      # what follows a real private key header, as in the core

def eol(text, i): n = text.find("\n", i); return len(text) if n < 0 else n
def keys(text):
    """[(line, evidence)]: one entry for each kind of key and line, in one pass over the text."""
    out = []
    for what, rx in core.SECRETS:
        line, seen, stop, lines = 1, 0, -1, {}
        for x in rx.finditer(text):
            if "EXAMPLE" in x.group(): continue
            if what == "private key":                          # the key starts on this line or on the next one
                if stop < x.end(): stop, after = eol(text, x.end()), eol(text, eol(text, x.end()) + 1)
                if not BODY.match(text, x.end(), after): continue
            line += text.count("\n", seen, x.start()); seen = x.start(); lines.setdefault(line, [x.group(), 0])[1] += 1
        out += [(l, f"{what} pattern, {len(v)} characters, starts with {v[:4]}…" + (f"; {n} matches in this line" if n > 1 else "")) for l, (v, n) in lines.items()]
    return out

def take(path, cap):
    """Bytes of a regular file, its size if above cap, or None if it is something else. Never follows a shortcut, never waits for a pipe."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        st = os.fstat(fd); parts, n = [], 0
        if not stat.S_ISREG(st.st_mode): return None
        if st.st_size > cap: return st.st_size
        while block := os.read(fd, 1 << 20):
            parts.append(block); n += len(block)
            if n > cap: return n
        return b"".join(parts)
    finally: os.close(fd)

class Search:
    """One walk over the ignored folders, always in the same order. look=False reads again without searching."""
    def __init__(self, root, ignored, look=True):
        self.root, self.look, self.all = root, look, [ALL_ENTRIES, ALL_BYTES]
        self.entries, self.found, self.gaps, self.cut, self.rows = [], [], {}, {}, []
        for top in ignored:
            if top.rsplit("/", 1)[-1] in SEARCH: self.folder(top)
            else: self.closed(top)
        self.entries.sort(key=lambda e: e["file"])
    def closed(self, rel): self.entries.append({"file": rel, "secrets": "not searched"}); self.rows.append((rel, "closed"))
    def folder(self, top):
        left, done, other, todo = [MAX_ENTRIES, MAX_BYTES], 0, Counter(), [top]
        def full(i, need):
            if need <= left[i] and need <= self.all[i]: left[i] -= need; self.all[i] -= need; return False
            self.cut[top] = FULL if need > left[i] else SPENT; return True
        while todo and top not in self.cut:
            here = todo.pop(); inner = []; self.rows.append((here, "folder"))
            try:
                with os.scandir(self.root / here) as it: entries = sorted(it, key=lambda e: e.name)
            except OSError as e: self.gaps[here] = base.reason("folder", e); continue
            for e in entries:
                if full(0, 1): break
                rel = f"{here}/{e.name}"
                try:
                    if e.is_symlink(): other["symlink"] += 1; self.rows.append((rel, "symlink")); continue
                    if e.is_dir(follow_symlinks=False):
                        if e.name in core.SKIP_DIRS - SEARCH: self.closed(rel)
                        else: inner.append(rel)
                        continue
                    raw = take(self.root / rel, min(MAX_FILE, left[1], self.all[1])) if e.is_file(follow_symlinks=False) else None
                except OSError as x: self.gaps[rel] = base.reason("file", x); continue
                if raw is None: other["not a regular file"] += 1; self.rows.append((rel, "special")); continue
                if isinstance(raw, int):
                    self.rows.append((rel, raw))
                    if raw > MAX_FILE: self.cut[rel] = LARGE; continue
                    full(1, raw); break
                full(1, len(raw)); self.rows.append((rel, hashlib.sha256(raw).hexdigest()))
                if b"\0" in raw: other["binary"] += 1; continue
                done += 1
                if self.look: self.found += [(rel, *k) for k in keys(raw.decode("utf-8-sig", errors="replace"))]
            todo += reversed(inner)
        self.entries.append({"file": top, "secrets": "searched", "files_searched": done, "not_searched": dict(sorted(other.items()))})
    def state(self): return self.rows, self.gaps, self.cut, self.entries

def examine(folder):
    r, gaps, mark, ignored = examine_read(folder)
    if not ignored: return r, gaps, mark, ignored
    root = Path(folder).resolve(); s = Search(root, ignored)
    if Search(root, ignored, look=False).state() != s.state(): raise Refused("the folder changed during the audit")
    r["findings"] += [{"rule": "SECRET", "severity": "HIGH", "class": "INFERRED", "file": core.redact(f), "line": l, "evidence": e} for f, l, e in s.found]
    r["findings"].sort(key=lambda f: ({"HIGH": 0, "MEDIUM": 1, "LOW": 2}[f["severity"]], f["file"], f["line"], f["rule"], f["evidence"]))
    missed = {**s.gaps, **s.cut}
    if missed: r["skipped"] = sorted(r["skipped"] + [{"file": core.redact(f), "reason": w} for f, w in missed.items()], key=lambda x: (x["file"], x["reason"])); r["complete"] = False
    r["ignored"] = [{**e, "file": core.redact(e["file"])} for e in s.entries]
    return r, {**gaps, **s.gaps}, hashlib.sha256(json.dumps([mark, s.rows, sorted(missed.items())]).encode()).hexdigest(), ignored

dumps_read, report_read = base.dumps, base.report
def dumps(r):
    if "ignored" not in r: return dumps_read(r)
    n = len(r["skipped"]); o = json.loads(dumps_read({**{k: v for k, v in r.items() if k != "ignored"}, "skipped": r["skipped"] + r["ignored"]}))   # same care with names
    o["skipped"], o["ignored"] = o["skipped"][:n], o["skipped"][n:]; return (json.dumps(o, indent=1, ensure_ascii=False) + "\n").encode("utf-8")

def about(e):
    if e["secrets"] == "not searched": return f"- {code(e['file'])}: não foi aberta."
    left = [count(n, *KIND[k]) for k, n in e["not_searched"].items()]
    return f"- {code(e['file'])}: só se procuraram credenciais, em {count(e['files_searched'], 'arquivo', 'arquivos')}." + (f" Ficaram de fora: {', '.join(left)}." if left else "")

def report(folder):
    last = []
    def once(f): last[:] = [examine(f)]; return last[0]
    base.examine = once
    try: text = report_read(folder)
    finally: base.examine = examine
    r = last[0][0]
    if "ignored" not in r: return text
    # Lines written by the templates are replaced whole. Text of the repository cannot form any of them: it is always inside a code span.
    out, sha = [], lambda b: hashlib.sha256(b).hexdigest(); cut = [x for x in r["skipped"] if x["reason"] in CUT]; partial = "o limite da busca por credenciais foi atingido em " + count(len(cut), "lugar", "lugares")
    for l in text.split("\n"):
        if l.startswith("Pastas ignoradas por regra, com tudo o que contêm: "): out.pop(); continue
        if l == "## Limites": out += ["## Pastas ignoradas por regra", "", "As demais regras não foram aplicadas ao conteúdo destas pastas, que em geral é gerado ou de terceiros.", "", *map(about, r["ignored"]), ""]
        elif l.startswith("python3 claude_audit_"): l = "python3 claude_audit_skip.py PASTA " + ("--verify relatorio.md" if "--verify" in l else "--json | sha256sum")
        elif l.startswith("- Resultado do segundo comando: "): l = f"- Resultado do segundo comando: {code(sha(dumps(r)))}"
        elif cut and l.startswith("Nenhum achado nas regras verificadas."): l = f"Nenhum achado no que foi lido, mas {partial}. O resultado está incompleto e não prova que o repositório seja seguro."
        elif l.startswith("- Leitor da pasta "): continue                                 # written below, in every case
        out.append(l)
        if l.startswith("- Gerador deste relatório: "): out += [f"- {what} {code(Path(f).name)}: {code(sha(Path(f).read_bytes()))}" for what, f in (("Leitor da pasta", claude_audit_read.__file__), ("Busca nas pastas ignoradas", __file__))]
        if cut and l == "## Resumo":
            out += ["", f"**Auditoria incompleta:** {partial}. Pode haver credenciais ali que este relatório não mostra.", ""] + [f"- {code(x['file'])}: {CUT[x['reason']]}" for x in cut[:base.SHOWN]]
            if len(cut) > base.SHOWN: out.append(f"- e mais {len(cut) - base.SHOWN}, na seção “O que não foi examinado”.")
    return "\n".join(out)

def audit(folder): return examine(folder)[0]
base.examine, base.dumps, base.report, base.__doc__ = examine, dumps, report, __doc__

if __name__ == "__main__":
    with contextlib.suppress(AttributeError): sys.stdout.reconfigure(encoding="utf-8"); sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    if sys.getfilesystemencoding() != "utf-8" and not sys.flags.utf8_mode: os.execv(sys.executable, [sys.executable, "-X", "utf8", *sys.orig_argv[1:]])
    raise SystemExit(base.main(sys.argv[1:]))
