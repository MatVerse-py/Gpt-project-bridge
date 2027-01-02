"""Check AUDIT-PACK: one file that stands alone, built again byte for byte, with the outputs of the separate tools,
the license inside and a Portuguese guide whose commands are really run, in an empty folder, with nothing else.
The separate tools are the oracle. All keys are synthetic."""
import ast, hashlib, json, os, random, re, shutil, stat, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from claude_check_audit_read import GH, WHO, snap, strict
from claude_check_audit_report import put
HERE = Path(__file__).resolve().parent
TOOLS = ("claude_audit_core.py", "claude_audit_report.py", "claude_audit_read.py", "claude_audit_skip.py", "claude_audit_portfolio.py")
PACK, BUILDER, GUIDE = HERE / "claude_auditor.py", HERE / "claude_audit_pack.py", HERE / "claude_auditor_guia.md"
sha = lambda b: hashlib.sha256(b).hexdigest()
def run(*a, cwd="/", py=(sys.executable,), **k): return subprocess.run([*py, *map(str, a)], cwd=cwd, capture_output=True, timeout=120, **k)
def told(x): return x.returncode, x.stdout, x.stderr
def clean(x): assert b"Traceback" not in x.stderr, x.stderr.decode(errors="replace")[-800:]; return x

def building(d):
    """Same sources, same bytes: whatever the folder, the language, the time zone, the hash seed or the Python."""
    wanted = PACK.read_bytes(); assert run(BUILDER, "--check", PACK).returncode == 0, "the published file is not the one the sources give"
    other = d / "other place"; other.mkdir()
    for n in (*TOOLS, "LICENSE", BUILDER.name, GUIDE.name): shutil.copyfile(HERE / n, other / n); os.utime(other / n, (1, 1))
    pythons = [p for p in map(shutil.which, ("python3.11", "python3.12", "python3.13", "python3.14")) if p] or [sys.executable]
    for i, (py, env) in enumerate([(p, {"PYTHONHASHSEED": str(j), "TZ": "Asia/Tokyo"}) for j, p in enumerate(pythons)] + [(sys.executable, {"LC_ALL": "C", "PYTHONUTF8": "0", "PYTHONCOERCECLOCALE": "0"})]):
        out = d / f"built{i}.py"; x = clean(run(other / BUILDER.name, out, cwd=d, py=(py, "-B"), env=dict(os.environ, **env), umask=0o077 if i % 2 else 0o022))
        assert x.returncode == 0 and out.read_bytes() == wanted and out.stat().st_mode & 0o100, x.stderr
    for i in (0, len(wanted) // 2, len(wanted) - 1):                                      # one byte changed anywhere is noticed
        bad = d / "bad.py"; bad.write_bytes(wanted[:i] + bytes([wanted[i] ^ 1]) + wanted[i + 1:]); assert run(BUILDER, "--check", bad).returncode == 1
    for n in (*TOOLS, "LICENSE", GUIDE.name):                                                       # a change in any source changes the file: an old product is noticed
        raw = (other / n).read_bytes(); (other / n).write_bytes(raw + b"# x\n"); x = run(other / BUILDER.name, "--check", PACK); assert x.returncode == 1, n; (other / n).write_bytes(raw)
    for tail in (b"# '''\n", b"x = 1\r\n", b"# \\", b"# '", b"\xff\n", b"\0\n"):                        # a source that could not be written inside exactly is refused, or kept exact
        raw = (other / TOOLS[0]).read_bytes(); (other / TOOLS[0]).write_bytes(raw + tail); out = d / "odd.py"; out.unlink(missing_ok=True); x = clean(run(other / BUILDER.name, out))
        assert x.returncode == 2 and not out.exists() or embedded(out.read_bytes())[0]["claude_audit_core"].encode() == raw + tail, tail; (other / TOOLS[0]).write_bytes(raw)

def embedded(raw):
    """What is written inside the file, read without running it."""
    got = {}
    for n in ast.parse(raw).body:
        if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name):
            try: got[n.targets[0].id] = ast.literal_eval(n.value)
            except ValueError: pass
    return got["SOURCES"], got["LICENSE"], got["GUIDE"]

def inside():
    raw = PACK.read_bytes(); sources, licence, guide = embedded(raw)
    assert {k + ".py": v.encode() for k, v in sources.items()} == {t: (HERE / t).read_bytes() for t in TOOLS}
    assert licence.encode() == (HERE / "LICENSE").read_bytes() and guide.encode() == GUIDE.read_bytes()
    assert (HERE / "LICENSE").read_bytes() in raw and raw.startswith(b"#!/usr/bin/env python3\n")  # a person who opens the file can read the license and every line of code
    assert all((HERE / t).read_bytes() in raw for t in TOOLS) and max(map(len, raw.split(b"\n"))) < 2000
    for text in (raw.decode(), *sources.values()):                                            # nothing to install, nothing that talks to the network
        for n in ast.walk(ast.parse(text)):
            for m in [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module] if isinstance(n, ast.ImportFrom) else []:
                top = m.split(".")[0]; assert top in sources or top in sys.stdlib_module_names, m
                assert top not in {"socket", "http", "ssl", "ftplib", "smtplib", "ctypes"} and m not in {"urllib", "urllib.request"}, m

def tree(root, g):
    bodies = ["x = 1\n", "def (\n", "import requests\nimport b\n", f"K = '{GH}'\n", '{"a": 1, "a": 2}', "", '{"a": }', "{ // c\n}", "a\0b", "[x](a/b.md) [y](../c.py) [w](b)\n", "MIT License\n", "flask\n", "<" * 7 + " A\n" + ">" * 7 + " B\n", "run helper.py\n", "import helper\n"]
    names = ["a.py", "b.py", "a.json", "README.md", "b.md", "LICENSE", "requirements.txt", ".env", "x.bin", "pyproject.toml", "ação ñ.md"]; dirs = [root]; root.mkdir()
    for _ in range(g.randint(1, 6)): p = g.choice(dirs) / g.choice(["a", "b c", "d", "build", "dist", "node_modules", "vendor"]); p.mkdir(exist_ok=True); dirs.append(p)
    for _ in range(g.randint(2, 14)): (g.choice(dirs) / g.choice(names)).write_text(g.choice(bodies), encoding="utf-8")
    if g.random() < .4: p = g.choice(dirs) / "link"; p.exists() or os.symlink(g.choice([".", "/nowhere"]), p)
    if g.random() < .3: p = g.choice(dirs) / "pipe"; p.exists() or os.mkfifo(p)

def same_outputs(d, alone, apart):
    """stdout, stderr and exit code equal to those of the separate tools, run as an ordinary user."""
    def both(tool, args, pack_args=None, cwd="/", env=None):
        k = dict(cwd=cwd, env=dict(os.environ, **(env or {})), **WHO)
        a, b = clean(run(alone, *(pack_args or args), **k)), clean(run(apart / tool, *args, py=(sys.executable, "-B"), **k)); assert told(a) == told(b), (args, a.stderr[-300:], b.stderr[-300:], a.returncode, b.returncode); return b
    skip, many = "claude_audit_skip.py", "claude_audit_portfolio.py"
    w = d / "w"; w.mkdir(); roots = []
    for s in range(40): tree(w / f"p {s}", random.Random(s)); roots.append(w / f"p {s}")
    full = d / "full"; roots.append(full)
    put(full, {"app/a.py": f"import os, requests\nK='{GH}'\n", "b.py": "def (\n", "c.json": "", "README.md": "MIT License\n[q](no`pe.md) <b>x</b>\n", "dist/k.js": f"a={GH};b={GH}", "vendor/v/x.bin": "\0", "node_modules/z/a.py": "def (\n", ".env": "A=1\n", "shut/a.py": "x", "shut.txt": "y", "big.txt": "x" * 2_000_001})
    (d / "void").mkdir(); roots.append(d / "void")
    with open(os.fsencode(full) + b"/nome\xff.py", "w") as f: f.write("def (\n")
    os.chmod(full / "shut", 0); os.chmod(full / "shut.txt", 0)
    def one(r):
        x = both(skip, [r, "--json"]); strict(x.stdout); y = both(skip, [r]); assert x.returncode == y.returncode == 0 and len(y.stdout) > 500; return y.stdout
    with ThreadPoolExecutor(4) as pool: reports = list(pool.map(one, roots))
    assert len(set(reports)) > 30 and "Auditoria incompleta" in reports[40].decode() and GH not in "".join(r.decode() for r in reports)
    assert both(skip, [full, "--json"], env={"LC_ALL": "C", "PYTHONUTF8": "0", "PYTHONCOERCECLOCALE": "0"}).stdout == both(skip, [full, "--json"]).stdout
    both(skip, [".", "--json"], cwd=roots[1]); both(skip, ["p 2"], cwd=w)
    # a report goes from one to the other: written by either, accepted by either, and a change is refused by both
    rep = d / "r.md"; rep.write_bytes(reports[3]); os.chmod(rep, 0o644); assert both(skip, [roots[3], "--verify", rep]).returncode == 0
    rep.write_bytes(reports[3].replace(b"Resumo", b"resumo", 1)); assert both(skip, [roots[3], "--verify", rep]).returncode == 1
    assert both(skip, [roots[3], "--verify", d / "none.md"]).returncode == 2
    # many projects, with names that look like options, text that tries to be markup, a loose file and a closed project
    many_root = d / "many"; many_root.mkdir()
    for s in range(4): tree(many_root / f"p{s}", random.Random(100 + s))
    put(many_root, {"--conjunto/a.py": "def (\n", "--json/a.json": "", "-x/LICENSE": "x\n", "x`](http:e) **b**/a.py": "x=1\n", "loose.txt": "x", "closed/a.py": "x"}); os.symlink(many_root / "p0", many_root / "link"); os.chmod(many_root / "closed", 0)
    x = both(many, [many_root], ["--conjunto", many_root]); assert x.returncode == (1 if WHO or os.geteuid() else 0) and "`--conjunto`" in x.stdout.decode() and "8 projetos auditados" in x.stdout.decode(), x.stdout.decode()[:400]
    both(many, ["."], ["--conjunto", "."], cwd=many_root); assert both(many, [d / "void"], ["--conjunto", d / "void"]).returncode == 2
    for p in (full / "shut", many_root / "closed"): os.chmod(p, 0o755)
    return rep

def alone_and_safe(d, alone):
    """The file does not need, run or write anything around it."""
    trap = "import pathlib\npathlib.Path({!r}).write_text('ran')\nraise SystemExit(99)\n".format(str(d / "PWNED")); e = d / "trap"; e.mkdir(); os.chmod(e, 0o777)
    names = [t[:-3] for t in TOOLS] + ["json", "ast", "re", "os", "tomllib", "hashlib", "pathlib", "contextlib", "subprocess", "importlib", "types", "sitecustomize", "concurrent"]
    put(e, {f"{n}.py": trap for n in names} | {"projects/one/json.py": trap, "projects/one/a.json": ""}); shutil.copyfile(alone, e / "auditor.py")
    for args in ([".", "--json"], ["."], ["--conjunto", "projects"], ["--licenca"], ["--guia"], ["--versao"], []):                 # inside the audited folder, started from there
        x = clean(run("auditor.py", *args, cwd=e)); assert x.returncode == (0 if args else 2) and not (d / "PWNED").exists(), (args, x.stderr)
    x = clean(run(alone, e, "--json", env=dict(os.environ, PYTHONPATH=str(d / "lib")))); assert x.returncode == 0
    (d / "lib").mkdir(); shutil.copy(e / TOOLS[0], d / "lib"); assert run(alone, e, "--json", env=dict(os.environ, PYTHONPATH=str(d / "lib"))).stdout == x.stdout and not (d / "PWNED").exists()
    assert not list(d.rglob("__pycache__"))
    # every file opened for writing, every connection and every program started is announced by Python itself
    spy = d / "spy.py"; spy.write_text("""import os, runpy, sys
def hook(name, a):
    if name == "open" and (isinstance(a[1], str) and set(a[1]) & set("wax+") or isinstance(a[2], int) and a[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT)) or name.startswith(("socket.", "shutil.", "tempfile.", "ctypes.", "urllib.")) or name in ("os.mkdir", "os.remove", "os.rename", "os.rmdir", "os.symlink", "os.link", "os.chmod", "os.truncate", "os.system", "os.exec", "os.fork"): os.write(2, f"SPY {name} {a}\\n".encode())
    if name == "subprocess.Popen" and "--conjunto" not in sys.argv: os.write(2, b"SPY program\\n")
sys.argv = sys.argv[1:]; sys.path.insert(0, ""); sys.addaudithook(hook); runpy.run_path(sys.argv[0], run_name="__main__")
"""); home = d / "ro"; home.mkdir(); shutil.copyfile(alone, home / "auditor.py"); before = snap(home), snap(e)
    for args in ([e, "--json"], [e], ["--conjunto", e / "projects"]): x = clean(run(spy, home / "auditor.py", *args, py=(sys.executable, "-B"))); assert x.returncode == 0 and b"SPY" not in x.stderr and len(x.stdout) > 50, x.stderr[-500:]
    assert (snap(home), snap(e)) == before
    # the file does not accuse itself
    lone = d / "lone"; lone.mkdir(); shutil.copyfile(alone, lone / "auditor.py"); shutil.copyfile(HERE / "LICENSE", lone / "LICENSE"); assert strict(run(alone, lone, "--json").stdout)["findings"] == []

def told_in_portuguese(d, alone):
    for a, same in ((["--licenca"], HERE / "LICENSE"), (["--guia"], GUIDE)): x, y = run(alone, *a), clean(run(alone, *a, env=dict(os.environ, PYTHONIOENCODING="ascii"))); assert x.returncode == 0 and x.stdout == y.stdout == same.read_bytes()
    v = run(alone, "--versao").stdout.decode(); assert all(f"{sha(p.read_bytes())}  {n}" in v for p, n in [(alone, alone.name)] + [(HERE / t, t) for t in TOOLS]), v
    ok = d / "ok"; ok.mkdir()
    for a in ([], ["--conjunto"], ["--json"], [d / "nada"], [ok, "--jsn"], [ok, "--json", "x"], [ok, "--verify"], ["--conjunto", d / "nada"], ["--conjunto", ok, "x"], ["--licenca", "x"], ["--help", "x"]):
        x = clean(run(alone, *a)); assert x.returncode == 2 and not x.stdout and "Uso:" in x.stderr.decode(), a
    x = run(alone, "--help"); assert x.returncode == 0 and "Uso:" in x.stdout.decode() and "--verify" in x.stdout.decode()
    # an older Python, or a system without the needed calls, gets a sentence and not an error of the language
    ast.parse(alone.read_bytes(), feature_version=(3, 7))
    for lie, word in (("sys.version_info = (3, 10, 9, 'final', 0)", "3.11"), ("del os.O_NOFOLLOW", "Linux")):
        x = clean(run("-c", f"import os, runpy, sys\n{lie}\nsys.argv = [{str(alone)!r}, {str(ok)!r}]\nrunpy.run_path(sys.argv[0], run_name='__main__')")); assert x.returncode == 2 and not x.stdout and word in x.stderr.decode(), x.stderr

def guide(d, alone):
    """From zero: an empty folder, the file, the commands of the guide in order. What the guide shows is what must appear."""
    text = GUIDE.read_text(encoding="utf-8"); blocks = re.findall(r"(?ms)^```(\w*)\n(.*?)^```$", text); assert text.count("```") == 2 * len(blocks) and {k for k, _ in blocks} == {"bash", "text"}
    assert all(blocks[i - 1][0] == "bash" for i, (k, _) in enumerate(blocks) if k == "text") and sum(k == "text" for k, _ in blocks) >= 4
    cmds = "".join(b for k, b in blocks if k == "bash"); assert all(x in cmds for x in ("--verify", "--conjunto", "--json", "--licenca", "--versao")) and not re.search(r"claude_audit_(core|read|skip|report|portfolio)\.py", cmds)
    assert all(w in text for w in ("Python 3.11", "Windows", "MIT", "histórico", "falso")) and not re.search(r"(?<!sem )\bgarant", text)
    for py in [p for p in map(shutil.which, ("python3.11", "python3.12", "python3.13")) if p] or [sys.executable]:
        v = Path(tempfile.mkdtemp(dir=d)); os.chmod(v, 0o777); b = Path(tempfile.mkdtemp(dir=d)); os.chmod(b, 0o755); (b / "python3").write_text(f'#!/bin/sh\nexec {py} "$@"\n'); os.chmod(b / "python3", 0o755); shutil.copyfile(alone, v / "auditor.py"); os.chmod(v / "auditor.py", 0o644)
        for i, (kind, body) in enumerate(blocks):
            if kind != "bash": continue
            x = subprocess.run(["bash", "--noprofile", "--norc", "-euo", "pipefail", "-c", body], cwd=v, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", timeout=120, env={"PATH": f"{b}:/usr/bin:/bin", "HOME": str(v), "LANG": "C.UTF-8"}, **WHO); assert x.returncode == 0 and not x.stderr, (py, body, x.stderr)
            if i + 1 < len(blocks) and blocks[i + 1][0] == "text": assert x.stdout == blocks[i + 1][1], (py, body, x.stdout)

def main():
  with tempfile.TemporaryDirectory() as d:
    os.chmod(d, 0o755); d = Path(d); only = d / "only"; only.mkdir(); alone = only / "auditor.py"; shutil.copyfile(PACK, alone); os.chmod(alone, 0o755); apart = d / "apart"; apart.mkdir()
    for t in TOOLS: shutil.copyfile(HERE / t, apart / t); os.chmod(apart / t, 0o644)
    assert os.access(PACK, os.X_OK) and subprocess.run([alone, "--licenca"], capture_output=True).returncode == 0
    building(d); inside(); same_outputs(d, alone, apart); alone_and_safe(d, alone); told_in_portuguese(d, alone); guide(d, alone); assert sorted(p.name for p in only.iterdir()) == ["auditor.py"]
  print("LIMIT: the report written by the single file names the separate tools in its commands")
  print("AUDIT-PACK ok")
if __name__ == "__main__": main()
