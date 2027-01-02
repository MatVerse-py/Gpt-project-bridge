"""Check AUDIT-CLEAR: an empty JSON file, an absent module of the project and a long ordinary name are told with the right
cause, in the JSON and in the Portuguese report; no synthetic secret leaves through any field; no older finding is lost.
Every key here is synthetic."""
import json, os, random, re, string, subprocess, sys, tempfile, time
from pathlib import Path
import claude_audit_core as core, claude_audit_read as read, claude_audit_report as paper, claude_audit_skip as skip
import claude_audit_portfolio as portfolio
from claude_check_audit_core import put
HERE = Path(__file__).resolve().parent; GH = "gh" + "p_" + "aB3dE5fG7hJ9kL1mN3pQ5rS7tU9vW1xY3zA5"; AWS = "AK" + "IA" + "Q7ZP2M4XK9TR5WLB"; HF = "hf" + "_" + "QwErTyUiOpAsDfGhJkLzXcVbNmQwErTyUi"
def rows(r, *rules): return [(f["rule"], f["file"], f["line"], f["evidence"]) for f in r["findings"] if f["rule"] in rules]
def strong(r): return [(f["rule"], f["severity"], f["class"]) for f in r["findings"] if f["rule"] != "NO_LICENSE"]
def every(d): return [core.audit(d), json.loads(read.dumps(read.audit(d))), json.loads(skip.dumps(skip.audit(d)))]
LIB, MOD = "UNDECLARED_DEPENDENCY", "MODULE_NOT_FOUND"

# 1. JSON with nothing in it
with tempfile.TemporaryDirectory() as d:
    d = Path(d); put(d, {"a.json": "", "b.json": " \n\t\r\n", "d.json": "{", "e.json": "x", "f.json": "null", "g.json": "// only\n", "h.json": "[1,]"}); (d / "c.json").write_bytes(b"\xef\xbb\xbf")
    for r in every(d):
        got = {f: e for _, f, _, e in rows(r, "INVALID_JSON")}; assert set(got) == {"a.json", "b.json", "c.json", "d.json", "e.json", "h.json"}, got
        assert all(got[x] == "the file is empty" for x in ("a.json", "b.json", "c.json")) and not any("empty" in got[x] for x in ("d.json", "e.json", "h.json")) and got["e.json"] == "Expecting value"
        assert {x for x in strong(r)} == {("INVALID_JSON", "HIGH", "COMPUTED")} and any(s["file"] == "g.json" for s in r["skipped"])
    md = skip.report(d); assert "the file is empty" in md and "vazio" in md

# 2. A module of the project that is not there, and a library that was not declared
def one(files):
    with tempfile.TemporaryDirectory() as d:
        d = Path(d); put(d, {"LICENSE": "MIT\n", **files}); out = [rows(r, LIB, MOD) for r in every(d)]; assert out[0] == out[1] == out[2]; return [(x[0], *x[1:3]) for x in out[0]], [x[3] for x in out[0]]
def kind(files): got, _ = one({"run.py": "import json\nimport helper\n", **files}); assert len(got) == 1 and got[0][1:] == ("run.py", 2), got; return got[0][0]
OWN = [{"README.md": "Start with helper.py\n"}, {"README.md": "| `src/helper.py` | x |\n"}, {"Dockerfile": "FROM x\nCOPY helper.py /app/\n"}, {"tree.txt": "├── helper.py\n"}, {"n.md": "see (./helper.py)."}, {"n.md": "helper.py"},
       {"README.md": "python3 -B helper/start.py\n"}, {"README.md": "$ python ./helper/a/b.py x\n"}, {"x.ps1": "python .\\helper.py\n"},
       {"pyproject.toml": '[project]\nname = "helper"\n'}, {"pyproject.toml": '[project]\nname = "x"\nscripts = {go = "helper.cli:main"}\n'}, {"pyproject.toml": '[tool.setuptools]\npy-modules = ["helper"]\n'},
       {"pyproject.toml": '[tool.poetry]\nname = "Helper"\n'}, {"pyproject.toml": '[tool.poetry]\npackages = [{include = "helper", from = "src"}]\n'}]
OWN += [{"pyproject.toml": '[tool.setuptools]\npackages = ["helper.core"]\n'}, {"pyproject.toml": '[project.gui-scripts]\ngo = "helper:main"\n'}, {"requirements.txt": "numpy  # not for helper.py\n"}]
NOT = [{}, {"README.md": "Uses helper, a library\n"}, {"README.md": "my-helper.py xhelper.py helper.pyc helper.pyi a.helper.py helperxpy Helper.py\n"}, {"README.md": "https://h.org/x/helper.py and [x](http://h.org/helper.py)\n"},
       {"log.txt": 'File "/usr/lib/python3/dist-packages/helper.py", line 1\nFile "C:\\Py\\Lib\\site-packages\\helper.py"\n/usr/lib/python3.11/helper.py\n'}, {"README.md": "adapted from helper/core/x.py\npython -m helper\npip install helper\n"},
       {"helper/Dockerfile": "FROM x\n"}, {"pyproject.toml": '[project]\nname = "helper-demo"\nkeywords = ["helper"]\n'}, {"requirements.txt": "helper.py==2\n", "README.md": "helper.py\n"}, {"pyproject.toml": 'project = {name = ["helper"]}\n'},
       {"helper.so": "x", "README.md": "helper.py\n"}]
for f in OWN: assert kind(f) == MOD, f
for f in NOT: assert kind(f) == LIB, f
got, ev = one({"a/run.py": "import helper, numpy\nimport helper\nfrom other.x import y\n", "b.py": "import helper\n", "README.md": "x\nhelper.py\nother.py\n"})
assert got == [(MOD, "a/run.py", 1), (LIB, "a/run.py", 1), (MOD, "a/run.py", 3), (MOD, "b.py", 1)] or sorted(got) == sorted([(MOD, "a/run.py", 1), (LIB, "a/run.py", 1), (MOD, "a/run.py", 3), (MOD, "b.py", 1)]), got
assert sum("helper" in e and "README.md, line 2" in e for e in ev) == 2 and sum("other" in e and "README.md, line 3" in e for e in ev) == 1 and not any("library" in e or "declar" in e for e in ev if "numpy" not in e)
assert "b.md, line 1" in one({"run.py": "import helper\n", "z.md": "helper.py", "b.md": "helper.py\nhelper.py"})[1][0]
assert one({"run.py": "import helper\n", "README.md": "helper.py", "requirements.txt": "helper\n"})[0] == [] == one({"run.py": "import helper\n", "x/helper.py": "", "README.md": "helper.py"})[0] == one({"run.py": "try:\n  import helper\nexcept ImportError: pass\n", "README.md": "helper.py"})[0]
for lib in ("discord", "web", "bottle", "six", "yaml", "cv2"): assert one({"run.py": f"import {lib}\n", "README.md": f"made with {lib}.py\n"})[0] == [(LIB, "run.py", 1)], lib     # libraries whose own name or file ends in .py
with tempfile.TemporaryDirectory() as d:
    d = Path(d); put(d / "p", {"run.py": "import helper\nimport link\n", "README.md": "helper.py link.py\n"}); (d / "far").mkdir(); os.symlink(d / "far", d / "p/link")
    for r in every(d / "p"): assert [(x[0], x[2]) for x in rows(r, LIB, MOD)] == [(MOD, 1), (LIB, 2)], rows(r, LIB, MOD)          # behind a shortcut: not called absent
    assert all(f["severity"] == "MEDIUM" and f["class"] == "INFERRED" for f in r["findings"] if f["rule"] in (LIB, MOD))
    md = skip.report(d / "p"); part = md.split("Regra `MODULE_NOT_FOUND`")[1].split("####")[0]; assert "próprio projeto" in part and "helper" in part and "link" not in part.split("O que fazer")[1].split("- `")[1]
    md = portfolio.render(*portfolio.collect(d)); assert "próprio projeto" in md.split("## 2.")[1].split("## 3.")[0] and "MODULE_NOT_FOUND" in paper.RULES
    # a name outside UTF-8 that gives the sign must not break the output, and an unread folder may hold the module
    w = d / "w"; put(w, {"run.py": "import helper\n"}); (w / os.fsdecode(b"n\xff.md")).write_text("helper.py"); json.loads(skip.dumps(skip.audit(w))); skip.report(w).encode(); assert rows(skip.audit(w), MOD)
    real = read.os.scandir
    class Shut:
        def __getattr__(self, n): return getattr(os, n)
        def scandir(self, p):
            if str(p).endswith("closed"): raise PermissionError
            return real(p)
    (d / "p/closed").mkdir(); read.os = Shut()
    try: r = read.audit(d / "p")
    finally: read.os = os
    assert r["complete"] is False and [(x[0], x[3]) for x in rows(r, MOD)] == [(MOD, "imports helper; it looks like a file of the project and may be in what was not read")], r

# 3. Long ordinary names are shown; what may be a key is not, wherever it appears
GOOD = ["organization_project-v5-sovereign", "relatorio_final_auditoria_2025-03-07_revisado", "MatVerseCoreArchitectureDocumentV2Final", "test_portfolio_keeps_every_finding_once_2", "ESPECIFICACAO_TECNICA_DO_SISTEMA_V3_FINAL", "customer_billing_address_line_2_override",
        "20250307_backup_configuracao_servidor", "DOCUMENTO-ESTRATEGICO-INTEGRADO-MATVERSE-2"]
g = random.Random(510859281488); pick = lambda a, n: "".join(g.choice(a) for _ in range(n)); HEX = "0123456789abcdef"; low, up, dig = string.ascii_lowercase, string.ascii_uppercase, string.digits
MAKE = {"hex32": lambda: pick(HEX, 32), "hex64": lambda: pick(HEX, 64), "base62": lambda: pick(low + up + dig, 40), "base64url": lambda: pick(low + up + dig + "-_", 43), "base36": lambda: pick(low + dig, 32), "base32": lambda: pick(up + "234567", 32),
        "uuid": lambda: "-".join(pick(HEX, n) for n in (8, 4, 4, 4, 12)), **{f"groups of {n}": lambda n=n: "-".join(pick(up + dig, n) for _ in range(32 // n + 1)) for n in (4, 5, 6, 8)}, "lower groups": lambda: "_".join(pick(low + dig, 5) for _ in range(7)),
        "prefixed": lambda: "backup_" + pick(low + up + dig, 32), "suffixed": lambda: pick(low + dig, 32) + "-relatorio-final-revisado", "inside": lambda: "relatorio_final_" + pick(low + up + dig, 24) + "_revisado_auditoria"}
def risky(s): return bool(re.search(r"\d", s) and re.search(r"[A-Za-z]", s))
shown = {}
for n in GOOD: assert core.redact(n + ".md") == n + ".md" and core.redact("docs/" + n) == "docs/" + n, n
for what, make in MAKE.items():
    keys = [k for k in (make() for _ in range(20_000)) if risky(k)]; shown[what] = sum(k in core.redact(k) for k in keys)
assert not any(shown.values()), shown
for w in ("senha", "password", "API_KEY", "token", "client-secret", "chave"): assert "verao" not in core.redact(f"servidor_producao_{w}_verao_2025_relatorio"), w      # a name that announces a password stays masked
for k in (GH, AWS, HF):
    for s in (k, f"relatorio_final_auditoria_2025_{k}", f"{k}_relatorio_final_auditoria_2025", f"docs/relatorio_final_2025_{k}.md"): assert k not in core.redact(s), s[:20]
for s in ("decade-facade-beaded-cafe-decade-facade-1", "relatorio_final_aBcD_revisado_auditoria_2", "relatorio_a1_b22_c3_d44_e5_f66_g7_h88_i9_x10", "relatorio_final_auditoria_123456789012", "relatorio_final_revisado_bcdfghk_2", "relatorio_final_banamorelitosaperidocuna_2"): assert core.redact(s) == "[REDACTED]", s
k = "0123456789abcdef" * 4; assert core.redact(f"objects/{k}") == f"objects/{k}" and core.redact(k) == "[REDACTED]"      # a hash in a path was shown before and still is
for what in ("base62", "base36", "base32", "inside"): k = next(k for k in iter(MAKE[what], None) if risky(k)); assert k not in core.redact(f"docs/{k}.md") and core.redact(f"docs/{k}.md").startswith("docs/"), what      # also in a subfolder
with tempfile.TemporaryDirectory() as d:
    d = Path(d); K = [pick(low + up + dig, 40) + "7a" for _ in range(6)]; A = GOOD
    put(d / "p", {f"{A[0]}.py": "def (\n", f"{A[1]}.json": "", f"docs/{A[2]}.py": "def (\n", "README.md": f"[x]({A[3]}.md) [y]({K[0]}.md) [z](docs/{K[1]})\nMIT License {K[2]}\npython {K[3]}.py\n", f"{K[4]}.json": "", f"docs/{K[5]}.py": "def (\n",
                  "dup.json": f'{{"{A[5]}": 1, "{A[5]}": 2}}', f"{GH}.json": "", "leak.py": f"import k{K[0]}\nimport helper\n", f"docs/{GH}.md": "helper.py\n", f"dist/{K[4]}.js": f"k='{AWS}'\n", "dist/a.js": "x"})
    texts = [json.dumps(core.audit(d / "p"), ensure_ascii=False), skip.dumps(skip.audit(d / "p")).decode(), read.report(d / "p"), skip.report(d / "p"), portfolio.render(*portfolio.collect(d))]
    for t in texts:
        for k in (*K, GH, AWS): assert k not in t and k[:16] not in t, "leak"
        assert all(A[i] in t for i in ((0, 1, 2, 3, 5) if t is not texts[-1] else (0, 1, 2, 5)))

# 4. Nothing older is lost: with the three changes switched off, a second copy gives the former findings
before = read.private(core); before.readable = lambda s: False; before.project_module = lambda *a: None; before.EMPTY = before.re.compile(r"(?!)")
def parts(f): return f["file"], f["line"], f["severity"], f["class"]
pool = {"a.py": "import helper\nimport numpy\n", "b.py": "def (\n", "c.json": "", "d.json": "{", "README.md": "helper.py\n[a](no.md)\nMIT License\n", "k.txt": GH, ".env": "A=1", "e.json": '{"a":1,"a":2}', "m.py": "<" * 7 + " H\n" + ">" * 7 + " x\n", "requirements.txt": "numpy\n", "LICENSE": "x", "s/f.json": " \n", "s/g.py": "import numpy.x\n", GOOD[0] + ".json": ""}
kinds = set()
for seed in range(200):
    g = random.Random(seed)
    with tempfile.TemporaryDirectory() as d:
        d = Path(d); put(d, {n: pool[n] for n in sorted(pool) if g.random() < .5}); new, old = core.audit(d)["findings"], before.audit(d)["findings"]; assert len(new) == len(old)
        name = lambda f: f["file"].replace("[REDACTED]", GOOD[0]); key = lambda f: (name(f), f["line"], f["severity"], f["class"], f["evidence"].split(";")[0] if "imports" in f["evidence"] else f["rule"])
        for a, b in zip(sorted(new, key=key), sorted(old, key=key)):
            assert key(a) == key(b), (a, b); change = (b["rule"], a["rule"], b["evidence"] == a["evidence"]); kinds.add(change)
            if not change[2]: assert change[:2] == (LIB, MOD) and "helper" in a["evidence"] or a["rule"] == "INVALID_JSON" and b["evidence"] == "Expecting value" and a["evidence"] == "the file is empty"
            else: assert a["rule"] == b["rule"]
assert (LIB, MOD, False) in kinds and ("INVALID_JSON", "INVALID_JSON", False) in kinds and len(kinds) > 6
for big in ("helper_" * 250_000, "a.py " * 380_000, "python -a " * 190_000, "ab1-" * 490_000, "x" * 1_900_000 + "1", "python " + "-a " * 600_000):    # long lines take time in proportion to their size
    with tempfile.TemporaryDirectory() as d: put(Path(d), {"a.py": "import helper\n", "README.md": "MIT License " + big}); start = time.time(); core.audit(d); assert time.time() - start < 6, (big[:10], time.time() - start)
print("AUDIT-CLEAR ok")
# A limit, measured: a passphrase of ordinary words used as a name cannot be told from a title
assert "correct-horse-battery-staple-orange-42" in core.redact("correct-horse-battery-staple-orange-42"); print("LIMIT: a passphrase made of ordinary words is shown when it is a name")
