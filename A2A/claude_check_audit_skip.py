"""Check AUDIT-SKIP: every folder ignored by rule is named in the JSON; keys are searched in dist, build and vendor, inside
limits that are announced when they cut; no other rule speaks about third-party code; without ignored folders every byte is
as before. Permissions are real: when this runs as root, the tool is run as an unprivileged user. All keys are synthetic."""
import contextlib, hashlib, json, os, random, re, shutil, signal, subprocess, sys, tempfile, time
from collections import Counter
from pathlib import Path
import claude_audit_core as core
import claude_audit_read as old
import claude_audit_skip as m
from claude_check_audit_read import GH, WHO, rows, snap, strict
from claude_check_audit_report import plain, put, read, same, spans
HERE = Path(__file__).resolve().parent
TOOLS = ("claude_audit_core.py", "claude_audit_report.py", "claude_audit_read.py", "claude_audit_skip.py")
AWS = "AK" + "IA" + "Q7ZP2M4XK9TR5WLB"; SAMPLE = "AK" + "IA" + "IOSFODNN7" + "EXAMPLE"; PEM = "-----BEGIN " + "RSA PRIVATE KEY-----"
SEARCHED = {"dist", "build", "vendor"}; CLOSED = core.SKIP_DIRS - SEARCHED
def named(r): return {x["file"]: x for x in r.get("ignored", [])}
def cuts(r): return Counter(s["file"] for s in r["skipped"] if "limit" in s["reason"] or "larger than" in s["reason"] and "keys" in s["reason"])
@contextlib.contextmanager
def limits(**k):
    before = {n: getattr(m, n) for n in k}; [setattr(m, n, v) for n, v in k.items()]
    try: yield
    finally: [setattr(m, n, v) for n, v in before.items()]

def expected_names(t):
    """Topmost ignored folders, and the never searched ones inside a searched one. Written again, by recursion."""
    out = set()
    def go(p, inside):
        for q in p.iterdir():
            if q.is_symlink() or not q.is_dir(): continue
            if q.name in CLOSED: out.add(q.relative_to(t).as_posix())
            else:
                if q.name in SEARCHED and not inside: out.add(q.relative_to(t).as_posix())
                go(q, inside or q.name in SEARCHED)
    go(t, False); return out

def by_core(t, scratch):
    """Oracle for the keys: each file of a searched folder goes alone, with a neutral name, through AUDIT-CORE."""
    out, n = Counter(), Counter()
    for p in t.rglob("*"):
        parts = p.relative_to(t).parts
        first = next((i for i, x in enumerate(parts[:-1]) if x in core.SKIP_DIRS), None)
        if first is None or set(parts[:-1]) & CLOSED or p.is_symlink() or not p.is_file() or any(q.is_symlink() for q in p.parents if t in q.parents): continue
        top = "/".join(parts[:first + 1]); raw = p.read_bytes()
        if b"\0" in raw: n[top, "binary"] += 1; continue
        n[top, "files"] += 1; (scratch / "x.txt").write_bytes(raw)
        for f in core.audit(scratch)["findings"]:
            if f["rule"] == "SECRET": out[("SECRET", "HIGH", "INFERRED", p.relative_to(t).as_posix(), f["line"], f["evidence"])] += 1
    return out, n

def main():
  with tempfile.TemporaryDirectory() as d:
    os.chmod(d, 0o755); d = Path(d); bin_ = d / "bin"; bin_.mkdir(); scratch = d / "scratch"; scratch.mkdir()
    for t in TOOLS: shutil.copy(HERE / t, bin_); os.chmod(bin_ / t, 0o644)
    os.chmod(bin_, 0o755)
    def cli(*a, tool="claude_audit_skip.py", **env):
        x = subprocess.run([sys.executable, "-B", str(bin_ / tool), *map(str, a)], cwd="/", capture_output=True, timeout=60, env=dict(os.environ, **env), **WHO)
        assert b"Traceback" not in x.stderr, x.stderr.decode(errors="replace")[-600:]; return x
    # 1. random projects: same bytes when nothing is ignored; otherwise AUDIT-READ plus the keys the oracle finds
    def tree(root, g, folders):
        bodies = ["x = 1\n", "def (\n", "import requests\n", f"K = '{GH}'\n", f"\n\nk={AWS};\n{GH}\n", f"{PEM}\nMIIE\n", f"a\n{GH}\n\nb {GH}\n{GH} {AWS}\n\n{AWS}\n", PEM + " only the header\n", f"a {SAMPLE}\n", '{"a": 1, "a": 2}', "a\0" + GH, "[z](none.md)\n", "MIT License\n", "requests\n", "<" * 7 + " A\n" + ">" * 7 + " B\n", "\ufeff" + GH, ""]
        root.mkdir(); dirs = [root]
        for _ in range(g.randint(2, 9)): p = g.choice(dirs) / g.choice(folders); p.mkdir(exist_ok=True); dirs.append(p)
        for _ in range(g.randint(3, 18)):
            p = g.choice(dirs) / g.choice(["a.py", "b.py", "a.json", "README.md", "LICENSE", "requirements.txt", ".env", "x.bin", "app.js", "pyproject.toml"]); p.exists() or p.write_text(g.choice(bodies), encoding="utf-8")
        if g.random() < .4: p = g.choice(dirs) / g.choice(["link", "dist"]); p.exists() or os.symlink(g.choice([".", "/nowhere", str(bin_)]), p)
        if g.random() < .3: p = g.choice(dirs) / "pipe"; p.exists() or os.mkfifo(p)
    for seed in range(40):
        t = d / f"p{seed}"; tree(t, random.Random(seed), ["a", "b", "distx", "Build"]); r = m.audit(t)
        if expected_names(t): raise AssertionError("bad case")
        assert m.dumps(r) == old.dumps(old.audit(t)) and m.report(t) == old.report(t) and "ignored" not in r, seed
        if seed < 3: assert cli(t).stdout == cli(t, tool=TOOLS[2]).stdout and cli(t, "--json").stdout == cli(t, "--json", tool=TOOLS[2]).stdout
    used = Counter()
    for seed in range(200):
        t = d / f"q{seed}"; tree(t, random.Random(500 + seed), ["a", "b", "dist", "build", "vendor", "node_modules", ".git", "venv"]); before = snap(t); r = m.audit(t); base = old.audit(t); want, n = by_core(t, scratch)
        assert set(named(r)) == expected_names(t) and len(named(r)) == len(r.get("ignored", [])), (t, named(r), expected_names(t))
        assert rows(r) == rows(base) + want, (t, rows(r) - rows(base) - want, rows(base) + want - rows(r)); assert r["skipped"] == base["skipped"] and "complete" not in r and r["files_read"] == base["files_read"]
        key = lambda f: ({"HIGH": 0, "MEDIUM": 1, "LOW": 2}[f["severity"]], f["file"], f["line"], f["rule"], f["evidence"]); assert r["findings"] == sorted(r["findings"], key=key)
        for f, x in named(r).items():
            if f.split("/")[-1] in CLOSED: assert x == {"file": f, "secrets": "not searched"}, x
            else: assert x["secrets"] == "searched" and x["files_searched"] == n[f, "files"] and x["not_searched"].get("binary", 0) == n[f, "binary"], (t, x, n)
        assert snap(t) == before; md = m.report(t); same(r, md); strict(m.dumps(r)); used["keys"] += bool(want); used["names"] += bool(named(r)); used["inner"] += any("/node_modules" in x and set(x.split("/")[:-1]) & SEARCHED for x in named(r))
        assert [x["file"] for x in r.get("ignored", [])] == sorted(named(r)) and "com tudo o que contêm" not in md
        if r.get("ignored"): part = md.split("## Pastas ignoradas por regra")[1].split("\n## ")[0]; assert {plain(s) for l in part.split("\n") for s in spans(l)[1]} == set(named(r))
    assert used["keys"] > 60 and used["names"] > 120 and used["inner"] > 5, used
    # 2. bait for every rule inside third-party folders: only the keys are reported, and nothing there changes the rest
    bait = {"bad.py": "def (\nimport nowhere\n", "imp.py": "import nowhere\n", "a.json": '{"a": }', "b.json": '{"a":1,"a":2}', ".env": "T=1\n", "README.md": "MIT License\n[x](none.md)\n", "m.txt": "<" * 7 + " A\n" + ">" * 7 + " B\n", "requirements.txt": "flask\n", "flask.py": "", "LICENSE": "x\n", "k.js": f"1\nvar k='{GH}'\n"}
    t = d / "bait"; put(t, {"app.py": "import flask\n", "README.md": "[v](dist/none.js)\n", "dist": "", **{f"{p}/{n}": x for p in ("build", "pkg/dist", "vendor/lib/dist", "node_modules/z", ".git", "vendor/lib/.venv") for n, x in bait.items()}}); r = m.audit(t)
    assert {(f["rule"], f["file"], f["line"]) for f in r["findings"]} == {("SECRET", "build/k.js", 2), ("SECRET", "pkg/dist/k.js", 2), ("SECRET", "vendor/lib/dist/k.js", 2), ("UNDECLARED_DEPENDENCY", "app.py", 1), ("NO_LICENSE", ".", 0)}, r["findings"]
    assert set(named(r)) == {"build", "pkg/dist", "vendor", "node_modules", ".git", "vendor/lib/.venv"} and GH not in json.dumps(r) and GH not in m.report(t)
    # 3. bundles: one long line, larger than what the core accepts; a sample or a bare header never hides a real key
    t = d / "bundle"; put(t, {"LICENSE": "x", "dist/a.js": "x=1;" * 800_000 + GH, "dist/b.js": f"a='{SAMPLE}';b='{AWS}';c='{AWS}'", "dist/c.js": f"p=/{PEM}/;k='{PEM}\\nMIIE'", "dist/d.js": f"p=/{PEM}/;s='{SAMPLE}'"}); r = m.audit(t)
    assert [(f["file"], f["line"]) for f in r["findings"]] == [("dist/a.js", 1), ("dist/b.js", 1), ("dist/c.js", 1)] and "complete" not in r, r
    assert "2 matches" in r["findings"][1]["evidence"] and "matches" not in r["findings"][0]["evidence"] + r["findings"][2]["evidence"]
    t = d / "slow"; put(t, {"LICENSE": "x", "dist/h.js": PEM * 100_000, "dist/i.js": (PEM + "MIIE") * 60_000, "dist/j.js": "xoxb-a " * 400_000, "dist/k.js": (PEM + " " * 9) * 60_000, "dist/l.js": PEM * 40_000 + "\n" + "-" * 12_000_000}); start = time.time(); r = m.audit(t); assert time.time() - start < 20 and [f["file"] for f in r["findings"]] == ["dist/i.js"]
    # 4. limits: exact at the border, told in the JSON, in the report and on stderr; one folder does not use up the room of the next
    def told(t, want):
        r = m.audit(t); assert cuts(r) == Counter(want), (cuts(r), want); assert ("complete" in r) == bool(want) and (not want or r["complete"] is False)
        md = m.report(t); same(r, md); top = md.split("| Gravidade")[0]; assert ("**Auditoria incompleta:**" in top) == bool(want) and all(f"`{w}`" in top for w in want) and "larger" not in md and "limit " not in md
        if want: assert not re.search(r"(?m)^Nenhum achado nas regras verificadas", md)
        return r
    t = d / "size"; put(t, {"LICENSE": "x", "dist/max.txt": "x" * (999 - len(GH)) + "\n" + GH, "dist/over.txt": "x" * (1000 - len(GH)) + "\n" + GH, "dist/z.txt": GH})
    with limits(MAX_FILE=1000): r = told(t, ["dist/over.txt"]); assert [f["file"] for f in r["findings"]] == ["dist/max.txt", "dist/z.txt"] and named(r)["dist"]["files_searched"] == 2
    t = d / "room"; put(t, {"LICENSE": "x", **{f"{p}/{n}.txt": "k\n" + GH for p in ("build", "dist") for n in "abcd"}}); one = len(GH) + 2
    def files(r): return [f["file"] for f in r["findings"]]
    for k, want, count in ((dict(MAX_ENTRIES=4), [], 8), (dict(MAX_ENTRIES=3), ["build", "dist"], 6), (dict(MAX_BYTES=4 * one), [], 8), (dict(MAX_BYTES=4 * one - 1), ["build", "dist"], 6), (dict(ALL_ENTRIES=8), [], 8), (dict(ALL_ENTRIES=7), ["dist"], 7),
                           (dict(ALL_ENTRIES=4), ["dist"], 4), (dict(ALL_BYTES=8 * one), [], 8), (dict(ALL_BYTES=8 * one - 1), ["dist"], 7), (dict(ALL_BYTES=one, MAX_BYTES=one), ["build", "dist"], 1), (dict(MAX_ENTRIES=0), ["build", "dist"], 0), (dict(MAX_ENTRIES=3, ALL_ENTRIES=4), ["build", "dist"], 4)):
        with limits(**k): r = told(t, want); assert len(files(r)) == count and files(r) == sorted(files(r)) and sum(x["files_searched"] for x in named(r).values()) == count, (k, files(r))
    (t / "src").mkdir(); (t / "dist/a.txt").unlink(); shutil.rmtree(t / "build"); (t / "build").mkdir()
    with limits(ALL_ENTRIES=0): told(t, ["dist"])                                       # an empty folder is complete, even with no room left
    t = d / "deep"; put(t, {"LICENSE": "x", **{f"dist/{i}/{j}/e": "" for i in range(5) for j in range(5)}})
    with limits(MAX_ENTRIES=55): told(t, [])
    with limits(MAX_ENTRIES=54): told(t, ["dist"])                                      # folders use the room too: nothing unbounded
    t = d / "order"; put(t, {"LICENSE": "x", **{f"{p}/{n}/k.txt": GH for p in ("dist", "vendor") for n in "abc"}}); scan = os.scandir
    class Backwards:
        def __init__(self, p): self.p = p
        def __enter__(self):
            with scan(self.p) as it: return iter(sorted(it, key=lambda e: e.name, reverse=True))
        def __exit__(self, *x): pass
    for k, why, first in ((dict(MAX_ENTRIES=5), {m.FULL}, ["dist/a/k.txt", "dist/b/k.txt", "vendor/a/k.txt", "vendor/b/k.txt"]), (dict(MAX_ENTRIES=6, ALL_ENTRIES=5), {m.SPENT}, ["dist/a/k.txt", "dist/b/k.txt"]), (dict(MAX_BYTES=len(GH), ALL_BYTES=len(GH)), {m.FULL, m.SPENT}, ["dist/a/k.txt"])):
        with limits(**k):
            r = m.audit(t); assert files(r) == first and {s["reason"] for s in r["skipped"]} == why, (k, r); md = m.report(t); os.scandir = Backwards
            try: assert m.audit(t) == r and m.report(t) == md                            # the order of the disk does not matter
            finally: os.scandir = scan
    (t / "dist/a/k.txt").unlink()
    with limits(MAX_ENTRIES=6, MAX_BYTES=2 * len(GH), ALL_BYTES=3 * len(GH)): assert {s["file"]: s["reason"] for s in m.audit(t)["skipped"]} == {"vendor": m.SPENT}, m.audit(t)["skipped"]
    mark = lambda x: next(l for l in m.report(x).split("\n") if l.startswith("- Conteúdo da pasta"))
    t = d / "huge"; put(t, {"LICENSE": "x"}); (t / "dist").mkdir(); big = t / "dist" / (GH + ".js"); big.touch(); os.truncate(big, 1 << 40); got, real = [], os.read
    def counted(f, n): x = real(f, n); got.append(len(x)); return x
    os.read = counted
    try: r = told(t, ["dist/[REDACTED].js"])
    finally: os.read = real
    assert sum(got) < 1000 and GH not in json.dumps(r) + m.report(t); a = mark(t); os.truncate(big, 1 << 39); b = mark(t); big.unlink(); assert len({a, b, mark(t)}) == 3     # never read, still noticed
    (t / "dist/node_modules").mkdir(); c = mark(t); (t / "dist/node_modules").rmdir(); assert c != mark(t)
    t = d / "quiet"; put(t, {"LICENSE": "x", "dist/a.txt": "1\n"}); big = t / "dist/b.js"; big.touch(); os.truncate(big, m.MAX_FILE + 1); os.chmod(big, 0o644)
    x = cli(t); md = x.stdout.decode(); assert x.returncode == 0 and b"WARNING" in x.stderr and "Auditoria incompleta" in md; line = next(l for l in md.split("\n") if l.startswith("Nenhum achado")); assert "incompleto" in line and "limite" in line, line
    assert strict(cli(t, "--json").stdout)["complete"] is False and m.MAX_FILE > core.MAX_BYTES and m.MAX_BYTES <= m.ALL_BYTES and m.MAX_ENTRIES <= m.ALL_ENTRIES
    # 5. real refusals of the system inside a searched folder; a closed node_modules is only named
    t = d / "shut"; put(t, {"LICENSE": "x", "app.py": "import flask\n", "README.md": "[a](dist/closed/a.md) [b](none.md)\n", "dist/a.js": GH, "dist/b.js": GH, "dist/closed/requirements.txt": "flask\n", "vendor/a.js": GH, "node_modules/a.js": GH}); shut = [t / "dist/a.js", t / "dist/closed", t / "vendor", t / "node_modules"]; [os.chmod(p, 0) for p in shut]
    r = strict(cli(t, "--json").stdout); gaps = {s["file"]: s["reason"] for s in r["skipped"]}
    assert gaps == {"dist/a.js": "file not readable: permission denied", "dist/closed": "folder not readable: permission denied", "vendor": "folder not readable: permission denied"} and r["complete"] is False, gaps
    assert {(f["rule"], f["evidence"]) for f in r["findings"] if f["rule"] != "SECRET"} == {("UNDECLARED_DEPENDENCY", "imports flask; the project has no dependency file"), ("BROKEN_LINK", "target not found: none.md")} and [f["file"] for f in r["findings"] if f["rule"] == "SECRET"] == ["dist/b.js"]
    x = cli(t); md = x.stdout.decode(); same(r, md); top = md.split("| Gravidade")[0]; assert "2 pastas e 1 arquivo" in top and b"WARNING" in x.stderr and "sem permissão" in top; out = d / "s.md"; out.write_bytes(x.stdout); os.chmod(out, 0o644); assert cli(t, "--verify", out).returncode == 0
    with contextlib.suppress(FileNotFoundError): [os.chmod(p, 0o755) for p in shut]
    assert cli(t, "--verify", out).returncode == 1
    # a closed folder outside, a closed file inside and a limit, together: every one is told
    t = d / "all"; put(t, {"LICENSE": "x", "s/a.py": "1\n", "dist/a.js": "1", "vendor/b.js": "1"}); big = t / "vendor/c.js"; big.touch(); os.truncate(big, m.MAX_FILE + 1); os.chmod(t / "s", 0); os.chmod(t / "dist/a.js", 0)
    r = strict(cli(t, "--json").stdout); md = cli(t).stdout.decode(); same(r, md); assert {s["file"] for s in r["skipped"]} == {"s", "dist/a.js", "vendor/c.js"}; top = md.split("| Gravidade")[0]; assert all(f"`{x}`" in top for x in ("s", "dist/a.js", "vendor/c.js")) and top.count("**Auditoria incompleta:**") == 2; os.chmod(t / "s", 0o755)
    # 6. reproduction: the two commands of the report work, and a change is noticed where something was read
    t = d / "again"; put(t, {"LICENSE": "x", "dist/a.js": f"k='{GH}'\n", "node_modules/a.js": "1", "vendor/v.bin": "a\0b"}); x = cli(t); md = x.stdout.decode(); out = d / "a.md"; out.write_bytes(x.stdout); os.chmod(out, 0o644); told(t, [])
    assert hashlib.sha256(cli(t, "--json").stdout).hexdigest() in md and "claude_audit_skip.py PASTA --json | sha256sum" in md and "claude_audit_skip.py PASTA --verify" in md and not re.search(r"claude_audit_(core|read|report)\.py PASTA", md)
    for f in TOOLS: assert hashlib.sha256((HERE / f).read_bytes()).hexdigest() in md, f
    assert cli(t, "--verify", out).returncode == 0 and cli(t, LC_ALL="C", PYTHONUTF8="0", PYTHONCOERCECLOCALE="0").stdout == md.encode(); copy = d / "other"; shutil.copytree(t, copy); assert m.report(copy) == md
    for f, a, b, code in (("dist/a.js", f"k='{GH}'\n", f"k='{GH}' \n", 1), ("vendor/v.bin", "a\0b", "a\0c", 1), ("node_modules/a.js", "1", "2", 0)):
        (t / f).write_text(b); assert cli(t, "--verify", out).returncode == code, f; (t / f).write_text(a); assert cli(t, "--verify", out).returncode == 0
    (t / "dist/new").mkdir(); assert cli(t, "--verify", out).returncode == 1
    for a in ((), (d / "nope",), (t, "--x"), (t, "--verify"), (t, "--json", "x")): x = cli(*a); assert x.returncode == 2 and not x.stdout, a
    assert b"claude_audit_skip.py" in cli().stderr
    # 7. hostile, secret and non UTF-8 names, in the folder and in the file
    evil = "a`b``|<img src=x>\n# Falso\n[x](http:h)\u202e"; raw = os.fsdecode(b"z\xff"); t = d / "evil"; put(t, {"LICENSE": "x", f"{evil}/dist/k.js": GH, f"{GH}/vendor/k.js": "1", f"{GH}/node_modules/k.js": "1", f"dist/{evil}": GH, f"dist/{GH}.js": GH}); (t / raw / "build").mkdir(parents=True); (t / raw / "build" / raw).write_text(GH); (t / raw / "node_modules").mkdir()
    text = cli(t, "--json", LC_ALL="C", PYTHONUTF8="0", PYTHONCOERCECLOCALE="0").stdout; r = strict(text); assert GH.encode() not in text and GH.encode().hex().encode() not in text and len(r["findings"]) == 4
    assert {bytes.fromhex(x["file_bytes"]) for x in r["ignored"] + r["findings"] if "file_bytes" in x} == {b"z\xff/build", b"z\xff/node_modules", b"z\xff/build/z\xff"} and {"[REDACTED]/vendor", "[REDACTED]/node_modules", evil + "/dist", "dist"} <= set(named(r))
    md = m.report(t); same(m.audit(t), md); assert GH not in md and "\n# Falso" not in md and not re.search(r"<|http|Falso", read(md)[3]) and hashlib.sha256(text).hexdigest() in md
    # 8. nothing outside is read, nothing waits, a moving folder gives no result
    (d / "outside").mkdir(); (d / "outside/k.js").write_text(GH); t = d / "links"; put(t, {"LICENSE": "x", "dist/a.js": "1"}); os.symlink(d / "outside", t / "vendor"); os.symlink(d / "outside", t / "dist/in"); os.symlink(d / "outside/k.js", t / "dist/k.js"); os.mkfifo(t / "dist/pipe"); r = m.audit(t)
    assert not r["findings"] and named(r) == {"dist": {"file": "dist", "secrets": "searched", "files_searched": 1, "not_searched": {"symlink": 2, "not a regular file": 1}}} and [s["file"] for s in r["skipped"]] == ["vendor"]
    real, n = os.scandir, []
    def moving(p):
        if str(p).endswith("dist"):
            n.append(1)
            if len(n) == 2: (t / "dist/late.js").write_text(GH)
        return real(p)
    os.scandir = moving
    try: m.audit(t); raise AssertionError("result of a moving target")
    except old.Refused: pass
    finally: os.scandir = real
    # a shortcut or a pipe that takes the place of a file while it is opened is never followed and never waited for
    for k, swap in enumerate((lambda p: os.symlink(d / "outside/k.js", p), os.mkfifo)):
        t = d / f"trick{k}"; put(t, {"LICENSE": "x", "dist/a.js": "1"}); real, alarm = os.open, signal.signal(signal.SIGALRM, signal.default_int_handler)
        def trick(p, *a, **kw):
            if not str(p).endswith("a.js"): return real(p, *a, **kw)
            os.rename(p, d / "aside"); swap(p)
            try: return real(p, *a, **kw)
            finally: os.remove(p); os.rename(d / "aside", p)
        os.open = trick; signal.alarm(20)
        try: r = m.audit(t)
        finally: os.open = real; signal.alarm(0); signal.signal(signal.SIGALRM, alarm)
        assert not r["findings"] and (r["skipped"] == [{"file": "dist/a.js", "reason": "file not readable: read error"}] if k == 0 else named(r)["dist"]["not_searched"] == {"not a regular file": 1}), r
        if k == 0:                                                                      # unread is not absent
            os.open = trick
            try: a = mark(t)
            finally: os.open = real
            (t / "dist/a.js").unlink(); assert a != mark(t)
    # 9. the tools that already existed are not altered by loading or using the new one
    assert old.examine.__module__ == "claude_audit_read" and old.core.os is not None and not any("keys" in x for x in old.paper.REASONS) and core.os is os and core.Path is Path; t = d / "bait"; assert "ignored" not in old.audit(t)
    # 10. the limit this check used to reproduce, now fixed in AUDIT-CORE: outside the ignored folders too, a sample does not hide a real key
    t = d / "line"; put(t, {"LICENSE": "x", "src/a.js": f"a='{SAMPLE}';b='{AWS}'", "dist/a.js": f"a='{SAMPLE}';b='{AWS}'"}); r = m.audit(t)
    assert [(f["rule"], f["file"], f["line"]) for f in r["findings"]] == [("SECRET", "dist/a.js", 1), ("SECRET", "src/a.js", 1)] and len({f["evidence"] for f in r["findings"]}) == 1, r["findings"]
    print("AUDIT-SKIP ok")
if __name__ == "__main__": main()
