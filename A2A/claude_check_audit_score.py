"""Check AUDIT-SCORE: the test set is the one frozen before the measurement, its truth is confirmed without the auditor,
the scorer cannot be fooled by silent, noisy or misplaced auditors, the intervals are exact, and the published page is
what the auditor gives now, with every lost case in it. No minimum score is asked: a low number, published, passes."""
import ast, hashlib, importlib.util, json, os, re, subprocess, sys, tempfile, warnings
from fractions import Fraction
from math import comb
from pathlib import Path
from urllib.parse import unquote
import claude_audit_score_corpus as C
HERE = Path(__file__).resolve().parent; PAGE, CORPUS = HERE / "claude_audit_score.md", HERE / "claude_audit_score_corpus.py"
FROZEN = "721ac126d7dc66f58604d5bfeb5315f1b4e6280d085241b2353c799887ecf2c7"

def truth():
    """Every label that a program can confirm is confirmed here, by rules written again and never by the auditor."""
    assert hashlib.sha256(CORPUS.read_bytes()).hexdigest() == FROZEN, "the test set changed after it was frozen"
    assert len({C.key(f) for f in C.FORMS}) == len(C.FORMS) and {f["rule"] for f in C.FORMS} == set(C.RULES)
    for rule in C.RULES: assert all(sum(f["rule"] == rule and f["kind"] == k for f in C.FORMS) >= 6 for k in "PD"), rule
    def no_dup(pairs): assert len({k for k, _ in pairs}) == len(pairs), "dup"; return dict(pairs)
    def refuse(c): raise ValueError(c)
    def strict(b, **k): return json.loads(b.decode("utf-8"), parse_constant=refuse, **k)
    def refused(b):
        try: strict(b); return False
        except (ValueError, UnicodeDecodeError): return True
    for f in C.FORMS:
        rule, plant = f["rule"], f["kind"] == "P"
        for v in range(C.VARIANTS):
            files, where = C.build(f, v); what = (C.key(f), v); assert (where is not None) == plant and files == C.build(f, v)[0], what
            assert all(not re.search(rb"@(?:w1|w2|W1|py|js|md|[A-Z]+(?:_?\d+)*(?:_\d+)?)@|\xc2\xa7", b) for b in files.values()), what
            if plant and where[1]: assert where[0] in files and where[1] <= files[where[0]].count(b"\n") + 1, what
            if rule == "PYTHON_SYNTAX":
                for n, b in files.items():
                    if not (n.endswith((".py", ".pyw")) or b.startswith(b"#!")) or "{{" in n: continue
                    try:
                        with warnings.catch_warnings(): warnings.simplefilter("ignore"); compile(b, n, "exec", dont_inherit=True)
                        got = None
                    except SyntaxError as e: got = (n, e.lineno)
                    assert got == where, (what, got, where)
            if rule == "INVALID_JSON" and plant: assert refused(files[where[0]]), what
            if rule == "INVALID_JSON" and not plant and re.search("só um|Windows|endereço", f["name"]): assert not refused(files["a.json"]), what
            if rule == "DUPLICATE_JSON_KEY":
                t = files[where[0] if plant else "a.json"]; t = b"\n".join(l for l in t.split(b"\n") if not l.strip().startswith(b"//"))
                if plant and where[0].endswith("l"): t = t.split(b"\n")[where[1] - 1]
                strict(t)
                try: strict(t, object_pairs_hook=no_dup); dup = False
                except AssertionError: dup = True
                assert dup == plant, what
            if rule == "BROKEN_LINK" and plant and "seção" not in f["name"]:
                line = files[where[0]].decode().split("\n")[where[1] - 1]; m = re.findall(r"\]\(<([^>]+)>|\]\(([^)\s]+)|(?:href|src)=\"([^\"]+)|\]: (\S+)|<([^>]+)>`_", line); target = unquote(next(x for x in m[-1] if x))
                assert os.path.normpath(target.lstrip("/") if target[0] == "/" else os.path.join(os.path.dirname(where[0]), target)) not in files, what
            if rule == "MODULE_NOT_FOUND" and plant:
                name = re.findall(r"\b[a-z]+x\b", files[where[0]].decode().split("\n")[where[1] - 1]); assert name and not any(Path(n).stem == name[0] for n in files), what
            if rule in ("NO_LICENSE", "LICENSE_CLAIM_WITHOUT_FILE"):
                text = any(b"Permission is hereby" in b and (n.count("/") == 0 or n.startswith("LICENSES/")) for n, b in files.items()); assert text != (plant or "NO_LICENSE" in f["also"]), what
            if rule == "UNDECLARED_DEPENDENCY" and plant and where[0].endswith(".py"): assert re.search(r"import|from", files[where[0]].decode().split("\n")[where[1] - 1]), what
            if rule == "MERGE_CONFLICT" and plant: assert re.match(rb"<{7}|>{7}", files[where[0]].split(b"\n")[where[1] - 1]), what

def secrets(f, v):
    """Long random values of this project: none may be published."""
    return {x for b in C.build(f, v)[0].values() for x in re.findall(r"[A-Za-z0-9+/_-]{20,}", b.decode("latin-1")) if re.search(r"\d", x)}

def scorer(S):
    """Auditors whose score is known beforehand."""
    planted, decoys = ({C.key(f) for f in C.FORMS if f["kind"] == k} for k in "PD")
    table = {}
    for f in C.FORMS:
        for v in range(C.VARIANTS): files, where = C.build(f, v); table.setdefault(json.dumps({n: b.hex() for n, b in files.items()}, sort_keys=True), []).append((f, v, where))
    def look(d):                                                # a form with nothing that varies gives equal projects: they are told apart by the order of the visits
        seen = table[json.dumps({p.relative_to(d).as_posix(): p.read_bytes().hex() for p in Path(d).rglob("*") if p.is_file()}, sort_keys=True)]; seen.append(seen.pop(0)); return seen[-1]
    hit = lambda f, w, rule=None, file=None, line=None: {"rule": rule or f["rule"], "file": file or w[0], "line": w[1] if line is None else line}
    def auditor(make): return lambda d: {"findings": make(*look(d)) or []}
    lost = lambda r: {x["key"] for x in r if x["kind"] == "P" and not x["found"]}; moved = lambda r: {x["key"] for x in r if x["kind"] == "P" and x["found"] and not x["line"]}; alarm = lambda r: {x["key"] for x in r if x["kind"] == "D" and x["alarm"]}; extra = lambda r: {x["key"] for x in r if x["extra"]}
    r = S.measure(auditor(lambda f, v, w: [hit(f, w)] if w else [])); assert [x["key"] for x in r] == [C.key(f) for f in C.FORMS] and not lost(r) | moved(r) | alarm(r) | extra(r)
    r = S.measure(auditor(lambda f, v, w: [])); assert lost(r) == planted and not alarm(r) | extra(r) | moved(r)
    r = S.measure(auditor(lambda f, v, w: [dict(rule=x, file="README.md", line=1) for x in C.RULES])); assert alarm(r) == decoys and extra(r) == planted | decoys          # shouting is not finding
    r = S.measure(auditor(lambda f, v, w: [hit(f, w, line=w[1] + 1)] if w else [])); assert not lost(r) and moved(r) == planted
    r = S.measure(auditor(lambda f, v, w: [hit(f, w, file="other")] if w else [])); assert lost(r) == planted and extra(r) == planted
    r = S.measure(auditor(lambda f, v, w: [hit(f, w, rule="OTHER")] if w else [])); assert lost(r) == planted and extra(r) == planted
    r = S.measure(auditor(lambda f, v, w: [hit(f, w)] if w and v else [])); assert lost(r) == planted                                         # one project missed: the form is lost
    r = S.measure(auditor(lambda f, v, w: [hit(f, w)] if w else [dict(rule=f["rule"], file="z", line=3)] if v == C.VARIANTS - 1 else [])); assert alarm(r) == decoys and not lost(r)
    r = S.measure(auditor(lambda f, v, w: [dict(rule=x, file="z", line=1) for x in f["also"]] + ([hit(f, w)] * 3 if w else []))); assert not extra(r) | lost(r) | alarm(r)
    r = S.measure(auditor(lambda f, v, w: [])); page = S.render(r, {"tool": "nobody"}); assert all(page.count(f"`{x['key'].split('/', 2)[2]}`") >= 1 for x in r if x["kind"] == "P")      # the page names every loss, whatever the auditor
    def boom(d): raise OSError
    try: S.measure(boom)
    except OSError: pass
    else: raise AssertionError("an auditor that stops cannot be scored as silence")

def intervals(S):
    """The exact 95% limits: at each one, the tail of the binomial holds 2.5%."""
    def tail(p, n, ks): return sum(comb(n, k) * p ** k * (1 - p) ** (n - k) for k in ks)
    for n in (1, 2, 6, 9, 13, 22, 40):
        for k in range(n + 1):
            lo, hi = map(Fraction, S.interval(k, n)); eps = Fraction(1, 10**7); assert 0 <= lo <= Fraction(k, n) <= hi <= 1 and (k > 0 or lo == 0) and (k < n or hi == 1)
            if k: assert tail(lo - eps, n, range(k, n + 1)) < Fraction(1, 40) < tail(lo + eps, n, range(k, n + 1))
            if k < n: assert tail(hi + eps, n, range(k + 1)) < Fraction(1, 40) < tail(hi - eps, n, range(k + 1))

def published(S):
    """The page against a second count, made here straight from the auditor."""
    import claude_audit_skip as skip
    count = {r: [0, 0, 0, 0, 0] for r in C.RULES}; names = {"lost": set(), "alarm": set(), "line": set()}; extras = set(); keys = set(); page = PAGE.read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory() as d:
        for i, f in enumerate(C.FORMS):
            found = line = True; alarm = False
            for v in range(C.VARIANTS):
                root = Path(d) / f"{i}_{v}"; files, where = C.build(f, v); keys |= secrets(f, v)
                for n, b in files.items(): p = root / n; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(b)
                got = {(x["rule"], x["file"], x["line"]) for x in skip.audit(root)["findings"]}; here = {x for x in got if x[0] == f["rule"]}
                if where: found &= any(x[1] == where[0] for x in here); line &= (f["rule"], *where) in here
                alarm |= not where and bool(here); extras |= {(C.key(f), x[0]) for x in got if x[0] != f["rule"] and x[0] not in f["also"] or where and x[0] == f["rule"] and x[1] != where[0]}
                if v == 0 and i % 12 == 0:                                                     # the single file given to people says the same
                    x = subprocess.run([sys.executable, "-B", str(HERE / "claude_auditor.py"), str(root), "--json"], capture_output=True, cwd="/"); assert {(y["rule"], y["file"], y["line"]) for y in json.loads(x.stdout)["findings"]} == got, C.key(f)
            c = count[f["rule"]]
            if f["kind"] == "P": c[0] += found; c[1] += 1; c[4] += line; (found or names["lost"].add(C.key(f))); (found and not line and names["line"].add(C.key(f)))
            else: c[2] += alarm; c[3] += 1; alarm and names["alarm"].add(C.key(f))
    assert page == S.page(), "the published page is not what the auditor gives now"
    head = page.split("## ")
    for rule, (a, n, x, m, l) in count.items():
        row = next(r for r in page.split("\n") if r.startswith(f"| `{rule}` |")); cells = [c.strip() for c in row.strip("|").split("|")]
        assert cells[1] == f"{a} de {n}" and cells[3] == f"{x} de {m}" and cells[5] == f"{l} de {a}", (row, a, n, x, m, l)
        for cell, (k, t) in ((cells[2], (a, n)), (cells[4], (x, m))): assert cell == "{:.0f}% a {:.0f}%".format(*(100 * y for y in S.interval(k, t))), cell
    for title, want in (("Defeitos perdidos", names["lost"]), ("Alarmes falsos", names["alarm"]), ("Linha errada", names["line"])):
        part = next(s for s in head if s.startswith(title)); got = {f"{r}/{'D' if title.startswith('Al') else 'P'}/{n}" for r, n in re.findall(r"(?m)^- `([A-Z_]+)`: `(.+)`$", part)}; assert got == want, (title, got ^ want)
    for k, rule in extras: assert k.split("/", 2)[2] in page.split("## Avisos de outra regra")[1] and rule in page.split("## Avisos de outra regra")[1], (k, rule)
    fixed = sum(len({json.dumps({n: b.hex() for n, b in C.build(f, v)[0].items()}, sort_keys=True) for v in range(C.VARIANTS)}) == 1 for f in C.FORMS); assert 0 < fixed < len(C.FORMS) and f"{fixed} formas" in page
    assert FROZEN in page and all(w in page for w in ("não é um teste cego", "sintétic", "95%")) and not any(k in page for k in keys if k not in FROZEN), "a generated value was published"
    assert sum(len(x) for x in names.values()) > 0
    return count

def order():
    """In the history, the test set was there before the page, and has not changed since. Silent only when there is no history to read."""
    def git(*a): return subprocess.run(["git", *a], cwd=HERE, capture_output=True, text=True)
    if git("rev-parse", "--is-shallow-repository").stdout.strip() != "false": print("NOTE: no full history here, order not checked"); return
    corpus = git("log", "--format=%H", "--", CORPUS.name).stdout.split(); page = git("log", "--format=%H", "--", PAGE.name).stdout.split()
    assert len(corpus) <= 1, "the test set was committed more than once"
    if page: assert corpus and corpus[0] != page[-1] and git("merge-base", "--is-ancestor", corpus[0], page[-1]).returncode == 0, "the test set must come first"

def main():
    truth(); print("TEST SET ok"); order()
    import claude_audit_score as S
    intervals(S); scorer(S); published(S); print("AUDIT-SCORE ok")
if __name__ == "__main__": main()
