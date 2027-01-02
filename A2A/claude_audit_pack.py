#!/usr/bin/env python3
"""Put the audit tools in one file that needs nothing else: claude_auditor.py.
  claude_audit_pack.py FILE             write it (same sources, same bytes, in any place and language)
  claude_audit_pack.py --check FILE     is FILE what these sources give?
Exit code: 0 = written or equal, 1 = different, 2 = nothing written.
The sources go in as plain text, unchanged, so a person can read all that will run. The file runs them from memory:
nothing is unpacked on the disk. Whoever changes a tool, the license or the guide builds the file again;
--check tells when that was forgotten. It does not prove who built a file: compare its sha256 with one you trust."""
import ast, os, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
TOOLS = ("claude_audit_core", "claude_audit_report", "claude_audit_read", "claude_audit_skip", "claude_audit_portfolio")
HEAD = """#!/usr/bin/env python3
# Auditor de repositórios: um arquivo só, somente leitura, sem rede. Guia: python3 auditor.py --guia
# Arquivo gerado por claude_audit_pack.py. Não edite aqui: altere as fontes e gere de novo.
import sys
if __name__ == "__main__" and not getattr(sys.flags, "safe_path", False): del sys.path[:1]   # a file next to this one is never imported
"""
START = '''
USAGE = """Uso:
  python3 auditor.py PASTA                         relatório em português (guarde fora da pasta)
  python3 auditor.py PASTA --json                  os mesmos achados em JSON
  python3 auditor.py PASTA --verify relatorio.md   refaz o relatório e compara
  python3 auditor.py --conjunto PASTA              um relatório para vários projetos, um por subpasta
  python3 auditor.py --guia | --licenca | --versao | --help
Código de saída: 0 = feito ou igual; 1 = diferente, ou algum projeto do conjunto não pôde ser auditado; 2 = nada foi produzido.
"""

def prepare(here):
    """Let the tools find each other, and their own text, inside this file."""
    import importlib.util, os, pathlib
    from importlib.machinery import ModuleSpec
    files = {os.path.join(here, n + ".py"): n for n in SOURCES}          # names below a regular file: no real file can have them
    class Loader:
        def create_module(self, spec): return None
        def exec_module(self, module): exec(compile(SOURCES[files[module.__file__]], module.__file__, "exec", dont_inherit=True), module.__dict__)
    def spec(name, file): s = ModuleSpec(name, Loader(), origin=file); s.has_location = True; return s
    class Finder:
        @staticmethod
        def find_spec(name, path=None, target=None): return spec(name, os.path.join(here, name + ".py")) if name in SOURCES else None
    sys.meta_path.insert(0, Finder)
    from_disk, read_bytes = importlib.util.spec_from_file_location, pathlib.Path.read_bytes
    importlib.util.spec_from_file_location = lambda name, file=None, **k: spec(name, file) if file in files else from_disk(name, file, **k)
    pathlib.Path.read_bytes = lambda self: SOURCES[files[str(self)]].encode("utf-8") if str(self) in files else read_bytes(self)

def main(a):
    def stop(text): sys.stderr.write(text + "\\n"); return 2
    if sys.version_info < (3, 11): return stop("Este auditor precisa de Python 3.11 ou mais novo. Versão em uso: " + sys.version.split()[0])
    import importlib, os
    if not hasattr(os, "O_NOFOLLOW"): return stop("Este sistema não é atendido. Use Linux ou macOS; no Windows, use o WSL.")
    sys.stdout.reconfigure(encoding="utf-8"); sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    if sys.getfilesystemencoding() != "utf-8" and not sys.flags.utf8_mode: os.execv(sys.executable, [sys.executable, "-X", "utf8", *sys.orig_argv[1:]])
    here = os.path.abspath(__file__)
    if a in (["--help"], ["-h"]): sys.stdout.write(USAGE); return 0
    if a in (["--licenca"], ["--guia"]): sys.stdout.write(LICENSE if a == ["--licenca"] else GUIDE); return 0
    if a == ["--versao"]:
        import hashlib
        with open(here, "rb") as f: rows = [(f.read(), os.path.basename(here))]
        for raw, name in rows + [(t.encode("utf-8"), n + ".py") for n, t in SOURCES.items()]: print(hashlib.sha256(raw).hexdigest() + "  " + name)
        return 0
    many = len(a) == 2 and a[0] == "--conjunto"
    if not many and (not a or a[1:] not in ([], ["--json"]) and (len(a) != 3 or a[1] != "--verify")): return stop(USAGE.rstrip())
    if not os.path.isdir(a[many]): return stop("Pasta não encontrada: " + a[many] + "\\n" + USAGE.rstrip())
    prepare(here); tool = importlib.import_module("claude_audit_portfolio" if many else "claude_audit_skip")
    if not many: return tool.base.main(a)
    class This:                                                          # each project is audited by another run of this same file
        def __truediv__(self, name): return here
    tool.HERE = This(); return tool.main([os.path.abspath(a[1])])   # whole path: a project called --json is not an option

if __name__ == "__main__": raise SystemExit(main(sys.argv[1:]))
'''

def build():
    """The bytes of the file, or ValueError if some source cannot be written inside it exactly as it is."""
    text = lambda n: (HERE / n).read_bytes().decode("utf-8")
    licence, guide, sources = text("LICENSE"), text("claude_auditor_guia.md"), {n: text(n + ".py") for n in TOOLS}
    quote = lambda s: "r\'\'\'" + s + "\'\'\'"
    out = HEAD + "LICENSE = " + quote(licence) + "\nGUIDE = " + quote(guide) + "\nSOURCES = {\n" + "".join(f'"{n}": {quote(s)},\n' for n, s in sources.items()) + "}\n" + START
    try: got = {n.targets[0].id: ast.literal_eval(n.value) for n in ast.parse(out.encode()).body if isinstance(n, ast.Assign)}
    except (SyntaxError, ValueError): got = {}
    if [got.get(k) for k in ("LICENSE", "GUIDE", "SOURCES")] != [licence, guide, sources]: raise ValueError("a source has text that cannot be kept as it is")
    return out.encode()

def main(a):
    if len(a) not in (1, 2) or len(a) == 2 and a[0] != "--check" or a[-1].startswith("-"): print(__doc__, file=sys.stderr); return 2
    try:
        new, path = build(), Path(a[-1])
        if len(a) == 2: same = path.read_bytes() == new; print("EQUAL" if same else "DIFFERENT: build the file again, or do not trust it"); return int(not same)
        path.write_bytes(new); os.chmod(path, 0o755); return 0
    except (OSError, ValueError) as e: print(f"HOLD: {type(e).__name__}: {e}", file=sys.stderr); return 2

if __name__ == "__main__": raise SystemExit(main(sys.argv[1:]))
