"""Check REG-REFUSED: a signed capsule refused for rollback or jump stays as evidence, what is accepted does not
change, storage is bounded with a notice, the merge proves the case that created this task, old files and proofs hold.
The oracle is written here: everything PRESENTED with a valid signature, whether accepted or not. Synthetic only."""
import json, random, shutil, sqlite3, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import claude_reg_anchor as r
import claude_reg_merge as m
import claude_reg_refused as n
from claude_reg_anchor import canon
from claude_check_reg_merge import K, Reg as OldReg, alt, cap, hexa, other, pins, rot, same as old_same, snap
from itertools import permutations
HERE, ZERO = Path(__file__).resolve().parent, "0" * 64
class Reg(OldReg):
    """One new registry with the newest checkpoint its reader kept."""
    def ask(self, x, *ks, sig=None, pins=pins):
        a = n.KeepingRegistry(self.path, pins).accept(x, sig or b"".join(k.sign(canon(x)) for k in ks), self.mark); self.mark = a.get("checkpoint", self.mark); return a
    def put(self, x, *ks, sig=None): return self.ask(x, *ks, sig=sig)["outcome"]
def table(p, name="log"):
    c = sqlite3.connect(p)
    try: return c.execute(f"SELECT * FROM {name} ORDER BY seq").fetchall()
    except sqlite3.OperationalError: return []
    finally: c.close()
def same(srcs, d, pins=pins):
    before = snap(d); out = {json.dumps(n.merge(list(x), pins)) for x in permutations(srcs)}
    assert len(out) == 1, "order changed the result"; assert snap(d) == before, "an original was touched"; return json.loads(out.pop())
blamed = lambda a: [m.verify(p, pins) for p in a["proofs"]]
def who(proof): return m.verify(proof, pins) if proof else None
def refused(srcs, d, want): a = same(srcs, d); assert a["outcome"] == "REFUSED" and [c for _, c in a["refused"]] == [want] and "proofs" not in a, (a, want)

def basic(d):
    # the limit that created this task, now proven; both existing verifiers accept the proof unchanged
    p, q = Reg(d / "p"), Reg(d / "q")
    for v in (1, 3): assert p.put(cap(v, "x"), K[0]) == "ACCEPT"
    log = table(p.path); assert p.put(cap(2, "A"), K[0]) == "REJECT_ROLLBACK" and table(p.path) == log
    q.put(cap(1, "x"), K[0]); q.put(cap(2, "B"), K[0]); x = same([p.src(), q.src()], d)
    assert x["outcome"] == "MERGED" and blamed(x) == [("EQUIVOCATION", "s", 2, hexa(K[0]))] and r.verify_proof(x["proofs"][0], pins) == ("s", 2) and x["evidence_dropped"] == []
    assert x["sources"] == sorted([[str(g.path), *g.mark] for g in (p, q)]) and len(p.mark) == 4 and len(q.mark) == 2
    # the same by jump, on a registry that has accepted nothing
    j, l = Reg(d / "j"), Reg(d / "l"); assert j.put(cap(5000, "A"), K[0]) == l.put(cap(5000, "B"), K[0]) == "REJECT_JUMP"; assert table(j.path) == [] and blamed(same([j.src(), l.src()], d)) == [("EQUIVOCATION", "s", 5000, hexa(K[0]))]
    # refused and equal, or equal with another valid signature: no contradiction
    e = Reg(d / "e"); t = cap(5000, "A"); e.put(t, sig=alt(K[0], canon(t), 77)); assert same([j.src(), e.src()], d)["proofs"] == []
    # both contents refused by one registry; or refused first and contradicted by an accepted capsule later
    a = j.ask(cap(5000, "C"), K[0]); assert a["outcome"] == "REJECT_JUMP" and who(a["proof"]) == ("EQUIVOCATION", "s", 5000, hexa(K[0]))
    j.ask(cap(5000, "D"), K[0]); assert len(table(j.path, "refused")) == 2                       # two contents prove it; a third only takes room
    g = Reg(d / "g"); assert "proof" not in g.ask(cap(1500, "A"), K[0]); g.put(cap(900, "x"), K[0]); a = g.ask(cap(1500, "B"), K[0]); assert a["outcome"] == "ACCEPT" and who(a["proof"]) == ("EQUIVOCATION", "s", 1500, hexa(K[0]))
    assert blamed(same([g.src(), q.src()], d)) == [("EQUIVOCATION", "s", 1500, hexa(K[0]))]
    # a retired key and its late rotation are refused as well, and kept as well; a refused rotation gives no key
    h, w = Reg(d / "h"), Reg(d / "w"); h.put(rot(K[1]), K[0], K[1]); assert h.put(cap(2, "A"), K[0]) == "REJECT_RETIRED_KEY"; assert blamed(same([h.src(), q.src()], d)) == [("EQUIVOCATION", "s", 2, hexa(K[0]))]
    a = h.ask(rot(K[2]), K[0], K[2]); assert a["outcome"] == "REJECT_RETIRED_KEY" and who(a["proof"]) == ("ROTATION_FORK", "s", None, hexa(K[0])); assert h.put(cap(3, "z"), K[2]) == "REJECT_SIGNATURE"
    a = h.ask(rot(K[0]), K[1], K[0]); assert a["outcome"] == "REJECT_KEY" and "proof" not in a; a = h.ask(rot(K[3]), K[1], K[3]); assert a["outcome"] == "ROTATED" and who(a["proof"]) == ("ROTATION_FORK", "s", None, hexa(K[1]))
    assert set(blamed(same([h.src(), q.src()], d))) == {("EQUIVOCATION", "s", 2, hexa(K[0])), ("ROTATION_FORK", "s", None, hexa(K[0])), ("ROTATION_FORK", "s", None, hexa(K[1]))}
    # what is not signed by a key of the origin leaves nothing, and nobody can be framed
    w.put(cap(1, "x"), K[0]); mark, f = w.mark, snap(d)
    for x, s in ((cap(5000, "F"), other.sign(canon(cap(5000, "F")))), (cap(5000, "F"), b""), (cap(5000, "F"), K[0].sign(b"x")), (rot(K[2]), K[0].sign(canon(rot(K[2])))), (dict(cap(5000, "F"), root=ZERO), K[0].sign(b"x")), (cap(5000, "F", "u"), K[0].sign(canon(cap(5000, "F", "u"))))): assert w.put(x, sig=s).startswith("REJECT_")
    assert w.mark == mark and table(w.path, "refused") == []
    return p, q

def differential(d):
    """Random streams in three files: same answers and same log as the registry without evidence, and every
    contradiction that was PRESENTED is proven, by the call that completed it and by the merge, in any order."""
    seen = dict.fromkeys(("EQUIVOCATION", "ROTATION_FORK", "clean", "conflict", "only_by_evidence", "REJECT_ROLLBACK", "REJECT_JUMP", "REJECT_RETIRED_KEY", "REJECT_KEY"), 0)
    for seed in range(120):
        g = random.Random(seed); f = d / f"o{seed}"; f.mkdir(); turning, words = g.choice((0, .15, .3)), g.choice(("A", "AAAB", "ABC")); regs, told = [], {}
        for i in range(3):
            q, twin = Reg(f / str(i)), OldReg(f / f"twin{i}"); regs.append((q, twin)); line, here = [0], {}; marks = [(None, None)]
            for _ in range(g.randint(3, 12)):
                if g.random() < turning: k, b = g.choice(line), g.randint(0, 4); x = rot(K[b]); ks = (K[k], K[b]); at = (k, None); what = b
                else: k = g.choice(line); x = cap(g.choice((1, 2, 3, 900, 1100, 1900, 2500)), g.choice(words)); ks = (K[k],); at = (k, x["version"]); what = x["data"]
                s = b"".join(g.choice((y.sign(canon(x)), alt(y, canon(x), 9))) for y in ks); late = g.choice(marks) if g.random() < .3 else marks[-1]; q.mark = late[0]      # sometimes a reader with an older true checkpoint
                old = r.AnchoredRegistry(twin.path, pins).accept(x, s, late[1]); a = q.ask(x, sig=s)
                if old["outcome"] == "HOLD_CHECKPOINT": assert a == old; seen["late_hold"] = 1; continue
                seen["late"] = seen.get("late", 0) + (late != marks[-1]); twin.mark = old["checkpoint"]; marks.append((q.mark, twin.mark))
                assert (a["outcome"], a["checkpoint"][:2]) == (old["outcome"], old["checkpoint"]), (seed, a, old)
                if a["outcome"] == "ROTATED": line.append(what)
                mine = here.setdefault(at, set())
                if mine and what not in mine: assert who(a["proof"]) == (("ROTATION_FORK" if at[1] is None else "EQUIVOCATION"), "s", at[1], hexa(K[k])), (seed, a)
                if "proof" in a: assert len(mine | {what}) > 1 and who(a["proof"])
                mine.add(what); told.setdefault(at, set()).add(what); seen[a["outcome"]] = seen.get(a["outcome"], 0) + 1
            q.mark, twin.mark = marks[-1]; assert table(q.path) == table(twin.path)
            assert m.load(q.path, pins, q.mark[:2])[1:] == (len(table(q.path)), q.mark[1])        # the old tools read the new file
        a = same([q.src() for q, _ in regs], f); got = blamed(a); want = {(("ROTATION_FORK" if v is None else "EQUIVOCATION"), "s", v, hexa(K[k])) for (k, v), t in told.items() if len(t) > 1}
        assert len(got) == len(set(got)) and set(got) == want, (seed, got, want); assert a["evidence_dropped"] == []
        by = {}
        for (k, v), t in told.items():
            if v: by.setdefault(v, []).append(t)
        assert a["key_conflicts"] == [["s", v] for v in sorted(by) if len(by[v]) > 1 and len(set().union(*by[v])) > 1], seed
        before = m.merge([(t.path, t.mark) for _, t in regs], pins); assert set(blamed(before)) <= want; seen["only_by_evidence"] += len(want) - len(before["proofs"])
        old = n.merge([(t.path, t.mark) for _, t in regs], pins); assert {k: old[k] for k in before} == before and old["evidence_dropped"] == []    # without evidence: the old answer, byte for byte
        for w in want: seen[w[0]] += 1
        seen["clean"] += not want; seen["conflict"] += len(a["key_conflicts"])
    assert seen.pop("late_hold") and min(seen.values()) >= 5, seen

def flood(d, q):
    """The holder of a key sends far more than the limit: bounded, announced, and still no change in the log."""
    f = Reg(d / "flood"); f.put(cap(1, "x"), K[0]); log, extra, said = table(f.path), 60, []
    for i in range(n.MAX_KEPT + extra): said.append(bool(f.ask(cap(5000 + i, "j"), K[0]).get("evidence_dropped")))
    rows = table(f.path, "refused"); single = n.MAX_KEPT - n.RESERVE; assert said == [False] * single + [True] * (n.RESERVE + extra)
    assert len(rows) == single + 1 and table(f.path) == log and same([f.src(), q.src()], d)["evidence_dropped"] == ["s"]                 # the extra row is the notice
    f.ask(cap(5000, "j"), K[0]); assert f.ask(cap(5000, "j"), K[0]).get("evidence_dropped") is None                                          # already kept: nothing lost
    # the reserve keeps contradictions after the rest is full, and is bounded too
    for i in range(n.RESERVE + 9): a = f.ask(cap(5000 + i, "k"), K[0]); assert who(a["proof"]) and bool(a.get("evidence_dropped")) == (i >= n.RESERVE)
    assert len(table(f.path, "refused")) == n.MAX_KEPT + 1 and len(same([f.src(), q.src()], d)["proofs"]) == n.RESERVE
    for i in range(5): f.ask(cap(5000, f"more{i}"), K[0])
    assert len(table(f.path, "refused")) == n.MAX_KEPT + 1
    assert f.put(cap(2, "ok"), K[0]) == "ACCEPT" and not f.ask(cap(5000, "T", "t"), other).get("evidence_dropped")                            # another origin has its own room
    # size is bounded as well as number
    b = Reg(d / "big"); big = "z" * (n.MAX_BYTES // 5)
    for i in range(9): b.ask(cap(5000 + i, big), K[0])
    a = b.ask(cap(5000, big + "y"), K[0]); assert a["proof"] and "evidence_dropped" not in a      # a quarter of the size is reserved too
    b.ask(cap(7000, "z" * 2 * n.MAX_BYTES), K[0])
    assert sum(len(x[1]) for x in table(b.path, "refused") if x[2]) <= n.MAX_BYTES and same([b.src(), q.src()], d)["evidence_dropped"] == ["s"]
    return f

def hostile(d, p, q):
    """Evidence removed, changed or invented is noticed by the kept checkpoint, in the registry and in the merge."""
    p.put(cap(6000, "J"), K[0]); rows = table(p.path, "refused"); assert len(rows) == 2; bad = d / "bad"
    def edit(sql, *v): shutil.copy(p.path, bad); c = sqlite3.connect(bad); c.execute(sql, v); c.commit(); c.close()
    for sql, want in (("DELETE FROM refused WHERE seq=2", "HOLD_ROLLBACK"), ("DELETE FROM refused", "HOLD_ROLLBACK"), ("DROP TABLE refused", "HOLD_ROLLBACK"), ("DELETE FROM refused WHERE seq=1", "HOLD_BROKEN"), ("UPDATE refused SET sig='' WHERE seq=1", "HOLD_BROKEN"), ("UPDATE refused SET payload=x'00' WHERE seq=2", "HOLD_BROKEN"), ("UPDATE refused SET sig=NULL", "HOLD_BROKEN"), ("UPDATE refused SET head=payload", "HOLD_BROKEN"), ("DELETE FROM log WHERE seq=2", "HOLD_ROLLBACK")):
        edit(sql); refused([(bad, p.mark), q.src()], d, want); g = Reg(bad); g.mark = p.mark; before = snap(d); assert g.put(cap(4, "n"), K[0]) == want and snap(d) == before, sql
    for mark in (None, p.mark[:3], p.mark + [1], p.mark[:2] + [True, ZERO], p.mark[:2] + [-1, ZERO], p.mark[:2] + [1, 7], "xxxx", 7): refused([(p.path, mark), q.src()], d, "HOLD_CHECKPOINT"); g = Reg(p.path); g.mark = mark; assert g.put(cap(4, "n"), K[0]) == "HOLD_CHECKPOINT", mark
    assert same([(p.path, p.mark[:2]), q.src()], d) == same([(p.path, p.mark[:2] + [0, ZERO]), q.src()], d) == same([p.src(), q.src()], d)        # older true checkpoint: the signed rest is still read
    refused([(p.path, p.mark[:2] + [2, ZERO]), q.src()], d, "HOLD_ROLLBACK"); refused([(p.path, p.mark[:2] + [9, p.mark[3]]), q.src()], d, "HOLD_ROLLBACK")
    def add(x, sig, mark=None):
        """A local writer appends evidence and repairs the hashes."""
        t = x if type(x) is str else canon(x).decode(); h = r.link(p.mark[3], t, sig); edit("INSERT INTO refused VALUES(3,?,?,?)", t, sig, h); return p.mark if mark is None else p.mark[:2] + [3, h]
    F = cap(3, "FRAME"); forged = [(F, other.sign(canon(F)).hex()), (F, ""), (F, None), (rot(K[1]), K[0].sign(canon(rot(K[1]))).hex()), (rot(K[1]), (K[0].sign(canon(rot(K[1]))) * 2).hex())]
    for x, s in forged: mark = add(x, s); refused([(bad, mark), q.src()], d, "HOLD_BROKEN"); mark = add(x, s, 1); refused([(bad, mark), q.src()], d, "HOLD_KEY")
    for x in ('{"origin":"s"}', "3", "[" * 99999, '{"dropped":1,"origin":"s"}', '{"dropped":true,"origin":"nobody"}', json.dumps(F)): refused([(bad, add(x, "")), q.src()], d, "HOLD_BROKEN")
    u = cap(3, "x", "u"); mark = add(u, K[0].sign(canon(u)).hex()); refused([(bad, mark), q.src()], d, "HOLD_BROKEN"); assert same([(bad, add(u, "", 1)), q.src()], d)["unexamined_origins"] == ["u"]   # unpinned: only if confirmed
    G = cap(3, "GENUINE"); assert ("EQUIVOCATION", "s", 3, hexa(K[0])) in blamed(same([(bad, add(G, K[0].sign(canon(G)).hex())), q.src()], d))   # really signed: counts, whoever wrote it
    # a reader with another pin, or without one
    assert n.merge([p.src(), q.src()], {"s": pins["t"]})["refused"] and same([p.src(), q.src()], d, {"t": pins["t"]})["unexamined_origins"] == ["s"]
    z = Reg(d / "z"); z.put(cap(5000, "A"), K[0]); refused_key = n.merge([z.src(), z.src()], {"s": pins["t"]}); assert [c for _, c in refused_key["refused"]] == ["HOLD_KEY"] * 2
    assert n.merge([z.src(), z.src()], {})["unexamined_origins"] == ["s"]; assert n.merge([p.src()], pins) == m.merge([p.src()], pins)
    for data in (b"", b"no database " * 99): bad.write_bytes(data); refused([(bad, p.mark), q.src()], d, "HOLD_STORAGE")
    edit("PRAGMA user_version=1"); c = sqlite3.connect(bad); c.execute("PRAGMA journal_mode=WAL"); c.close(); refused([(bad, p.mark), q.src()], d, "HOLD_STORAGE"); refused([(d / "none", None), q.src()], d, "HOLD_STORAGE"); assert not (d / "none").exists()

def old_files(d):
    """A file written by the old registry goes on in the new one, and the other way round."""
    o = OldReg(d / "old"); o.put(cap(1, "x"), K[0]); o.put(cap(3, "x"), K[0]); before = o.path.read_bytes(); g = Reg(o.path); g.mark = o.mark
    assert g.put(cap(3, "x"), K[0]) == "REPLAY" and g.mark == o.mark and o.path.read_bytes() == before
    assert g.put(cap(2, "A"), K[0]) == "REJECT_ROLLBACK" and len(g.mark) == 4; o.mark = g.mark[:2]; assert o.put(cap(4, "x"), K[0]) == ("ACCEPT", True)
    g.mark = o.mark + g.mark[2:]; assert g.put(cap(4, "x"), K[0]) == "REPLAY"; e = Reg(d / "e2"); e.put(cap(2, "B"), K[0]); assert len(same([g.src(), e.src()], d)["proofs"]) == 1
    assert old_same([(g.path, g.mark[:2]), e.src()], d)["proofs"] == []          # the old merge still answers, without the evidence

def main():
  with tempfile.TemporaryDirectory() as d:
    d = Path(d); [(d / x).mkdir() for x in "1234"]; p, q = basic(d / "1"); differential(d / "2"); f = flood(d / "1", q); hostile(d / "1", p, q); old_files(d / "3")
    # concurrent refusals: none lost, chain intact
    g = Reg(d / "4" / "c"); g.put(cap(5000, "x"), K[0]); first = g.mark
    def one(i): return n.KeepingRegistry(g.path, pins).accept(cap(5001 + i, "x"), K[0].sign(canon(cap(5001 + i, "x"))), first)["checkpoint"]
    with ThreadPoolExecutor(8) as ex: marks = list(ex.map(one, range(24)))
    assert sorted(x[2] for x in marks) == list(range(2, 26)); g.mark = max(marks, key=lambda x: x[2]); assert g.put(cap(1, "x"), K[0]) == "ACCEPT"
    # command line, then a third party with the old verifiers and the pinned key only
    cli = lambda tool, *x: subprocess.run([sys.executable, "-B", str(HERE / tool), *map(str, x)], capture_output=True, text=True); mk = lambda g: ":".join(map(str, g.mark))
    P = d / "pins.json"; P.write_text(json.dumps({o: k.hex() for o, k in pins.items()})); x = cli("claude_reg_refused.py", P, p.path, mk(p), q.path, mk(q)); y = cli("claude_reg_refused.py", P, q.path, mk(q), p.path, mk(p))
    assert x.returncode == 0 and x.stdout == y.stdout and json.loads(x.stdout) == n.merge([p.src(), q.src()], pins); t = d / "proof.json"; t.write_text(json.loads(x.stdout)["proofs"][0])
    for tool, a in (("claude_reg_anchor.py", ()), ("claude_reg_merge.py", ("--verify",))): assert cli(tool, *a, t, "s", hexa(K[0])).returncode == 0 and cli(tool, *a, t, "s", hexa(K[1])).returncode == 1
    assert cli("claude_reg_refused.py", P, p.path, "2:" + ZERO, q.path, mk(q)).returncode == 1 and cli("claude_reg_refused.py", P, p.path, "x", q.path, mk(q)).returncode not in (0, 1) and cli("claude_reg_refused.py").returncode != 0
    print("REG-REFUSED ok")
    # the signer fills the room with harmless refusals first: the contradiction that follows is not kept, only announced
    u = Reg(d / "1" / "u"); u.put(cap(7777, "B"), K[0]); assert f.ask(cap(7777, "A"), K[0]).get("evidence_dropped"); a = same([f.src(), u.src()], d / "1")
    assert ("EQUIVOCATION", "s", 7777, hexa(K[0])) not in blamed(a) and a["evidence_dropped"] == ["s"]
    print("LIMIT: a signer who fills the evidence room first hides a later contradiction; the merge only says that evidence was dropped")
if __name__ == "__main__": main()
