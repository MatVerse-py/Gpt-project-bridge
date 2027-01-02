"""Check AUDIT-READ: what could not be read is told, with a reason, and never passes for "nothing found"; names outside
UTF-8 give valid JSON in any language of the system; on a folder that can be read, every byte is as before.
Permissions are real: when this runs as root, the tool is run as an unprivileged user. All keys are synthetic."""
import errno, hashlib, json, os, random, re, shutil, stat, subprocess, sys, tempfile
from collections import Counter
from pathlib import Path
import claude_audit_core as core
import claude_audit_read as m
import claude_audit_report as old
from claude_check_audit_report import plain, put, read, same, spans
HERE = Path(__file__).resolve().parent
TOOLS = ("claude_audit_core.py", "claude_audit_report.py", "claude_audit_read.py")
GH = "gh" + "p_" + "aB3dE5fG7hJ9kL1mN3pQ5rS7tU9vW1xY3zA5"
WHO = dict(user=65534, group=65534, extra_groups=[]) if os.geteuid() == 0 else {}
KEYS = ("rule", "severity", "class", "file", "line", "evidence")
def strict(raw):
    """JSON that any reader takes: UTF-8, no lone surrogate, no repeated key."""
    o = json.loads(raw.decode("utf-8"), object_pairs_hook=core.unique); json.dumps(o, ensure_ascii=False).encode("utf-8"); return o
def snap(root): return sorted((os.fsencode(p), p.lstat().st_mtime_ns, p.lstat().st_mode, p.lstat().st_size) for p in root.rglob("*"))
def rows(r): return Counter(tuple(f[k] for k in KEYS) for f in r["findings"])
def gaps(r): return {s["file"]: s["reason"] for s in r["skipped"] if "not readable" in s["reason"]}

def main():
  with tempfile.TemporaryDirectory() as d:
    os.chmod(d, 0o755); d = Path(d); bin_ = d / "bin"; bin_.mkdir()
    for t in TOOLS: shutil.copy(HERE / t, bin_); os.chmod(bin_ / t, 0o644)
    os.chmod(bin_, 0o755)
    def cli(*a, tool="claude_audit_read.py", **env):
        x = subprocess.run([sys.executable, "-B", str(bin_ / tool), *a], cwd="/", capture_output=True, timeout=60, env=dict(os.environ, **env), **WHO)
        assert b"Traceback" not in x.stderr, x.stderr.decode(errors="replace")[-600:]; return x
    def shut(*paths, mode=0): [os.chmod(p, mode) for p in paths]
    def reopen(root):
        for b, ds, _ in os.walk(root):
            for x in ds:
                if not (Path(b) / x).is_symlink(): os.chmod(Path(b) / x, 0o755)
    # 1. folders that can be read: same JSON and same report as the tools that already existed, byte for byte
    def tree(root, g, rich=False):
        """A random project, with everything the core knows how to skip or report."""
        bodies = ["x = 1\n", "def (\n", "import requests\nimport b\n", f"K = '{GH}'\n", '{"a": 1, "a": 2}', '{"a": }', "{ // c\n}", "a\0b", "see [x](a/b.md) [y](../c.py) [z](d/e/f.md) [w](b)\n", "MIT License\n", "flask\n", "<" * 7 + " A\n" + ">" * 7 + " B\n", "# requests\nrequests\n"]
        names = ["a.py", "b.py", "c.py", "a.json", "b.json", "README.md", "b.md", "f.md", "LICENSE", "requirements.txt", ".env", "x.bin", "pyproject.toml"]; dirs = [root]
        root.mkdir()
        for _ in range(g.randint(2, 7)): p = g.choice(dirs) / g.choice(["a", "b", "d", "e", "build", "requirements"]); p.mkdir(exist_ok=True); dirs.append(p)
        for _ in range(g.randint(3, 16)):
            p = g.choice(dirs) / g.choice(names); p.exists() or p.write_text(g.choice(bodies))
        if rich:                                                                         # links into folders, and a dependency declared in one place
            for p in {g.choice(dirs) for _ in range(3)}: (p / "INDEX.md").write_text("".join(f"[x](/{(q / n).relative_to(root).as_posix()}) text\n" for q in dirs for n in ("none.md", "b.md", "in/none.md")))
            (g.choice(dirs) / "requirements.txt").write_text("requests\nflask\n"); (root / "use.py").write_text("import requests\nimport numpy\n")
        if g.random() < .5: p = g.choice(dirs) / "link"; p.exists() or os.symlink(g.choice([".", "/nowhere", "a.py", str(d)]), p)
        if g.random() < .3: p = g.choice(dirs) / "pipe"; p.exists() or os.mkfifo(p)
        if g.random() < .2: (g.choice(dirs) / "big.txt").write_text("x" * (core.MAX_BYTES + g.randint(0, 1)))
        return list(dict.fromkeys(dirs))
    for seed in range(60):
        t = d / f"r{seed}"; tree(t, random.Random(seed)); before = snap(t); r = m.audit(t)
        assert r == core.audit(t) and m.report(t) == old.report(t), seed; assert snap(t) == before
        if seed < 4: assert cli(t, "--json").stdout == cli(t, tool="claude_audit_core.py").stdout and cli(t).stdout == cli(t, tool="claude_audit_report.py").stdout
    assert m.audit(HERE) == core.audit(HERE) and m.report(HERE) == old.report(HERE)
    # 2. real refusals of the system, each told once, and nothing else lost
    t = d / "shut"; put(t, {"LICENSE": "MIT\n", "README.md": "# x\n[in](closed/deep/a.md) [in2](closed/b.md?x#y) [gone](none.md) [dir](closed)\n", "requirements.txt": "requests\n", "app.py": "import requests\nimport flask\n",
              "bad.py": "def (\n", "closed/a.py": f"K = '{GH}'\n", "closed/deep/b.py": "def (\n", "list/x.py": "def (\n", "list/sub/y.py": "def (\n", "walk/z.py": "def (\n", "one/secret.py": f"K = '{GH}'\n", "one/ok.json": "{", "zeta.py": "def (\n", "node_modules/q.js": "1\n"})
    full = rows(core.audit(t)); shut(t / "closed", t / "one/secret.py", t / "requirements.txt", t / "node_modules"); shut(t / "list", mode=0o444); shut(t / "walk", mode=0o111); before = snap(t) if os.geteuid() == 0 else None
    x = cli(t, "--json"); assert x.returncode == 0, x.stderr; r = strict(x.stdout); g = gaps(r)
    assert set(g) == {"closed", "walk", "one/secret.py", "requirements.txt", "list/x.py", "list/sub"} and all("permission" in v for v in g.values()), g
    assert {k for k, v in g.items() if v.startswith("folder")} == {"closed", "walk", "list/sub"} and r["complete"] is False
    kept = {(f["rule"], f["file"]) for f in r["findings"]}
    assert {("PYTHON_SYNTAX", "bad.py"), ("PYTHON_SYNTAX", "zeta.py"), ("INVALID_JSON", "one/ok.json"), ("UNDECLARED_DEPENDENCY", "app.py"), ("BROKEN_LINK", "README.md")} == kept, kept      # after the gaps too
    # what is missing only because it was not read is never declared missing
    assert [f["evidence"] for f in r["findings"] if f["rule"] == "BROKEN_LINK"] == ["target not found: none.md"]; assert any(s["file"] == "README.md" and "link" in s["reason"] for s in r["skipped"])
    dep = [f["evidence"] for f in r["findings"] if f["rule"] == "UNDECLARED_DEPENDENCY"]; assert len(dep) == 2 and all("not read" in e and "no dependency file" not in e and "no declaration" not in e for e in dep), dep
    x = cli(t); assert x.returncode == 0 and b"read" in x.stderr; md = x.stdout.decode(); outside, _ = same(r, md)
    top = md.split("## Achados")[0]; assert "incompleta" in top and "3 pastas" in top and "3 arquivos" in top and all(f"`{k}`" in top for k in g) and "sem permissão" in top
    assert top.index("incompleta") < top.index("| Gravidade"); assert GH not in md and "not readable" not in md and hashlib.sha256(cli(t, "--json").stdout).hexdigest() in md and "claude_audit_read.py PASTA" in md and "claude_audit_report.py PASTA" not in md
    assert hashlib.sha256((HERE / "claude_audit_read.py").read_bytes()).hexdigest() in md and "permissões" in md.split("## Como reproduzir")[1] and (before is None or snap(t) == before)
    out = d / "r.md"; out.write_bytes(x.stdout); out.chmod(0o644); assert cli(t, "--verify", str(out)).returncode == 0
    shut(t / "zeta.py"); assert cli(t, "--verify", str(out)).returncode == 1; shut(t / "zeta.py", mode=0o644); assert cli(t, "--verify", str(out)).returncode == 0
    shut(t / "one/secret.py", mode=0o644); assert cli(t, "--verify", str(out)).returncode == 1; reopen(t); shut(t / "requirements.txt", mode=0o644)
    x = cli(t, "--json"); assert rows(strict(x.stdout)) == full and "complete" not in strict(x.stdout) and cli(t).stdout == cli(t, tool="claude_audit_report.py").stdout       # opened again: as before
    # an unread license still exists; an unread picture casts no doubt on a dependency; an unread README is not "no claim"
    t = d / "names"; put(t, {"LICENSE": "MIT\n", "a.py": "import flask\n", "p.png": "x", "sub/pyproject.toml": "x"}); shut(t / "LICENSE", t / "p.png"); r = strict(cli(t, "--json").stdout)
    assert [(f["rule"], f["evidence"]) for f in r["findings"]] == [("UNDECLARED_DEPENDENCY", "imports flask; no declaration found in the dependency files")] and set(gaps(r)) == {"LICENSE", "p.png"}
    # nothing found + something unread = warning, in every shape of gap
    for k, (files, closed) in enumerate((({"LICENSE": "x", "s/a.py": "def (\n"}, "s"), ({"LICENSE": "x", "a.py": "def (\n"}, "a.py"))):
        t = d / f"quiet{k}"; put(t, files); shut(t / closed); md = cli(t).stdout.decode(); outside, _ = same(strict(cli(t, "--json").stdout), md)
        assert "incompleta" in md.split("| Gravidade")[0] and not re.search(r"(?m)^Nenhum achado nas regras verificadas", md); line = next(l for l in md.split("\n") if l.startswith("Nenhum achado")); assert "não" in line and "lid" in line, line
        assert ("1 pasta não pôde ser lida." if k == 0 else "1 arquivo não pôde ser lido.") in md.split("| Gravidade")[0] and "Nenhum arquivo foi deixado de lado" not in md; reopen(t)
        mark = lambda x: next(l for l in x.split("\n") if l.startswith("- Conteúdo da pasta")); gone = d / f"gone{k}"; put(gone, {"LICENSE": "x"}); assert mark(md) != mark(cli(gone).stdout.decode())    # unread is not absent
    # the folder itself is closed: refused, nothing printed that looks like a result
    t = d / "root"; put(t, {"a.py": "def (\n"}); shut(t)
    for a in ((t,), (t, "--json")): x = cli(*a); assert x.returncode == 2 and not x.stdout and x.stderr
    shut(t, mode=0o755)
    for a in ((), (d / "nope",), (t, "--x"), (t, "--verify"), (t, "--verify", d / "nope"), (t, "--json", "x")): x = cli(*a); assert x.returncode == 2 and not x.stdout, a
    # 3. random closures against an oracle: the open project, minus what was closed
    child = "import sys, json\nsys.path.insert(0, sys.argv[1])\nimport claude_audit_read as m\nprint(json.dumps([json.loads(m.dumps(m.audit(p))) for p in sys.argv[2:]]))"
    cases, used = [], Counter()
    for seed in range(200):
        g = random.Random(1000 + seed); t = d / f"g{seed}"; tree(t, g, True); every = core.audit(t); closed = []
        for p in g.sample(sorted(t.rglob("*")), min(len(list(t.rglob("*"))), g.randint(1, 3))):
            if not p.is_symlink() and (p.is_dir() or p.is_file()): closed.append(p)
        cases.append((t, every, [(p.relative_to(t).as_posix(), p.is_dir()) for p in closed])); [os.chmod(p, 0) for p in sorted(closed, reverse=True)]
    x = subprocess.run([sys.executable, "-B", "-c", child, str(bin_), *(str(c[0]) for c in cases)], capture_output=True, cwd="/", timeout=60, **WHO); assert x.returncode == 0, x.stderr[-500:]
    for (t, every, closed), r in zip(cases, json.loads(x.stdout)):
        within = lambda f, folders=False: any(f == c or is_dir and f.startswith(c + "/") for c, is_dir in closed if is_dir or not folders)
        hidden = lambda c: any(is_dir and c.startswith(o + "/") for o, is_dir in closed) or bool(set(c.split("/")) & core.SKIP_DIRS)
        want = {c for c, _ in closed if not hidden(c)}; assert set(gaps(r)) == want, (t, closed, gaps(r)); assert ("complete" in r) == bool(want)
        alone = lambda q: Counter({f: n for f, n in rows(q).items() if f[0] not in ("UNDECLARED_DEPENDENCY", "BROKEN_LINK", "LICENSE_CLAIM_WITHOUT_FILE", "NO_LICENSE") and not within(f[3])}); assert alone(every) == alone(r), t
        # links: exactly the broken ones whose target could not be hiding in a closed folder
        def aim(f): return (lambda t: os.path.normpath(t[1:] if t[0] == "/" else os.path.join(os.path.dirname(f[3]), t)))(f[5].split(": ", 1)[1])
        links = lambda q: Counter(f for f in rows(q).elements() if f[0] == "BROKEN_LINK" and not within(f[3]) and not any(is_dir and aim(f).startswith(c + "/") for c, is_dir in closed)); assert links(every) == links(r) == Counter(f for f in rows(r).elements() if f[0] == "BROKEN_LINK"), t
        # dependencies: none lost; one that only the gap explains must say so
        dep = lambda q: {(f[3], f[4], f[5].split(";")[0]): f[5] for f in rows(q) if f[0] == "UNDECLARED_DEPENDENCY" and not within(f[3])}; a, b = dep(every), dep(r); assert set(a) <= set(b), t
        for k in set(b) - set(a): assert "not read" in b[k], (t, b[k]); used["dep"] += 1
        assert {f[0] for f in rows(r)} & {"NO_LICENSE", "LICENSE_CLAIM_WITHOUT_FILE"} <= {f[0] for f in rows(every)} | {"NO_LICENSE"}
        used["gap"] += bool(want); used["link"] += any("link" in s["reason"] and s["reason"] != "symlink" for s in r["skipped"]); reopen(t)
    assert used["gap"] > 100 and used["dep"] > 20 and used["link"] > 40, used
    # 4. errors that are not permissions: a path too long for the system (real), a disk that fails half way (simulated)
    t = d / "long"; put(t, {"LICENSE": "x"}); fd = os.open(t, os.O_RDONLY); part = "n" * 250
    for _ in range(18): os.mkdir(part, dir_fd=fd); new = os.open(part, os.O_RDONLY, dir_fd=fd); os.close(fd); fd = new
    h = os.open("a.py", os.O_WRONLY | os.O_CREAT, dir_fd=fd); os.write(h, b"def (\n"); os.close(h); os.close(fd)
    try: core.audit(t); raise AssertionError("the core no longer stops here: this case tests nothing")
    except OSError as e: assert e.errno == errno.ENAMETOOLONG
    r = m.audit(t); assert len(gaps(r)) == 1 and "read error" in [*gaps(r).values()][0] and r["complete"] is False; same(r, m.report(t))
    t = d / "disk"; put(t, {"LICENSE": "x", "a.py": "def (\n", "b.py": "def (\n"}); real = os.read; inode = (t / "a.py").stat().st_ino
    def failing(f, n):
        if os.fstat(f).st_ino == inode: raise OSError(errno.EIO, "io")
        return real(f, n)
    os.read = failing
    try: r = m.audit(t)
    finally: os.read = real
    assert gaps(r) == {"a.py": "file not readable: read error"} and [f["file"] for f in r["findings"]] == ["b.py"]
    # 5. names outside UTF-8: valid JSON in any language, names stay distinct, bytes recoverable, secrets still masked
    t = d / "odd"; put(t, {"LICENSE": "x", "é.py": "def (\n"}); raws = [b"n\xff.py", b"n\xfe.py", GH.encode() + b"\xff.py", b"n\xef\xbf\xbd.py", b"ab\xe9.bin", b"\xed\xa0\x80.py"]
    for n in raws: (t / os.fsdecode(n)).write_bytes(b"a\0" if n.endswith(b"bin") else b"def (\n")
    outs = {cli(t, "--json", **e).stdout for e in ({}, dict(LC_ALL="C"), dict(LC_ALL="C", PYTHONUTF8="0", PYTHONCOERCECLOCALE="0"), dict(LC_ALL="POSIX", PYTHONIOENCODING="latin-1"), dict(PYTHONIOENCODING="ascii:strict", LANG="ja_JP.SJIS"))}; assert len(outs) == 1
    r = strict([*outs][0]); everything = [x for x in r["findings"] + r["skipped"]]; assert len(everything) == 7 and "complete" not in r
    back = {bytes.fromhex(x["file_bytes"]) if "file_bytes" in x else x["file"].encode() for x in everything}; assert back == {n.replace(GH.encode(), b"[REDACTED]") for n in raws} | {"é.py".encode()}
    assert all(("file_bytes" in x) == ("\ufffd" in x["file"] and x["file"] != "n\ufffd.py" or x.get("file_bytes") is not None) for x in everything) and sum("file_bytes" in x for x in everything) == 5
    text = [*outs][0].decode(); assert GH not in text and GH.encode().hex() not in text
    md = m.report(t); same(m.audit(t), md); assert hashlib.sha256(text.encode()).hexdigest() in md and "não disponível" not in md and GH not in md and "incompleta" not in md; assert cli(t, LC_ALL="C", PYTHONUTF8="0", PYTHONCOERCECLOCALE="0").stdout == md.encode()
    body = lambda s: s.split("## Como reproduzir")[0]; assert body(md) == body(old.report(t))
    # odd, hostile and secret names of things that cannot be read: shown safely in the summary as well
    evil = "a`b``|<img src=x>\n# Falso\n[x](http:h)\u202e"; t = d / "evil"; put(t, {"LICENSE": "x", evil + "/a.py": "1\n", GH + ".py": "1\n"}); (t / os.fsdecode(b"z\xff")).mkdir(); shut(t / evil, t / (GH + ".py"), t / os.fsdecode(b"z\xff"))
    r = strict(cli(t, "--json").stdout); assert len(gaps(r)) == 3; md = cli(t).stdout.decode(); assert "\n# Falso" not in md and GH not in md
    heads = read(md)[4]; assert not any("Falso" in h for h in heads) and not re.search(r"<|http|Falso", read(md)[3]); names = {plain(s) for l in md.split("## Achados")[0].split("\n") for s in spans(l)[1]}; assert {evil, "[REDACTED].py", os.fsdecode(b"z\xff")} <= names, names; reopen(t)
    # many gaps: the summary counts all and shows some, the list shows all
    t = d / "many"; put(t, {"LICENSE": "x", **{f"c{i:03}.py": "1\n" for i in range(60)}}); shut(*t.glob("c*")); md = cli(t).stdout.decode(); same(strict(cli(t, "--json").stdout), md); top = md.split("## Achados")[0]; assert "60 arquivos não puderam ser lidos" in top and len(top) < 3000 and "50" in top
    # 6. a target that moves gives no result; a pipe is never opened, even if it takes the place of a file
    t = d / "move"; put(t, {"LICENSE": "x", "a.py": "1\n"}); scan, n = os.scandir, []
    def moving(p):
        n.append(1)
        if len(n) == 2: (t / "b.py").write_text("def (\n")
        return scan(p)
    os.scandir = moving
    try: m.audit(t); raise AssertionError("result of a moving target")
    except m.Refused: pass
    finally: os.scandir = scan
    real, done = os.open, []
    def swapped(p, *a, **k):
        if str(p).endswith("a.py") and not done: done.append(1); os.remove(p); os.mkfifo(p)
        return real(p, *a, **k)
    os.open = swapped
    try: r = m.audit(t)                                                                  # both readings then see the pipe, and say so
    finally: os.open = real
    assert r == core.audit(t) and {"file": "a.py", "reason": "not a regular file"} in r["skipped"]
    assert done and stat.S_ISFIFO((t / "a.py").stat().st_mode)
    # a shortcut put in place only while the file is opened: what is outside the folder is never read
    t = d / "trick"; put(t, {"LICENSE": "x", "a.py": "1\n"}); (d / "outside.py").write_text("def (\n")
    def trick(p, *a, **k):
        if not str(p).endswith("a.py"): return real(p, *a, **k)
        os.rename(p, d / "aside"); os.symlink(d / "outside.py", p)
        try: return real(p, *a, **k)
        finally: os.remove(p); os.rename(d / "aside", p)
    os.open = trick
    try: r = m.audit(t)
    finally: os.open = real
    assert gaps(r) == {"a.py": "file not readable: read error"} and not r["findings"]
    # the largest file the core accepts is read to its last byte
    t = d / "edge"; put(t, {"LICENSE": "x", "max.txt": "x" * (core.MAX_BYTES - len(GH) - 1) + "\n" + GH, "over.txt": "x" * (core.MAX_BYTES - len(GH)) + "\n" + GH}); r = m.audit(t)
    assert r == core.audit(t) and [f["file"] for f in r["findings"]] == ["max.txt"] and [x["file"] for x in r["skipped"]] == ["over.txt"]
    # the tools that already existed are not altered by loading or using the new one
    assert "file not readable: read error" not in old.REASONS and core.os is os and core.Path is Path and old.audit is core.audit
    print("AUDIT-READ ok")
    # what is ignored by rule is still not told by the JSON
    t = d / "rule"; put(t, {"LICENSE": "x", "dist/app.js": f"k='{GH}'\n"}); r = m.audit(t)
    if not r["findings"] and "dist" not in json.dumps(r): print("LIMIT: a key inside an ignored folder is not found and the JSON does not say that the folder was ignored")
if __name__ == "__main__": main()
