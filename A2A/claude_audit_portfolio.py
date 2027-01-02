#!/usr/bin/env python3
"""One Portuguese report for many repositories. Local, read-only, in front of claude_audit_skip.
  claude_audit_portfolio.py FOLDER > report.md      every direct subfolder of FOLDER is one project
Exit code: 0 = every project audited, 1 = some project could not be audited (it is named), 2 = nothing produced.
Order of work: what breaks or exposes something comes first, what needs a person's judgment next, and repeated
housekeeping is grouped instead of listed project by project. Every finding is counted exactly once.
Keep the report OUTSIDE the folder and review it before sharing: masking follows known patterns."""
import json, subprocess, sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from claude_audit_core import SECRETS
from claude_audit_report import RULES, OTHER, LIMITS_PT, code, count
HERE, TIMEOUT = Path(__file__).resolve().parent, 600
GROUPED = ("UNDECLARED_DEPENDENCY", "BROKEN_LINK")          # listed by project, with the number of cases
LICENSE = ("NO_LICENSE", "LICENSE_CLAIM_WITHOUT_FILE")
MAX_LINES = 40

def one(folder):
    try: r = subprocess.run([sys.executable, "-B", "-X", "utf8", str(HERE / "claude_audit_skip.py"), str(folder), "--json"], capture_output=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired: return None
    if r.returncode: return None
    try: a = json.loads(r.stdout)
    except ValueError: return None
    return a if isinstance(a.get("findings"), list) else None

def collect(root):
    entries = sorted(Path(root).iterdir(), key=lambda p: p.name); folders = [p for p in entries if p.is_dir() and not p.is_symlink()]
    with ThreadPoolExecutor(4) as pool: results = list(pool.map(one, folders))
    left = [(p.name, "atalho, não seguido" if p.is_symlink() else "arquivo solto, fora de qualquer projeto") for p in entries if p not in folders]
    return {p.name: a for p, a in zip(folders, results)}, left

def name(s):
    """A project must stay recognizable: only the known key formats are masked, not every long name."""
    for _, rx in SECRETS: s = rx.sub("[REDACTED]", s)
    return code(s)
def render(projects, left):
    ok = {n: a for n, a in projects.items() if a is not None}; failed = [n for n, a in projects.items() if a is None]
    every = [(n, f) for n, a in ok.items() for f in a["findings"]]
    urgent = [(n, f) for n, f in every if f["severity"] == "HIGH" and f["rule"] not in LICENSE]
    licence = [(n, f) for n, f in every if f["rule"] in LICENSE]
    grouped = [(n, f) for n, f in every if f["rule"] in GROUPED and f["severity"] != "HIGH"]
    rest = [(n, f) for n, f in every if f["severity"] != "HIGH" and f["rule"] not in LICENSE + GROUPED]
    assert len(urgent) + len(licence) + len(grouped) + len(rest) == len(every)
    clean = [n for n, a in ok.items() if not a["findings"]]; partial = [n for n, a in ok.items() if a.get("complete") is False]
    out = ["# Auditoria do conjunto de repositórios", "", f"{count(len(ok), 'projeto auditado', 'projetos auditados')}, {count(sum(a['files_read'] for a in ok.values()), 'arquivo lido', 'arquivos lidos')}, {count(len(every), 'achado', 'achados')}.", ""]
    if failed: out += [f"**Atenção:** {count(len(failed), 'projeto não pôde', 'projetos não puderam')} ser auditado(s): " + ", ".join(map(name, failed)) + ". Nada se afirma sobre eles.", ""]
    if partial: out += ["**Atenção:** leitura incompleta em " + ", ".join(map(name, partial)) + ".", ""]
    out += ["| O que foi achado | Casos | Projetos |", "|---|---|---|"]
    for title, part in (("1. Corrigir primeiro", urgent), ("2. Conferir", rest), ("3. Licença", licence), ("4. Instalação e links", grouped)): out.append(f"| {title} | {len(part)} | {len({n for n, _ in part})} |")
    def each(part):
        rows = []
        for rule in [r for r in RULES if any(f["rule"] == r for _, f in part)] + sorted({f["rule"] for _, f in part} - set(RULES)):
            title, meaning, todo = RULES.get(rule, OTHER); items = [(n, f) for n, f in part if f["rule"] == rule]
            rows += [f"### {title}" if rule in RULES else f"### {title}: {code(rule)}", "", f"{meaning} {todo}", ""]
            rows += [f"- {name(n)}, {code(f['file'])}, linha {f['line']}: {code(f['evidence'])}{' (indício, confirme)' if f['class'] != 'COMPUTED' else ''}" for n, f in items[:MAX_LINES]]
            if len(items) > MAX_LINES: rows.append(f"- e mais {len(items) - MAX_LINES}, no relatório de cada projeto")
            rows.append("")
        return rows
    out += ["", "## 1. Corrigir primeiro", "", *(each(urgent) or ["Nada nesta categoria.", ""]), "## 2. Conferir", "", *(each(rest) or ["Nada nesta categoria.", ""]), "## 3. Licença", ""]
    for rule in LICENSE:
        who = sorted({n for n, f in licence if f["rule"] == rule})
        if who: out += [f"**{RULES[rule][0]}** ({count(len(who), 'projeto', 'projetos')}): {RULES[rule][2]}", "", ", ".join(map(name, who)) + ".", ""]
    if not licence: out += ["Nada nesta categoria.", ""]
    out += ["## 4. Instalação e links", ""]
    for rule in GROUPED:
        c = Counter(n for n, f in grouped if f["rule"] == rule)
        if c: out += [f"**{RULES[rule][0]}**: {RULES[rule][2]}", "", ", ".join(f"{name(n)} ({k})" for n, k in sorted(c.items(), key=lambda x: (-x[1], x[0]))) + ".", ""]
    if not grouped: out += ["Nada nesta categoria.", ""]
    out += ["## Sem achados", "", (", ".join(map(name, clean)) + ". Isso não prova que sejam seguros.") if clean else "Nenhum projeto ficou sem achados.", ""]
    if left: out += ["## Fora da auditoria", "", *[f"- {name(n)}: {why}" for n, why in left], ""]
    return "\n".join(out + ["## Limites", "", *["- " + x for x in LIMITS_PT], "- A ferramenta não executa o código nem avalia se os números e textos exibidos pelos projetos são verdadeiros.", ""])

def main(a):
    if len(a) != 1 or not Path(a[0]).is_dir(): print(__doc__, file=sys.stderr); return 2
    try: projects, left = collect(a[0])
    except OSError as e: print(f"HOLD: {type(e).__name__}", file=sys.stderr); return 2
    if not projects: print("HOLD: no project folder found", file=sys.stderr); return 2
    sys.stdout.buffer.write(render(projects, left).encode()); return int(None in projects.values())
if __name__ == "__main__": raise SystemExit(main(sys.argv[1:]))
