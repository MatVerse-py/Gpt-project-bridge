"""Check AUDIT-REPORT: the Portuguese report says exactly what AUDIT-CORE found, no more and no less, is byte
for byte repeatable, and text from the audited repository can never become markup. All keys are synthetic.
The reader below is written here on purpose: it does not reuse the code that writes the report."""
import ast, hashlib, json, os, re, shutil, subprocess, sys, tempfile
from collections import Counter
from pathlib import Path
import claude_audit_core as core
import claude_audit_report as m
HERE = Path(__file__).resolve().parent
GH = "gh" + "p_" + "aB3dE5fG7hJ9kL1mN3pQ5rS7tU9vW1xY3zA5"; AWS = "AK" + "IA" + "Q7ZP2M4XK9TR5WLB"; LOGIN = "pass" + "word77"
SEV = {"Gravidade alta": "HIGH", "Gravidade média": "MEDIUM", "Gravidade baixa": "LOW"}

def spans(line):
    """CommonMark code spans: (text outside them, contents). A run of N backticks closes only with N."""
    out, got, i = "", [], 0
    while i < len(line):
        if line[i] != "`": out += line[i]; i += 1; continue
        n = len(re.match("`+", line[i:]).group()); end = next((x.start() for x in re.finditer("`+", line[i + n:]) if len(x.group()) == n), None)
        assert end is not None, "open code span: " + line[:200]
        s = line[i + n:i + n + end]; i += 2 * n + end
        got.append(s[1:-1] if s[0] == s[-1] == " " and s.strip(" ") else s); out += "\0"
    return out, got
def plain(s): return re.sub(r"\\(?:\\|u\{([0-9a-f]*)\})", lambda x: "\\" if x.group(1) is None else chr(int(x.group(1), 16)) if x.group(1) else "", s)
def read(md):
    """Recover findings, skipped entries, summary and the text outside code spans."""
    sev = rule = cls = section = None; found, skipped, table, outside, heads = [], [], {}, [], []
    fenced = False
    for line in md.split("\n"):
        assert line.isprintable(), "control or invisible character"
        if line.startswith("```"): fenced = not fenced; continue
        if fenced: continue
        if line.startswith("- ") and line.endswith(": (vazio)"): line = line[:-7] + "`\\u{}`"   # the report says empty in words
        o, s = spans(line); outside.append(o)
        if o.startswith("#"):
            heads.append(o); assert not s
            if o.startswith("## "): section = o[3:]; sev = rule = None
            if o.startswith("### "): sev = SEV.get(o[4:], o[4:])
        elif x := re.match(r"Regra \0\. Classe de evidência: \*\*(.+?)\*\* \(\0\)", o): rule, cls = s; labels.add((cls, x.group(1)))
        elif section == "Achados" and o.startswith("- "):
            x = re.fullmatch(r"- (?:\0, linha (\d+)|(pasta inteira)): \0", o); assert x, o
            found.append((rule, sev, cls, "." if x.group(2) else plain(s[0]), int(x.group(1) or 0), plain(s[-1])))
        elif section == "O que não foi examinado" and o.startswith("- "): skipped.append((plain(s[0]), o.split(": ", 1)[1] if "\0" not in o[3:] else plain(s[1])))
        elif x := re.fullmatch(r"\| (\w+) \| (\d+) \| (\d+) \| (\d+) \|", o): table[x.group(1)] = tuple(map(int, x.groups()[1:]))
    return found, skipped, table, "\n".join(outside), heads
labels = set()
def same(r, md):
    found, skipped, table, outside, heads = read(md)
    want = [tuple(f[k] for k in ("rule", "severity", "class", "file", "line", "evidence")) for f in r["findings"]]
    assert Counter(found) == Counter(want), (Counter(found) - Counter(want), Counter(want) - Counter(found))
    assert Counter(f for f, _ in skipped) == Counter(s["file"] for s in r["skipped"]) and all(w for _, w in skipped)
    n = lambda s, c: sum(f["severity"] == s and f["class"] == c for f in r["findings"])
    for name, s in (("Alta", "HIGH"), ("Média", "MEDIUM"), ("Baixa", "LOW")): a, b = n(s, "COMPUTED"), n(s, "INFERRED"); assert table[name] == (a, b, a + b), name
    return outside, heads
def put(root, files):
    for n, t in files.items():
        p = root / n; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(t, encoding="utf-8")
def tree(root): return {str(p): (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest()) for p in sorted(root.rglob("*")) if p.is_file()}
def cli(*a, cwd=HERE, script="claude_audit_report.py", **env):
    return subprocess.run([sys.executable, "-B", str(HERE / script), *map(str, a)], cwd=cwd, capture_output=True, env=dict(os.environ, **env))

EVIL = "a`b``c|<img src=x onerror=y>\n# Titulo falso\n- [x](http:h) ![p](http:t) **n** \u202egpj\u200b.py"
def main():
  with tempfile.TemporaryDirectory(prefix="cliente-secreto-") as d:
    d = Path(d); bad = d / "bad"
    files = {"README.md": f"# X\nMIT License `` | <script>x</script> ![t](https://h.invalid/p.png) [q](no`pe.md) \\u{{41}} https://u:{LOGIN}@h.org\n[g](docs/none.md) [g](docs/none.md)\n",
             "app/main.py": f"import os\nimport requests\nKEY = '{GH}'\nopen('{d}/PWNED','w')\n", "app/broken.py": "x = 1\ndef f(:\n", "aws.txt": f"one\ntwo {AWS}\n",
             "conf/a.json": '{"a": 1,\n "b": }\n', "conf/dup.json": '{"`x`|\\n## k": 1, "`x`|\\n## k": 2}\n', "conf/c.json": "{ // ok\n}\n", ".env": "T=1\n", "merge.py": "<" * 7 + " H\nb\n" + "=" * 7 + "\nc\n" + ">" * 7 + " x\n",
             EVIL.replace("/", "_"): "def (\n", "`": "AWS " + AWS, " sp ": AWS, "back\\u{41}slash.py": "def (\n", f"{GH}.py": "def (\n", "node_modules/x/y.js": "1\n", f"{GH}/vendor/z": "1\n", "bin": "a\0b"}
    put(bad, files); os.symlink(d / "bad/aws.txt", bad / "li`nk"); before = tree(bad)
    r = core.audit(bad); md = m.report(bad); outside, heads = same(r, md)
    assert {f["rule"] for f in r["findings"]} >= {"SECRET", "PYTHON_SYNTAX", "INVALID_JSON", "DUPLICATE_JSON_KEY", "MERGE_CONFLICT", "ENV_FILE", "BROKEN_LINK", "LICENSE_CLAIM_WITHOUT_FILE", "UNDECLARED_DEPENDENCY"}
    assert tree(bad) == before and not (d / "PWNED").exists()
    # nothing from the repository escapes its code span, nothing secret or local is printed
    assert not re.search(r"<|http|!\[|\]\(|falso|script|gpj|none\.md|requests", outside), outside
    assert set(heads) == {h for h in heads if re.fullmatch(r"#{1,4} [A-ZÀ-Ý][\w ,ãç-]+", h)} and len([h for h in heads if h.startswith("## ")]) == 5
    for x in (GH, AWS, LOGIN, str(d), d.name, "cliente-secreto"): assert x not in md, "leak"
    # evidence class: meaning in words, never swapped; limits and ignored folders are told
    assert {c for c, _ in labels} == {"COMPUTED", "INFERRED"} and len(labels) == 2
    assert "observado" in dict(labels)["COMPUTED"] and "indício" in dict(labels)["INFERRED"]
    for w in ("histórico git", "não prova que o repositório seja seguro", "confirmação humana", "Revise este relatório antes de compartilhar"): assert w in outside, w
    assert "node_modules" in md.split("## Limites")[0].split("## O que não foi examinado")[1]
    # reproduction: hashes the reader can recompute with other tools, and the core alone
    raw = cli(bad, script="claude_audit_core.py"); assert raw.returncode == 0 and hashlib.sha256(raw.stdout).hexdigest() in md
    for f in ("claude_audit_core.py", "claude_audit_report.py"): assert hashlib.sha256((HERE / f).read_bytes()).hexdigest() in md
    assert "Python " + sys.version.split()[0] in md
    # same bytes from another place, creation order, time, hash seed, language and working folder
    copy = d / "outro nome"; put(copy, dict(reversed(files.items()))); os.symlink("/nowhere", copy / "li`nk"); os.utime(copy / "aws.txt", (1, 1))
    assert m.report(copy) == md and all(cli(x, cwd=c, PYTHONHASHSEED=s, LC_ALL=l, PYTHONUTF8="0", TZ=z).stdout == md.encode()
        for x, c, s, l, z in ((bad, d, "1", "C", "UTC"), (copy, "/", "2", "C.UTF-8", "Asia/Tokyo"), ("bad", d, "3", "C", "UTC")))
    walk = os.walk                       # a disk that lists names in the opposite order
    def backwards(*x, **k):
        for b, ds, fs in walk(*x, **k): ds.reverse(); yield b, ds, fs[::-1]
    os.walk = backwards
    try: assert m.report(bad) == md
    finally: os.walk = walk
    # --verify: accepts the true report, rejects an edited report or a changed folder
    out = d / "r.md"; out.write_bytes(md.encode()); assert cli(bad, "--verify", out).returncode == 0
    for t in (md.replace("linha 3", "linha 4", 1), md + "\n", md[:-1], re.sub(r"(?m)^- .*\n", "", md, count=1), md.replace("\n", "\r\n"), ""):
        assert t != md; out.write_bytes(t.encode()); x = cli(bad, "--verify", out); assert x.returncode == 1 and b"DIFERENTE" in x.stdout
    out.write_bytes(md.encode()); (bad / "aws.txt").write_text(f"one \ntwo {AWS}\n")      # same findings, other content
    assert core.audit(bad) == r and cli(bad, "--verify", out).returncode == 1
    (bad / "aws.txt").write_text(f"one\ntwo {AWS}\n"); assert cli(bad, "--verify", out).returncode == 0
    (bad / "node_modules/x/y.js").write_text("2\n"); assert cli(bad, "--verify", out).returncode == 0   # not examined, not covered
    (bad / "vazia").mkdir(); assert cli(bad, "--verify", out).returncode == 1                          # folder names count for links
    for a in ((), (d / "nope",), (out,), (bad, "--verify"), (bad, "--verify", d / "nope"), (bad, "--x", out)):
        x = cli(*a); assert x.returncode not in (0, 1) and not x.stdout and b"Traceback" not in x.stderr, (a, x)
    # a clean folder is not declared safe
    ok = d / "ok"; put(ok, {"LICENSE": "MIT\n", "README.md": "# ok\n"}); md = m.report(ok); outside, _ = same(core.audit(ok), md)
    assert "Nenhum achado" in outside and "não prova que o repositório seja seguro" in outside
    empty = d / "vazio"; empty.mkdir(); md = m.report(empty); same(core.audit(empty), md); assert "pasta inteira" in md
    # a file name that is not UTF-8 is reported, and the hash that the core cannot print is declared missing
    odd = d / "odd"; odd.mkdir(); (odd / os.fsdecode(b"n\xff.py")).write_text("def (\n"); md = m.report(odd); same(core.audit(odd), md)
    assert "\\u{dcff}" in md and "não disponível" in md and cli(odd).stdout == md.encode()
    # folder changed while being audited: no report
    real = m.audit
    def moving(p): x = real(p); (ok / "novo").write_text("1"); return x
    m.audit = moving
    try: m.report(ok); raise AssertionError("report of a moving target")
    except m.Refused: pass
    finally: m.audit = real
    # a folder that cannot be read: no report. The core alone says nothing about it, which is the limit shown last
    (ok / "fechada").mkdir(); (ok / "fechada/a.py").write_text("def (\n"); scan = os.scandir
    def locked(p="."):
        if str(p).endswith("fechada"): raise PermissionError(13, "denied", str(p))
        return scan(p)
    os.scandir = locked
    try:
        alone = core.audit(ok); silent = "fechada" not in json.dumps(alone)
        try: m.report(ok); raise AssertionError("report of a folder that was not read")
        except m.Refused: pass
    finally: os.scandir = scan
  # whatever the core can say has a Portuguese text; what it may say in the future is shown, not dropped
  src = ast.parse((HERE / "claude_audit_core.py").read_text()); calls = [c for c in ast.walk(src) if isinstance(c, ast.Call)]
  rules = {c.args[0].value for c in calls if getattr(c.func, "id", "") == "add" and len(c.args) == 6}; assert len(rules) == 10 and rules == set(m.RULES)
  reasons = {v.value for n in ast.walk(src) if isinstance(n, ast.Dict) for k, v in zip(n.keys, n.values) if getattr(k, "value", "") == "reason" and isinstance(v, ast.Constant)}
  assert len(reasons) == 6 and reasons <= set(m.REASONS)
  f = dict(rule="NEW_`RULE", severity="CRITICAL", file="x", line=7, evidence="e|`"); f["class"] = "GUESSED"
  r = dict(tool="t/9", files_read=1, skipped=[dict(file="y", reason="new `reason")], findings=[f, f, dict(f, rule="SECRET", severity="LOW", evidence="")], limits="other limits")
  md = m.render(r, "0" * 64, []); got = read(md)
  assert Counter(g[0] for g in got[0]) == {"NEW_`RULE": 2, "SECRET": 1} and [g[2:] for g in got[0]] == [("GUESSED", "x", 7, "")] + [("GUESSED", "x", 7, "e|`")] * 2, got[0]
  assert got[1] == [("y", "new `reason")] and "other limits" in md and "CRITICAL" in md
  print("AUDIT-REPORT ok")
  if silent: print("LIMIT: the core omits an unreadable folder without saying so")
if __name__ == "__main__": main()
