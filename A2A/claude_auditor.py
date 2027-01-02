#!/usr/bin/env python3
# Auditor de repositórios: um arquivo só, somente leitura, sem rede. Guia: python3 auditor.py --guia
# Arquivo gerado por claude_audit_pack.py. Não edite aqui: altere as fontes e gere de novo.
import sys
if __name__ == "__main__" and not getattr(sys.flags, "safe_path", False): del sys.path[:1]   # a file next to this one is never imported
LICENSE = r'''MIT License

Copyright (c) 2026-2027 Mateus Alves Arêas

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
'''
GUIDE = r'''# Auditor de repositórios: guia rápido

O auditor lê uma pasta de projeto e escreve um relatório em português com o que precisa de atenção: possíveis credenciais expostas, arquivos que não abrem, bibliotecas não declaradas, links quebrados e falta de licença. É um arquivo só, `auditor.py`. Ele não instala nada, não usa a rede, não executa o código auditado e não grava nada por conta própria.

## 1. O que você precisa

Linux ou macOS, com Python 3.11 ou mais novo. No Windows, use o WSL. Os testes foram feitos em Linux.

Salve o arquivo recebido com o nome `auditor.py`, em uma pasta vazia e fora do projeto que será auditado. Abra o terminal nessa pasta e veja os comandos disponíveis:

```bash
python3 auditor.py --help
```

Para saber se o arquivo é o original, rode o comando abaixo e compare a primeira linha com o código que o autor publicou ou enviou por outro caminho. As linhas seguintes identificam cada parte do auditor.

```bash
python3 auditor.py --versao
```

## 2. Teste com um exemplo

Estes comandos criam um projeto pequeno, com quatro problemas de propósito:

```bash
mkdir exemplo
echo 'import requests' > exemplo/app.py
touch exemplo/config.json
echo '[Manual](manual.md)' > exemplo/README.md
```

Gere o relatório e veja o resumo:

```bash
python3 auditor.py exemplo > relatorio.md
grep '^|' relatorio.md
```

Deve aparecer:

```text
| Gravidade | Observado | Indício | Total |
|---|---|---|---|
| Alta | 1 | 0 | 1 |
| Média | 1 | 1 | 2 |
| Baixa | 1 | 0 | 1 |
```

E estes são os quatro achados:

```bash
grep -E '^- .*(linha [0-9]+|pasta inteira): ' relatorio.md
```

```text
- `config.json`, linha 1: `the file is empty`
- `app.py`, linha 1: `imports requests; the project has no dependency file`
- pasta inteira: `no license file at the root`
- `README.md`, linha 1: `target not found: manual.md`
```

O texto da evidência vem em inglês. No relatório, cada achado traz em português o que significa e o que fazer.

## 3. Use no seu projeto

Troque `exemplo` pelo caminho da sua pasta. Guarde o relatório fora dela, para que ele não entre na próxima auditoria.

Leia os achados nesta ordem: gravidade alta, média e baixa. **Observado** quer dizer que o problema foi visto no próprio arquivo. **Indício** quer dizer que a regra pode errar: confirme antes de agir. Se o relatório abrir com "Auditoria incompleta", alguma parte não pôde ser lida, e ele diz qual.

Se uma credencial for real, troque-a no serviço. Apagar do arquivo não basta.

Antes de enviar o relatório a alguém, leia-o inteiro. Os valores são ocultados por formatos conhecidos, e um formato desconhecido pode escapar.

## 4. Confira um relatório

Este comando refaz a auditoria e compara com o relatório guardado:

```bash
python3 auditor.py exemplo --verify relatorio.md
```

```text
IGUAL: o relatório corresponde a esta pasta e a estas ferramentas
```

Se a pasta, o auditor ou a versão do Python mudar, a resposta passa a ser `DIFERENTE`. A conferência não diz quem escreveu o relatório.

No fim do relatório, a parte "Como reproduzir" cita as ferramentas separadas que formam o auditor (`claude_audit_...py`). Com o arquivo único, use os comandos deste guia. O código do segundo comando é o mesmo que sai daqui:

```bash
python3 auditor.py exemplo --json | sha256sum
```

No macOS, troque `sha256sum` por `shasum -a 256`.

## 5. Vários projetos de uma vez

Se cada subpasta for um projeto, um só relatório mostra por onde começar:

```bash
mkdir -p projetos/vazio
cp -r exemplo projetos/loja
python3 auditor.py --conjunto projetos > conjunto.md
grep '^|' conjunto.md
```

```text
| O que foi achado | Casos | Projetos |
|---|---|---|
| 1. Corrigir primeiro | 1 | 1 |
| 2. Conferir | 0 | 0 |
| 3. Licença | 2 | 2 |
| 4. Instalação e links | 2 | 1 |
```

## 6. Limites

- Ele encontra só o que suas regras conhecem. Pode haver achado falso e pode haver problema não encontrado. Ainda não há medição de quantas vezes ele acerta.
- Ele lê os arquivos atuais, não o histórico do git. Uma senha apagada pode continuar no histórico.
- Não avalia a arquitetura e não prova que o projeto seja seguro.
- Relatório sem achados não é certificado.

## 7. Licença

O auditor é distribuído sob a licença MIT, sem garantia. O texto completo está dentro do arquivo:

```bash
python3 auditor.py --licenca
```

Este guia também está dentro dele: `python3 auditor.py --guia`.
'''
SOURCES = {
"claude_audit_core": r'''#!/usr/bin/env python3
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
''',
"claude_audit_report": r'''#!/usr/bin/env python3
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
''',
"claude_audit_read": r'''#!/usr/bin/env python3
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
''',
"claude_audit_skip": r'''#!/usr/bin/env python3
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
''',
"claude_audit_portfolio": r'''#!/usr/bin/env python3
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
''',
}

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
    def stop(text): sys.stderr.write(text + "\n"); return 2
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
    if not os.path.isdir(a[many]): return stop("Pasta não encontrada: " + a[many] + "\n" + USAGE.rstrip())
    prepare(here); tool = importlib.import_module("claude_audit_portfolio" if many else "claude_audit_skip")
    if not many: return tool.base.main(a)
    class This:                                                          # each project is audited by another run of this same file
        def __truediv__(self, name): return here
    tool.HERE = This(); return tool.main([os.path.abspath(a[1])])   # whole path: a project called --json is not an option

if __name__ == "__main__": raise SystemExit(main(sys.argv[1:]))
