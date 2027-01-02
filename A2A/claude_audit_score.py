#!/usr/bin/env python3
"""AUDIT-SCORE: how often the auditor is right, rule by rule, on the test set of claude_audit_score_corpus.py.
Usage: claude_audit_score.py            prints the page in Portuguese, published as claude_audit_score.md
One form of writing is one observation. Each is tried on several projects with other names and positions, and counts as
found only if found in all of them, as a false alarm if it raises one in any: repeats of one form are not new evidence.
A form with nothing that varies gives the same project each time; the page says how many do."""
import hashlib, sys, tempfile
from math import comb
from pathlib import Path
import claude_audit_score_corpus as C

def measure(auditor):
    rows = []
    with tempfile.TemporaryDirectory() as d:
        for i, f in enumerate(C.FORMS):
            row = dict(key=C.key(f), rule=f["rule"], kind=f["kind"], name=f["name"], found=f["kind"] == "P", line=f["kind"] == "P", alarm=False, extra=set())
            for v in range(C.VARIANTS):
                root = Path(d) / f"{i}-{v}"; files, where = C.build(f, v)
                for n, b in files.items(): p = root / n; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(b)
                got = auditor(root)["findings"]; same = [x for x in got if x["rule"] == f["rule"]]
                if where:
                    row["found"] &= any(x["file"] == where[0] for x in same); row["line"] &= any((x["file"], x["line"]) == where for x in same)
                    row["extra"] |= {x["rule"] for x in same if x["file"] != where[0]}
                else: row["alarm"] |= bool(same)
                row["extra"] |= {x["rule"] for x in got if x["rule"] != f["rule"] and x["rule"] not in f["also"]}
            row["extra"] = sorted(row["extra"]); rows.append(row)
    return rows

def interval(k, n):
    """Exact 95% limits of Clopper and Pearson, by bisection on the tail of the binomial."""
    def solve(tail):                                            # tail grows with p
        lo, hi = 0.0, 1.0
        for _ in range(60):
            mid = (lo + hi) / 2
            if tail(mid) < 0.025: lo = mid
            else: hi = mid
        return lo
    above = lambda k, p: sum(comb(n, j) * p ** j * (1 - p) ** (n - j) for j in range(k, n + 1))
    return (solve(lambda p: above(k, p)) if k else 0.0, 1 - solve(lambda q: above(n - k, q)) if k < n else 1.0)

def render(rows, about):
    span = lambda k, n: "{:.0f}% a {:.0f}%".format(*(100 * x for x in interval(k, n)))
    def names(title, text, pick, what=lambda r: ""):
        got = [r for r in rows if pick(r)]; return [f"## {title} ({len(got)})", "", text, "", *([f"- `{r['rule']}`: `{r['name']}`{what(r)}" for r in got] or ["Nenhum caso."]), ""]
    P, D = [r for r in rows if r["kind"] == "P"], [r for r in rows if r["kind"] == "D"]; table = []
    for rule in C.RULES:
        p, d = [r for r in P if r["rule"] == rule], [r for r in D if r["rule"] == rule]; a, x = sum(r["found"] for r in p), sum(r["alarm"] for r in d)
        table.append(f"| `{rule}` | {a} de {len(p)} | {span(a, len(p))} | {x} de {len(d)} | {span(x, len(d))} | {sum(r['line'] for r in p)} de {a} |")
    fixed = sum(all(C.build(f, v) == C.build(f, 0) for v in range(1, C.VARIANTS)) for f in C.FORMS)
    return "\n".join([
        "# Quanto o auditor acerta", "",
        f"Medição de `{about['tool']}` em {len(rows)} formas de escrever: {len(P)} com um defeito plantado e {len(D)} iscas, que parecem defeito e não são. Cada forma foi testada em {C.VARIANTS} projetos sintéticos, com nomes, posições e valores sorteados. Em {fixed} formas não há nada para sortear e os {C.VARIANTS} projetos são iguais.", "",
        f"**O auditor encontrou {sum(r['found'] for r in P)} dos {len(P)} defeitos plantados e deu alarme falso em {sum(r['alarm'] for r in D)} das {len(D)} iscas.** Os dois totais dependem das formas escolhidas; use os números por regra.", "",
        "| Regra | Defeitos encontrados | Intervalo de 95% | Alarmes falsos | Intervalo de 95% | Linha certa |", "|---|---|---|---|---|---|", *table, "",
        "## Como ler", "",
        "- Uma forma só conta como encontrada se foi encontrada nos " + str(C.VARIANTS) + " projetos, e conta como alarme falso se houve alarme em algum deles.",
        "- O defeito é o que uma pessoa chamaria de defeito ao receber o projeto, mesmo quando o auditor nunca prometeu procurá-lo. Por isso há perdas em formatos que ele não conhece.",
        "- Os intervalos são exatos (Clopper-Pearson), um por regra, e largos porque há poucas formas. Eles supõem formas sorteadas ao acaso. Estas foram escolhidas à mão, logo o intervalo mostra só a incerteza de contar poucos casos.",
        "- Este não é um teste cego. Quem escreveu o conjunto já conhecia o código do auditor e procurou pontos fracos.",
        "- Os projetos são sintéticos. Os números não dizem com que frequência cada defeito aparece em projetos reais, nem que parte dos avisos de um relatório real está certa.",
        f"- O conjunto foi publicado antes da medição e não mudou: SHA-256 `{about.get('corpus', '')}`.", "",
        *names("Defeitos perdidos", "O defeito está no projeto e o auditor não avisou em pelo menos um dos projetos da forma.", lambda r: r["kind"] == "P" and not r["found"]),
        *names("Alarmes falsos", "Não há defeito dessa regra e o auditor avisou.", lambda r: r["alarm"]),
        *names("Linha errada", "O defeito foi encontrado, no arquivo certo, com o número de linha errado.", lambda r: r["found"] and not r["line"]),
        *names("Avisos de outra regra", "Ao testar esta forma, outra regra avisou sem motivo, ou a mesma regra apontou outro arquivo. Estes casos não entram na tabela.", lambda r: r["extra"], lambda r: ", aviso de " + ", ".join(f"`{x}`" for x in r["extra"])),
        "## Repetir", "", "```bash", "python3 claude_audit_score.py", "```", "", "O comando refaz a medição e mostra esta página. Nenhum valor secreto gerado para o teste aparece nela.", ""])

def page():
    import claude_audit_skip as skip
    with tempfile.TemporaryDirectory() as d: tool = skip.audit(Path(d))["tool"]
    return render(measure(skip.audit), dict(tool=tool, corpus=hashlib.sha256(Path(C.__file__).read_bytes()).hexdigest()))

if __name__ == "__main__":
    if len(sys.argv) != 1: raise SystemExit(__doc__)
    sys.stdout.buffer.write(page().encode())
