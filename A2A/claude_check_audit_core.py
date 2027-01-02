"""Check AUDIT-CORE: every planted defect found at its line, nothing reported in a clean repo full of
decoys, secrets never printed, target never executed or changed. All keys are synthetic."""
import hashlib, json, os, tempfile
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
print("AUDIT-CORE ok")
