"""Check REG-MERGE: joining registries in any order gives the same proofs, each one checkable by a third party;
a tampered or unsigned input is refused and named; no original changes. Synthetic keys and data only.
The expected result comes from an oracle written here: what this file signed and each registry stored."""
import hashlib, itertools, json, os, random, shutil, sqlite3, subprocess, sys, tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import claude_reg_anchor as r
import claude_reg_merge as m
from claude_reg_anchor import canon, sha
HERE = Path(__file__).resolve().parent
K = [Ed25519PrivateKey.from_private_bytes(bytes([40 + i]) * 32) for i in range(5)]; other = Ed25519PrivateKey.from_private_bytes(b"\7" * 32)
raw = lambda k: k.public_key().public_bytes_raw(); hexa = lambda k: raw(k).hex()
pins = {"s": raw(K[0]), "t": raw(other)}
cap = lambda v, d, o="s": dict(origin=o, version=v, data=d, root=sha(d))
rot = lambda new, o="s": dict(origin=o, rotate_to=hexa(new))
def alt(k, text, n):
    """A second, equally valid signature of the same text (RFC 8032 with another nonce)."""
    clamp = lambda b: int.from_bytes(bytes([b[0] & 248]) + b[1:31] + bytes([b[31] & 63 | 64]), "little")
    L = 2**252 + 27742317777372353535851937790883648493; nonce = Ed25519PrivateKey.from_private_bytes(bytes([n]) * 32)
    a, x = (clamp(hashlib.sha512(y.private_bytes_raw()).digest()) for y in (k, nonce)); R = raw(nonce)
    h = int.from_bytes(hashlib.sha512(R + raw(k) + text).digest(), "little"); return R + ((x + h * a) % L).to_bytes(32, "little")
class Reg:
    """One registry file with the newest checkpoint its reader kept."""
    def __init__(self, path): self.path, self.mark = path, None
    def put(self, x, *ks, sig=None):
        a = r.AnchoredRegistry(self.path, pins).accept(x, sig or b"".join(k.sign(canon(x)) for k in ks), self.mark)
        stored = a.get("checkpoint", [0])[0] > (self.mark or [0])[0]; self.mark = a.get("checkpoint", self.mark); return a["outcome"], stored
    def src(self): return (self.path, self.mark)
    def raw(self, x, sig):
        """A local writer appends a row and repairs the hashes, without asking the registry."""
        n, h = self.mark or (0, "0" * 64); t = x if type(x) is str else canon(x).decode(); head = r.link(h, t, sig); c = sqlite3.connect(self.path)
        c.execute("CREATE TABLE IF NOT EXISTS log(seq INTEGER PRIMARY KEY, payload TEXT, sig TEXT, head TEXT)"); c.execute("INSERT INTO log VALUES(?,?,?,?)", (n + 1, t, sig, head)); c.commit(); c.close(); return [n + 1, head]
def snap(d): return {p.name: (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns) for p in Path(d).iterdir() if p.is_file()}
def same(srcs, folder):
    """Merge in every order: identical result, no file changed, created or removed."""
    before = snap(folder); out = [json.dumps(m.merge(list(x), pins)) for x in itertools.permutations(srcs)]
    assert len(set(out)) == 1, "order changed the result"; assert snap(folder) == before, "an original was touched"
    return json.loads(out[0])
def blamed(a): return [m.verify(p, pins) for p in a["proofs"]]
def refused(srcs, d, *want):
    a = same(srcs, d); assert set(a) == {"outcome", "refused"} and a["outcome"] == "REFUSED" and [c for _, c in a["refused"]] == list(want), (a, want); return a
def race(a): return json.dumps(m.merge(a, pins))

def basic(d):
    a, b = Reg(d / "a"), Reg(d / "b")
    for g, x in ((a, "A"), (b, "B")): assert g.put(cap(1, "same"), K[0])[0] == g.put(cap(2, x), K[0])[0] == "ACCEPT"   # the limit that created this task
    x = same([a.src(), b.src()], d); assert x["outcome"] == "MERGED" and blamed(x) == [("EQUIVOCATION", "s", 2, hexa(K[0]))] and x["key_conflicts"] == x["unexamined_origins"] == []
    assert r.verify_proof(x["proofs"][0], pins) == ("s", 2)                              # the existing verifier accepts it unchanged
    assert x["sources"] == sorted([[str(g.path), *g.mark] for g in (a, b)])
    e = Reg(d / "e"); e.put(cap(1, "same"), K[0]); assert same([a.src(), e.src()], d)["proofs"] == [] == same([a.src(), a.src()], d)["proofs"]
    # third contents: the same two are chosen however the evidence is spread
    c = Reg(d / "c"); c.put(cap(2, "C"), K[0]); c.put(cap(2, "A"), K[0]); three = same([a.src(), b.src(), c.src()], d)["proofs"]
    assert three == x["proofs"] and len(three) == 1
    # one content with two valid signatures is not a contradiction, and does not change the choice
    q = Reg(d / "q"); t = cap(2, "A"); z = alt(K[0], canon(t), 77); assert z != K[0].sign(canon(t)) and q.put(t, sig=z)[0] == "ACCEPT"
    assert same([a.src(), q.src()], d)["proofs"] == []; assert len(same([a.src(), q.src(), b.src()], d)["proofs"]) == 1
    # origins stay apart; an origin without a pin is named, not silently skipped
    a.put(cap(7, "x", "t"), other); b.put(cap(7, "x"), K[0]); assert blamed(same([a.src(), b.src()], d)) == blamed(x)
    y = m.merge([a.src(), b.src()], {"s": pins["s"]}); assert y["unexamined_origins"] == ["t"] and y["proofs"] == x["proofs"]
    # an older true checkpoint still reads the signed rest
    old = a.mark; a.put(cap(8, "P"), K[0]); b.put(cap(8, "Q"), K[0]); assert len(same([(a.path, old), b.src()], d)["proofs"]) == 2
    return a, b

def rotations(d):
    def build(name, *steps):
        g = Reg(d / name)
        for x, *ks in steps: assert g.put(x, *ks)[1], (name, x)
        return g
    R = lambda i, j: (rot(K[j]), K[i], K[j])
    # a later key contradicts itself across files: the proof carries the way from the pin to it
    a = build("ra", (cap(1, "1"), K[0]), R(0, 1), (cap(2, "A"), K[1])); b = build("rb", R(0, 1), (cap(2, "B"), K[1]))
    x = same([a.src(), b.src()], d); assert blamed(x) == [("EQUIVOCATION", "s", 2, hexa(K[1]))] and r.blame(x["proofs"][0], pins) == ("s", 2, hexa(K[1]))
    # rotated in one file only: two keys, two contents, nobody blamed
    c = build("rc", (cap(2, "C"), K[0])); x = same([a.src(), c.src()], d); assert x["proofs"] == [] and x["key_conflicts"] == [["s", 2]]
    # one key names two successors: proven, and only against that key
    f = build("rf", R(0, 2), (cap(2, "F"), K[2])); x = same([a.src(), f.src()], d)
    assert blamed(x) == [("ROTATION_FORK", "s", None, hexa(K[0]))] and x["key_conflicts"] == [["s", 2]]; fork = x["proofs"][0]; assert r.verify_proof(fork, pins) is None
    # a fork further down, and a key reached by two ways: still the same bytes in any order
    g = build("rg", R(0, 1), R(1, 2), (cap(3, "G"), K[2])); h = build("rh", R(0, 1), R(1, 3), R(3, 2), (cap(3, "H"), K[2])); w = build("rw", R(0, 2), R(2, 1), (cap(3, "W"), K[1]))
    assert set(blamed(same([g.src(), h.src()], d))) == {("ROTATION_FORK", "s", None, hexa(K[1])), ("EQUIVOCATION", "s", 3, hexa(K[2]))}
    x = same([g.src(), h.src(), w.src(), f.src()], d); assert None not in blamed(x) and {(k[0], k[3]) for k in blamed(x)} == {("ROTATION_FORK", hexa(K[i])) for i in (0, 1, 2)} - {("ROTATION_FORK", hexa(K[2]))} | {("EQUIVOCATION", hexa(K[2]))}, blamed(x)
    # the same rotation signed twice with other nonces is no fork
    t = rot(K[1]); q = Reg(d / "rq"); assert q.put(t, sig=alt(K[0], canon(t), 5) + alt(K[1], canon(t), 6))[1]; q.put(cap(2, "A"), K[1]); assert same([a.src(), q.src()], d)["proofs"] == []
    # nothing else passes as a fork proof
    it = lambda x, *ks: dict(payload=canon(x).decode(), sig=b"".join(k.sign(canon(x)) for k in ks).hex()); p = json.loads(fork)
    u, v = it(rot(K[1]), K[0], K[1]), it(rot(K[2]), K[0], K[2]); mk = lambda items, rs=(), **k: json.dumps(dict(dict(type=p["type"], rotations=list(rs), items=items), **k))
    assert m.verify(mk([u, v]), pins) == m.verify(mk([v, u]), pins) == ("ROTATION_FORK", "s", None, hexa(K[0]))
    assert m.verify(mk([it(rot(K[2]), K[1], K[2]), it(rot(K[3]), K[1], K[3])], [u]), pins) == ("ROTATION_FORK", "s", None, hexa(K[1]))
    for bad in (mk([u, u]), mk([u]), mk([u, v, v]), mk([u, it(rot(K[2]), K[1], K[2])]), mk([u, it(rot(K[2]), K[0])]), mk([u, it(rot(K[2], "t"), other, K[2])]), mk([u, it(rot(K[2], "t"), K[0], K[2])]), mk([u, v], [u, it(rot(K[0]), K[1], K[0])]), mk([u, it(cap(1, "x"), K[0])]), mk([it(cap(1, "x"), K[0]), it(cap(1, "y"), K[0])]),
                mk([u, v], [u]), mk([u, v], [u, u]), mk([u, v], None or [3]), mk([u, v], x=1), mk([u, v], type="equivocation/2"), mk([u, v], rotations=None), mk([u, v], rotations={}), mk([u, dict(v, sig=None)]), mk(3), "", "[]", "null", "[" * 200000, fork[:-1] + ',"type":"%s"}' % p["type"]):
        assert m.verify(bad, pins) is None, bad[:300]
    assert m.verify(fork, {}) is None and m.verify(fork, {"s": raw(K[1])}) is None
    return fork

def hostile(d, a, b):
    """Every kind of bad input, in both positions, is refused by name; no proof leaves with it."""
    bad = d / "bad"; n, h = b.mark
    def edit(sql, *v):
        shutil.copy(b.path, bad); c = sqlite3.connect(bad); c.execute(sql, v); c.commit(); c.close()
    for sql, want in (("UPDATE log SET payload=replace(payload,'same','sane') WHERE seq=1", "HOLD_BROKEN"), ("UPDATE log SET sig='' WHERE seq=2", "HOLD_BROKEN"), ("DELETE FROM log WHERE seq=1", "HOLD_BROKEN"), (f"DELETE FROM log WHERE seq={n}", "HOLD_ROLLBACK"),
                      ("DELETE FROM log", "HOLD_ROLLBACK"), ("UPDATE log SET payload=x'00' WHERE seq=2", "HOLD_BROKEN"), ("UPDATE log SET sig=NULL", "HOLD_BROKEN"), ("UPDATE log SET payload=CAST(x'ff' AS TEXT) WHERE seq=2", "HOLD_STORAGE"), ("DROP TABLE log", "HOLD_STORAGE")):
        edit(sql); x = refused([a.src(), (bad, b.mark)], d, want); assert x["refused"][0][0] == str(bad)
    for mark in ([n, "0" * 64], [n + 1, h], [True, h], [-1, h], "x", 7, []): assert m.merge([a.src(), (b.path, mark)], pins)["refused"][0][1] in ("HOLD_ROLLBACK", "HOLD_CHECKPOINT"), mark
    refused([a.src(), (b.path, None)], d, "HOLD_CHECKPOINT")
    # a whole registry made up by a stranger, with the checkpoint that confirms it: it cannot frame a key
    for k, (x, sig) in enumerate(((cap(2, "FRAME"), other.sign(canon(cap(2, "FRAME"))).hex()), (cap(2, "FRAME"), ""), (cap(2, "FRAME"), K[0].sign(canon(cap(2, "A"))).hex()), (rot(K[1]), K[0].sign(canon(rot(K[1]))).hex()), (rot(K[1]), (K[1].sign(canon(rot(K[1]))) * 2).hex()))):
        g = Reg(d / f"frame{k}"); tip = g.raw(x, sig); refused([a.src(), (g.path, tip)], d, "HOLD_KEY"); refused([a.src(), (g.path, [0, "0" * 64])], d, "HOLD_BROKEN")
    g = Reg(d / "loose"); t = json.dumps(cap(2, "FRAME")); tip = g.raw(t, K[0].sign(t.encode()).hex()); refused([a.src(), (g.path, tip)], d, "HOLD_BROKEN")     # signed, but not canonical
    g = Reg(d / "upper"); t = cap(2, "A"); tip = g.raw(t, K[0].sign(canon(t)).hex().upper()); x = same([(g.path, tip), a.src(), b.src()], d); assert x["outcome"] == "MERGED" and x["proofs"] == same([a.src(), b.src()], d)["proofs"]   # other spelling, same bytes
    shutil.copy(b.path, bad); g = Reg(bad); g.mark = b.mark; g.raw(cap(9, "x"), other.sign(canon(cap(9, "x"))).hex()); refused([a.src(), (bad, b.mark)], d, "HOLD_BROKEN")       # unsigned suffix
    assert refused([(d / "none", None), a.src(), (b.path, None)], d, "HOLD_CHECKPOINT", "HOLD_STORAGE") and not (d / "none").exists()                                           # every bad input is named
    for data in (b"", b"not a database, " * 99): bad.write_bytes(data); refused([a.src(), (bad, b.mark)], d, "HOLD_STORAGE")
    refused([a.src(), (d, b.mark)], d, "HOLD_STORAGE")
    for few in ([], [a.src()]): assert m.merge(few, pins) == dict(outcome="REFUSED", refused=[["", "HOLD_INPUT"]])                                                              # nothing was compared
    shutil.copy(b.path, bad); c = sqlite3.connect(bad); c.execute("PRAGMA journal_mode=WAL"); c.close(); refused([a.src(), (bad, b.mark)], d, "HOLD_STORAGE")                 # would need side files
    # a writer died half way: reading would need a repair of the original, so it is refused
    shutil.copy(b.path, d / "live"); c = sqlite3.connect(d / "live", isolation_level=None); c.execute("PRAGMA cache_size=1"); c.execute("BEGIN IMMEDIATE")
    for i in range(400): c.execute("INSERT INTO log VALUES(?,?,?,?)", (n + 1 + i, "x" * 900, "", ""))
    shutil.copy(d / "live", bad); shutil.copy(d / "live-journal", d / "bad-journal"); c.execute("ROLLBACK"); c.close(); refused([a.src(), (bad, b.mark)], d, "HOLD_STORAGE"); os.remove(d / "bad-journal")
    # names that could be read as options of the address
    odd = d / "x?mode=rwc#%41 é"; shutil.copy(b.path, odd); assert len(same([a.src(), (odd, b.mark)], d)["proofs"]) == len(same([a.src(), b.src()], d)["proofs"]) > 0

def oracle(d):
    """Random histories in three files against what was really signed and stored."""
    seen = dict.fromkeys(("EQUIVOCATION", "ROTATION_FORK", "conflict", "clean"), 0)
    for seed in range(90):
        g = random.Random(seed); turning, words = g.choice((0, .1, .25)), g.choice(("A", "AAAB")); f = d / f"o{seed}"; f.mkdir(); regs, said, named = [Reg(f / str(i)) for i in range(3)], {}, {}
        for q in regs:
            line = [0]
            for _ in range(g.randint(2, 9)):
                if g.random() < turning and len(line) < 4:
                    i, j = line[-1], g.choice([x for x in range(1, 5) if x not in line]); x = rot(K[j]); s = b"".join(g.choice((k.sign(canon(x)), alt(k, canon(x), 3))) for k in (K[i], K[j]))
                    assert q.put(x, sig=s)[1]; line.append(j); named.setdefault(i, set()).add(j)
                else:
                    i, v, t = g.choice(line), g.randint(1, 5), g.choice(words); x = cap(v, t)
                    if q.put(x, sig=g.choice((K[i].sign(canon(x)), alt(K[i], canon(x), 9))))[1]: said.setdefault(v, {}).setdefault(i, set()).add(t)
        regs = [q for q in regs if q.mark]; a = same([q.src() for q in regs], f); got = blamed(a)
        want = {("EQUIVOCATION", "s", v, hexa(K[i])) for v, by in said.items() for i, t in by.items() if len(t) > 1} | {("ROTATION_FORK", "s", None, hexa(K[i])) for i, t in named.items() if len(t) > 1}
        assert len(got) == len(set(got)) and set(got) == want, (seed, got, want)
        assert a["key_conflicts"] == [["s", v] for v in sorted(said) if len(said[v]) > 1 and len(set().union(*said[v].values())) > 1], seed
        for w in want: seen[w[0]] += 1
        seen["conflict"] += len(a["key_conflicts"]); seen["clean"] += not want
    assert min(seen.values()) >= 5, seen

def main():
  with tempfile.TemporaryDirectory() as d:
    d = Path(d); (d / "1").mkdir(); (d / "2").mkdir(); a, b = basic(d / "1"); fork = rotations(d / "2"); hostile(d / "1", a, b); oracle(d)
    # a person's command line: another process, then a third party with the pinned key only and no registry
    cli = lambda *x: subprocess.run([sys.executable, "-B", str(HERE / "claude_reg_merge.py"), *map(str, x)], capture_output=True, text=True)
    (d / "pins.json").write_text(json.dumps({o: k.hex() for o, k in pins.items()})); x = cli(d / "pins.json", a.path, *a.mark, b.path, *b.mark); y = cli(d / "pins.json", b.path, *b.mark, a.path, *a.mark)
    assert x.returncode == 0 and x.stdout == y.stdout and json.loads(x.stdout) == m.merge([a.src(), b.src()], pins)
    assert cli(d / "pins.json", a.path, *a.mark, b.path, b.mark[0], "0" * 64).returncode == 1 and cli(d / "pins.json", a.path, *a.mark).returncode != 0 and cli().returncode != 0
    f = d / "p.json"; f.write_text(fork); z = cli("--verify", f, "s", hexa(K[0])); assert z.returncode == 0 and hexa(K[0]) in z.stdout and cli("--verify", f, "s", hexa(K[1])).returncode == 1
    f.write_text(json.loads(x.stdout)["proofs"][0]); assert cli("--verify", f, "s", hexa(K[0])).returncode == 0
    z = subprocess.run([sys.executable, "-B", r.__file__, str(f), "s", hexa(K[0])], capture_output=True, text=True); assert z.returncode == 0 and "VALID" in z.stdout
    with ProcessPoolExecutor(4) as ex: assert len(set(ex.map(race, [[a.src(), b.src()], [b.src(), a.src()]] * 6))) == 1
    print("REG-MERGE ok")
    # version 2 reached the first registry late: refused there and not kept, so joining has nothing to compare
    p, q = Reg(d / "p"), Reg(d / "q"); p.put(cap(1, "x"), K[0]); p.put(cap(3, "x"), K[0]); assert p.put(cap(2, "A"), K[0]) == ("REJECT_ROLLBACK", False)
    q.put(cap(1, "x"), K[0]); q.put(cap(2, "B"), K[0]); assert m.merge([p.src(), q.src()], pins)["proofs"] == []
    print("LIMIT: one key signed two contents, both were presented, and the merge has no proof because a registry refused one without keeping it")
if __name__ == "__main__": main()
