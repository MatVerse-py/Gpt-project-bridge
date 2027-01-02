#!/usr/bin/env python3
"""Portuguese report, in Markdown, of what claude_audit_core finds in a folder. Local and read-only.
  claude_audit_report.py FOLDER > report.md             keep the report OUTSIDE the folder
  claude_audit_report.py FOLDER --verify report.md      rebuild it and compare byte by byte
Exit code: 0 = done or equal, 1 = different, 2 = nothing could be produced.
- Same content, same tools and same Python give the same bytes. No date, no name of the folder.
- It adds no finding and drops none: rules it does not know are shown as the tool gave them.
- Text from the audited repository appears only inside code spans, with invisible characters
  written as \\u{hex} and backslashes doubled, so it cannot become a link, an image or a heading.
Limits: it repeats the mistakes of claude_audit_core. Masking follows known patterns, so a person
reviews the report before it is shared. --verify proves that the report matches this folder and
these tools, not who wrote it. Evidence text stays in English, as the tool wrote it."""
import hashlib, json, os, re, sys
from pathlib import Path
import claude_audit_core as core
from claude_audit_core import audit
class Refused(Exception): pass
SEVERITY = {"HIGH": ("Alta", "Gravidade alta"), "MEDIUM": ("Média", "Gravidade média"), "LOW": ("Baixa", "Gravidade baixa")}
CLASS = {"COMPUTED": "observado diretamente no arquivo", "INFERRED": "indício, precisa de confirmação humana"}
# rule: title, what it means, what to do
RULES = {
    "SECRET": ("Possível credencial exposta", "Um trecho tem o formato de uma chave ou senha de serviço. O valor foi omitido; a ferramenta não testou se ele funciona.", "Confirme. Se for real, revogue e troque a credencial no serviço: apagar do arquivo não basta, pois cópias e versões antigas podem guardá-la."),
    "MERGE_CONFLICT": ("Conflito de versões não resolvido", "O arquivo ainda tem as marcas de uma junção de versões interrompida.", "Escolha a versão correta do trecho e apague as marcas."),
    "PYTHON_SYNTAX": ("Arquivo Python que não abre", "A versão de Python indicada na evidência não consegue interpretar o arquivo.", "Corrija a linha. Se o projeto usa outra versão de Python, repita a auditoria com ela."),
    "INVALID_JSON": ("Arquivo JSON inválido", "Um leitor de JSON comum recusa o arquivo.", "Corrija a linha indicada. Se a evidência disser que o arquivo está vazio, preencha-o ou apague-o."),
    "LICENSE_CLAIM_WITHOUT_FILE": ("Licença citada, mas ausente", "O texto cita uma licença, mas não há arquivo de licença na pasta principal.", "Inclua o texto completo da licença ou corrija a afirmação."),
    "ENV_FILE": ("Arquivo de ambiente na pasta", "Arquivos deste tipo costumam guardar senhas. A linha 1 é só referência: o achado vale para o arquivo.", "Verifique o conteúdo e se ele foi publicado. Mantenha apenas um modelo sem valores."),
    "UNDECLARED_DEPENDENCY": ("Biblioteca usada sem declaração", "O código importa uma biblioteca que não aparece nos arquivos de dependências. Quem instalar do zero pode ter erro.", "Declare a biblioteca, ou confirme que ela vem de outro lugar."),
    "MODULE_NOT_FOUND": ("Módulo do próprio projeto não encontrado", "O código importa um módulo que o próprio projeto cita como arquivo seu, mas nenhum arquivo com esse nome foi lido. Instalar bibliotecas não resolve.", "Inclua o arquivo que falta, ou corrija o import e o texto que o cita. Se for uma biblioteca, declare-a."),
    "DUPLICATE_JSON_KEY": ("Chave repetida em JSON", "O mesmo objeto define a chave mais de uma vez, e em geral só a última vale. A linha 1 é só referência: a ferramenta não localiza a linha.", "Procure a chave no arquivo e deixe uma só."),
    "NO_LICENSE": ("Projeto sem licença", "Não há arquivo de licença na pasta principal. Outras pessoas não sabem o que podem fazer com o código.", "Decida a licença com o responsável e inclua o arquivo."),
    "BROKEN_LINK": ("Link interno quebrado", "O documento aponta para um arquivo que não existe na pasta.", "Corrija o endereço ou inclua o arquivo."),
}
OTHER = ("Outro achado", "A ferramenta informou uma regra que este relatório ainda não descreve.", "Leia a evidência e avalie.")
REASONS = {"symlink": "atalho para outro lugar, não seguido", "not a regular file": "não é um arquivo comum", "larger than 2 MB": "maior que 2 MB", "binary": "arquivo binário", "JSON with comments, not checked": "JSON com comentários, não verificado",
           "not parsed: RecursionError": "estrutura aninhada demais para ser lida", "not parsed: ValueError": "não foi possível interpretar", "not parsed: MemoryError": "não foi possível interpretar"}
LIMITS = "secret detection and masking follow known patterns, review before sharing; working files only, no git history; INFERRED needs human confirmation; absence of findings is not proof of safety"
LIMITS_PT = ["A busca por credenciais e a omissão delas seguem formatos conhecidos. Revise este relatório antes de compartilhar.", "Foram lidos apenas os arquivos atuais. O histórico git não foi examinado.",
             "Achados marcados como indício precisam de confirmação humana.", "A ausência de achados não prova que o repositório seja seguro."]

def visible(s): return "".join(c.replace("\\", "\\\\") if c.isprintable() else f"\\u{{{ord(c):x}}}" for c in s)
def code(s):
    s = visible(s)
    if not s: return "(vazio)"
    fence = "`" * (1 + max(map(len, re.findall("`+", s)), default=0))
    if s.strip(" ") and (s[0] in "` " or s[-1] in "` "): s = f" {s} "
    return fence + s + fence
def count(n, one, many): return f"{n} {one if n == 1 else many}"

def snapshot(root):
    """(hash of every name and content the audit can see, ignored folders). Shortcuts are noted, not followed."""
    rows, ignored = [], []
    def stop(e): raise e
    for base, dirs, files in os.walk(root, onerror=stop):
        here = Path(base); rel = lambda x: (here / x).relative_to(root).as_posix()
        links = [x for x in dirs if (here / x).is_symlink()]
        ignored += [rel(x) for x in dirs if x in core.SKIP_DIRS and x not in links]
        dirs[:] = [x for x in dirs if x not in core.SKIP_DIRS and x not in links]
        rows += [(rel(x), "symlink") for x in links] + [(rel(x), "folder") for x in dirs]
        for x in files:
            p = here / x
            if p.is_symlink() or not p.is_file(): rows.append((rel(x), "symlink" if p.is_symlink() else "special")); continue
            with open(p, "rb") as f: rows.append((rel(x), hashlib.file_digest(f, "sha256").hexdigest()))
    return hashlib.sha256(json.dumps(sorted(rows)).encode()).hexdigest(), sorted(ignored)

def render(r, fingerprint, ignored):
    fs = r["findings"]; known = [s for s in SEVERITY if any(f["severity"] == s for f in fs)]
    out = ["# Relatório de auditoria do repositório", "", "## Resumo", "",
           f"{count(r['files_read'], 'arquivo lido', 'arquivos lidos')}, {count(len(r['skipped']), 'item não examinado', 'itens não examinados')}, {count(len(fs), 'achado', 'achados')}.", ""]
    out += ["| Gravidade | Observado | Indício | Total |", "|---|---|---|---|"]
    for s, (name, _) in SEVERITY.items():
        of = [f["class"] for f in fs if f["severity"] == s]; out.append(f"| {name} | {of.count('COMPUTED')} | {of.count('INFERRED')} | {len(of)} |")
    out += ["", "Observado: a ferramenta viu o problema no próprio arquivo. Indício: regra prática que pode errar; uma pessoa precisa confirmar.", "", "## Achados", ""]
    if not fs: out += ["Nenhum achado nas regras verificadas. Isso não prova que o repositório seja seguro.", ""]
    for s in known + sorted({f["severity"] for f in fs} - set(SEVERITY)):
        out += ["### " + SEVERITY[s][1], ""] if s in SEVERITY else ["### Gravidade não reconhecida", "", f"Valor informado pela ferramenta: {code(s)}.", ""]
        groups = {}
        for f in fs:
            if f["severity"] == s: groups.setdefault((f["rule"], f["class"]), []).append(f)
        order = list(RULES)
        for (rule, cls), items in sorted(groups.items(), key=lambda g: (order.index(g[0][0]) if g[0][0] in RULES else len(order), g[0])):
            title, meaning, todo = RULES.get(rule, OTHER)
            out += ["#### " + title, "", f"Regra {code(rule)}. Classe de evidência: **{CLASS.get(cls, 'classe não reconhecida')}** ({code(cls)}).", "", meaning, "", "O que fazer: " + todo, ""]
            out += [f"- {'pasta inteira' if f['file'] == '.' and not f['line'] else code(f['file']) + ', linha ' + str(f['line'])}: {code(f['evidence'])}" for f in items] + [""]
    out += ["## O que não foi examinado", ""]
    out += [f"- {code(x['file'])}: {REASONS.get(x['reason']) or code(x['reason'])}" for x in r["skipped"]] or ["Nenhum arquivo foi deixado de lado dentro das pastas examinadas."]
    if ignored: out += ["", "Pastas ignoradas por regra, com tudo o que contêm: " + ", ".join(code(core.redact(x)) for x in ignored) + "."]
    out += ["", "## Limites", ""] + ["- " + x for x in (LIMITS_PT if r["limits"] == LIMITS else ["Texto original da ferramenta: " + code(r["limits"])])]
    out += ["- A ferramenta não executa o código, não avalia a arquitetura e verifica somente as regras que conhece.", "- O texto das evidências é o original da ferramenta, em inglês. Caracteres invisíveis aparecem por código.", ""]
    try: result = hashlib.sha256((json.dumps(r, indent=1, ensure_ascii=False) + "\n").encode()).hexdigest()
    except UnicodeEncodeError: result = None   # a file name that is not UTF-8
    sha = lambda mod: hashlib.sha256(Path(mod).read_bytes()).hexdigest()
    out += ["## Como reproduzir", "", "Com a mesma pasta, as mesmas ferramentas e a mesma versão de Python, os comandos abaixo devem dar o mesmo resultado. Guarde o relatório fora da pasta auditada.", "",
            "```", "python3 claude_audit_report.py PASTA --verify relatorio.md", "python3 claude_audit_core.py PASTA | sha256sum", "```", "",
            f"- Resultado do segundo comando: {code(result) if result else 'não disponível, há nome de arquivo fora do padrão UTF-8'}", f"- Conteúdo da pasta: {code(fingerprint)}",
            f"- Ferramenta {code(r['tool'])}: {code(sha(core.__file__))}", f"- Gerador deste relatório: {code(sha(__file__))}", f"- Python {sys.version.split()[0]}", ""]
    return "\n".join(out)

def report(folder):
    if sys.getfilesystemencoding() != "utf-8": raise Refused("file names must be read as UTF-8: run with PYTHONUTF8=1")
    root = Path(folder).resolve()
    try: before = snapshot(root); r = audit(root); after = snapshot(root)
    except OSError as e: raise Refused(f"cannot read the whole folder: {type(e).__name__}") from None
    if before != after: raise Refused("the folder changed during the audit")
    return render(r, *before)

def main(a):
    if len(a) not in (1, 3) or not Path(a[0]).is_dir() or len(a) == 3 and a[1] != "--verify": print(__doc__, file=sys.stderr); return 2
    try:
        old = Path(a[2]).read_bytes() if len(a) == 3 else None
        new = report(a[0]).encode()
    except (Refused, OSError) as e: print(f"HOLD: {e}", file=sys.stderr); return 2
    if old is None: sys.stdout.buffer.write(new); return 0
    if old == new: print("IGUAL: o relatório corresponde a esta pasta e a estas ferramentas"); return 0
    x, y = old.split(b"\n"), new.split(b"\n"); n = next((i for i, (p, q) in enumerate(zip(x, y), 1) if p != q), min(len(x), len(y)) + 1)
    print(f"DIFERENTE: primeira diferença na linha {n}"); return 1

if __name__ == "__main__":
    if sys.getfilesystemencoding() != "utf-8" and not sys.flags.utf8_mode:   # otherwise the language of the machine changes the names
        os.execv(sys.executable, [sys.executable, "-X", "utf8", *sys.orig_argv[1:]])
    raise SystemExit(main(sys.argv[1:]))
