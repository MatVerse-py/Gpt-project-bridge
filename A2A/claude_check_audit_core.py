"""Check AUDIT-CORE: every planted defect found at its line, nothing reported in a clean repo full of
decoys, secrets never printed, target never executed or changed. All keys are synthetic."""
import hashlib, json, os, random, tempfile, time
from pathlib import Path
from claude_audit_core import audit
GH = "gh" + "p_" + "aB3dE5fG7hJ9kL1mN3pQ5rS7tU9vW1xY3zA5"; AWS = "AK" + "IA" + "Q7ZP2M4XK9TR5WLB"; PEM = "-----BEGIN " + "RSA PRIVATE KEY-----"
def put(root, files):
    for n, t in files.items():
        p = root / n; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(t, encoding="utf-8")
def tree(root): return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*")) if p.is_file() and not p.is_symlink()}
with tempfile.TemporaryDirectory() as d:
    d = Path(d); bad, ok = d / "bad", d / "ok"; (d / "secret.py").write_text("def broken(:\n")
    put(bad, {
        "README.md": "# X\n\nSee [guide](docs/none.md).\n\nMIT License - see LICENSE file\n",
        "app/main.py": f"import os\nimport requests\nKEY = '{GH}'\nopen('{d}/PWNED','w')\n",
        "app/broken.py": "x = 1\ndef f(:\n", "conf/a.json": '{"a": 1,\n "b": }\n', "conf/dup.json": '{"on": false, "on": true}\n',
        "aws.txt": f"one\ntwo {AWS}\n", "k.pem": PEM + "\nAAAA\n", "k.py": "K = '" + PEM + "\\nMIIE'\n", "merge.py": "a = 1\n" + "<" * 7 + " HEAD\nb = 1\n" + "=" * 7 + "\nb = 2\n" + ">" * 7 + " x\n",
        ".env": "TOKEN=abc\n", "requirements.txt": "flask==3.0\n"})
    os.symlink(d / "secret.py", bad / "link.py")
    want = {("LICENSE_CLAIM_WITHOUT_FILE", "README.md", 5), ("BROKEN_LINK", "README.md", 3), ("SECRET", "app/main.py", 3), ("UNDECLARED_DEPENDENCY", "app/main.py", 2),
            ("PYTHON_SYNTAX", "app/broken.py", 2), ("INVALID_JSON", "conf/a.json", 2), ("DUPLICATE_JSON_KEY", "conf/dup.json", 1), ("SECRET", "aws.txt", 2),
            ("SECRET", "k.pem", 1), ("SECRET", "k.py", 1), ("MERGE_CONFLICT", "merge.py", 2), ("ENV_FILE", ".env", 1)}
    before = tree(bad); r = audit(bad); got = {(f["rule"], f["file"], f["line"]) for f in r["findings"]}
    assert got == want, (got - want, want - got)
    text = json.dumps(r); assert GH not in text and AWS not in text and all(f["evidence"] and f["class"] in ("COMPUTED", "INFERRED") for f in r["findings"])
    assert tree(bad) == before and not (d / "PWNED").exists() and json.dumps(audit(bad)) == text
    assert r["skipped"] == [{"file": "link.py", "reason": "symlink"}]
    put(ok, {
        "LICENSE": "MIT License\n", "README.md": "# Ok\nMIT License - see LICENSE file\n[a](docs/a%20b.md#top) [w](https://e.org/x) [m](mailto:a@e.org) [h](#x) ![i](<docs/a b.md>)\n```\n[code](nope.md)\n```\n`[inline](nope.md)`\n",
        "docs/a b.md": "ok\n", "Title.md": "Heading\n=======\n", ".env.example": "TOKEN=\n", "pyproject.toml": '[project]\nname = "ok"\ndependencies = ["PyYAML>=6", "scikit-learn"]\n',
        "pkg/__init__.py": "", "pkg/util.py": "import yaml, sklearn.svm, json\nfrom . import x\nfrom pkg import y\ntry:\n    import tomli\nexcept ImportError:\n    tomli = None\n",
        "scripts/run.py": "import helper\nS = 'ghp_short'\n", "scripts/helper.py": "AWS_DOC = 'AKIAIOSFODNN7" + "EXAMPLE'\n", "tsconfig.json": "{ // comment\n}\n", "policy.json": json.dumps({"patterns": [PEM, "x"]}, indent=1), "sub/requirements/base.txt": "pyTelegramBotAPI\n", "pkg/bot.py": "import telebot\n", "data.json": '[{"a": 1}, {"a": 2}]\n'})
    assert audit(ok)["findings"] == [], audit(ok)["findings"]
    empty = d / "e"; put(empty, {"a.py": "x = 1\n"}); assert [(f["rule"], f["line"]) for f in audit(empty)["findings"]] == [("NO_LICENSE", 0)]
# GPT red team (gpt_audit_core_review.py), and the same leak through every other field
with tempfile.TemporaryDirectory() as d:
    d = Path(d); T = "gh" + "p_" + "A1b2" * 9; W = "gh" + "p_" + "Zz9" * 12; V = "gh" + "p_" + "Kq7" * 12; LOGIN = "pass" + "word77"
    put(d, {"README.md": f"[a]({T}) [b]({'x' * 70}{T})\nMIT License {T} https://u:{LOGIN}@h.org\n", "dup.json": json.dumps({T: 0})[:-1] + "," + json.dumps({T: 1})[1:],
            f"docs/{W}.py": "def (\n", "imp.py": f"import {V}\nimport requests\nimport flask\nimport numpy\n", "bad.json": '{"description":"a // b","value":}', "c.json": '{"u": "http://x", /* ok */ "v": 1}',
            "requirements.txt": "# requests not installed\nflask==3  # not numpy\n", "pyproject.toml": '[project]\nname = "numpy-tools"\ndescription = "uses requests"\ndependencies = []\n'})
    os.symlink(d / "imp.py", d / W); r = audit(d); text = json.dumps(r, ensure_ascii=False)
    for secret in (T, W, V, T[:20], W[:20], V[:20], LOGIN): assert secret not in text, "leak"
    got = {(f["rule"], f["file"], f["line"]) for f in r["findings"]}
    assert ("INVALID_JSON", "bad.json", 1) in got and ("DUPLICATE_JSON_KEY", "dup.json", 1) in got and not any(f["file"] == "c.json" for f in r["findings"])
    assert {f["line"] for f in r["findings"] if f["rule"] == "UNDECLARED_DEPENDENCY"} == {1, 2, 4}
    assert any(s["file"] == "c.json" for s in r["skipped"])
# Found by AUDIT-SKIP: only the first match of each kind in a line was examined, so a sample or a bare header hid a real key after it
with tempfile.TemporaryDirectory() as d:
    d = Path(d); SAMPLE = "AK" + "IA" + "IOSFODNN7" + "EXAMPLE"; AWS2 = "AS" + "IA" + "B3CD4EF5GH6JK7LM"; GH2 = "gh" + "o_" + "Zx8" * 12; ec = "-----BEGIN " + "EC PRIVATE KEY-----"
    def secrets(text):
        (d / "x.txt").write_text(text, encoding="utf-8"); r = audit(d); assert not any(k in json.dumps(r) for k in (AWS, AWS2, GH, GH2)), "leak"
        return [(f["line"], f["evidence"]) for f in r["findings"] if f["rule"] == "SECRET"]
    def says(what, size, start, n=1): return f"{what} pattern, {size} characters, starts with {start}…" + (f"; {n} matches in this line" if n > 1 else "")
    aws, gh, pem = (lambda s, n=1: says("AWS access key id", 20, s, n)), (lambda s, n=1: says("GitHub token", 40, s, n)), (lambda z, n=1: says("private key", z, "----", n))
    for text, want in ((f"a='{SAMPLE}';b='{AWS}'", [(1, aws("AKIA"))]), (f"b='{AWS}';a='{SAMPLE}'", [(1, aws("AKIA"))]), (f"{SAMPLE} {SAMPLE}", []), (f"\n{SAMPLE},{SAMPLE},{AWS2}\n{SAMPLE}", [(2, aws("ASIA"))]),
                       (f"{AWS} {SAMPLE} {AWS2}", [(1, aws("AKIA", 2))]), (f"{AWS}\n{AWS2}", [(1, aws("AKIA")), (2, aws("ASIA"))]), (f"{SAMPLE} {GH} {AWS}", [(1, aws("AKIA")), (1, gh("ghp_"))]),
                       (f"/{PEM}/; k='{ec}\\nMIIE'", [(1, pem(len(ec)))]), (f"/{PEM}/; k='{ec}", []), (f"/{PEM}/ {ec}\nMIIEabcd", [(1, pem(len(ec)))]), (f"/{PEM}/ {ec}\n\nMIIEabcd", []), (f"{PEM}MIIE {ec}MIIE", [(1, pem(len(PEM), 2))])):
        assert secrets(text) == want, (text.replace(AWS, "K1"), secrets(text), want)
    parts = {"sample": (SAMPLE, None), "aws": (AWS, "AWS"), "aws2": (AWS2, "AWS"), "gh": (GH, "Git"), "gh2": (GH2, "Git"), "header": (f"/{PEM}/", None), "pem": (ec + "\\nMIIE", "pri"), "word": ("x = 1", None)}
    for seed in range(150):                                                             # the expected result comes from how the line was built, not from a search
        g = random.Random(seed); rows = [[g.choice(list(parts)) for _ in range(g.randint(0, 5))] for _ in range(g.randint(1, 5))]; want = []
        for i, row in enumerate(rows, 1):
            for kind, make in (("AWS", aws), ("Git", gh), ("pri", lambda s, n: pem(len(ec), n))):
                real = [parts[x][0] for x in row if parts[x][1] == kind]
                if real: want.append((i, make(real[0][:4], len(real))))
        got = secrets("\n".join(" ; ".join(parts[x][0] for x in row) for row in rows)); assert sorted(got) == sorted(want), (seed, rows, got, want)
    for big in ((PEM + " ") * 55_000, (SAMPLE + ",") * 90_000, (PEM + " " * 30) * 30_000):   # one long line must not take quadratic time
        start = time.time(); assert secrets(big + "\n;") == [] and time.time() - start < 5, time.time() - start
print("AUDIT-CORE ok")
