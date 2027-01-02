"""Check AUDIT-PORTFOLIO: nothing lost or counted twice, failures named, repository text inert, secrets masked."""
import json, os, re, subprocess, sys, tempfile
from pathlib import Path
import claude_audit_portfolio as P
HERE = Path(__file__).resolve().parent; TOKEN = "gh" + "p_" + "A1b2" * 9
def run(d): return subprocess.run([sys.executable, "-B", str(HERE / "claude_audit_portfolio.py"), str(d)], capture_output=True, text=True, encoding="utf-8")
def put(root, files):
    for n, t in files.items(): p = root / n; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(t, encoding="utf-8")
def section(t, i): return re.split(r"(?m)^## ", t)[i]
with tempfile.TemporaryDirectory() as d:
    d = Path(d); root = d / "r"; evil = "x`](http:e) **b**"
    put(root, {"clean/LICENSE": "MIT\n", "clean/a.py": "x=1\n", "broken/LICENSE": "MIT\n", "broken/a.py": "def (\n", "broken/b.json": "{", "leak/k.py": f"K='{TOKEN}'\n",
               "deps/LICENSE": "MIT\n", "deps/a.py": "import numpy\nimport pandas\n", "deps/README.md": "[x](no.md)\n", "claim/README.md": "MIT License\n", "env/LICENSE": "x\n", "env/.env": "A=1\n",
               f"{evil}/a.py": "x=1\n", f"{TOKEN}/LICENSE": "x\n", "organization_project-v5-sovereign/LICENSE": "x\n", "loose.txt": "x"})
    os.symlink(root / "clean", root / "link"); r = run(root); t = r.stdout; assert r.returncode == 0, r.stderr
    alone = {p.name: P.one(p) for p in root.iterdir() if p.is_dir() and not p.is_symlink()}; total = sum(len(a["findings"]) for a in alone.values())
    assert f"{len(alone)} projetos auditados" in t and f"{total} achados" in t
    rows = [list(map(int, m)) for m in re.findall(r"(?m)^\| \d\. [^|]+\| (\d+) \| (\d+) \|$", t)]; assert rows == [[3, 2], [1, 1], [3, 3], [3, 1]], rows
    assert sum(x[0] for x in rows) == total
    one, two, lic, inst, none = (section(t, i) for i in range(1, 6))
    assert all(x in one for x in ("`broken`, `a.py`, linha 1", "`broken`, `b.json`", "`leak`, `k.py`, linha 1")) and "indício" in one and "`env`" in two and "`claim`" in lic and "`leak`" in lic and "`deps` (2)" in inst and "`deps` (1)" in inst and "`clean`" in none and "`broken`" not in none
    assert TOKEN not in t and TOKEN[:20] not in t and "[REDACTED]" in none and "`organization_project-v5-sovereign`" in none
    bare = re.sub(r"(`+)(?!`).*?(?<!`)\1(?!`)", "", t); assert "http" not in bare and "**b**" not in bare       # a name never leaves its code span
    assert "`link`: atalho" in t and "`loose.txt`" in t and run(root).stdout == t
    # a project that cannot be audited is named and never counted as clean
    real = P.one; P.one = lambda p: None if p.name == "clean" else real(p); x = P.render(*P.collect(root)); P.one = real
    assert "1 projeto não pôde" in x and "`clean`" not in x.split("## Sem achados")[1] and f"{len(alone) - 1} projetos auditados" in x
    many = {"m": {"files_read": 1, "findings": [dict(rule="NEW_RULE", severity="HIGH", file=f"f{i}", line=1, evidence="e", **{"class": "COMPUTED"}) for i in range(45)], "complete": False}}
    x = P.render(many, []); assert "45 achados" in x and "e mais 5" in x and "`NEW_RULE`" in x and "incompleta em `m`" in x
    (d / "empty").mkdir(); assert run(d / "empty").returncode == 2 and run(d / "none").returncode == 2
print("AUDIT-PORTFOLIO ok")
