"""Check REG-ANCHOR: R1 (old file restored), R3 (version ceiling), R5 (proof for a third party), plus R2 and R4,
and key rotation (GPT turn 11): a key is blamed only for what that same key signed twice.
Synthetic keys and data only. The last lines SHOW limits that remain."""
import json, os, random, shutil, sqlite3, subprocess, sys, tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import claude_reg_anchor as m
from claude_reg_anchor import AnchoredRegistry as Reg, MAX_JUMP, canon, sha, verify_proof
sk, other = Ed25519PrivateKey.from_private_bytes(b"\1" * 32), Ed25519PrivateKey.from_private_bytes(b"\2" * 32)
pub = lambda k: k.public_key().public_bytes_raw()
pins = {"s": pub(sk), "t": pub(other)}
cap = lambda v, d, o="s": dict(origin=o, version=v, data=d, root=sha(d))
def put(db, c, mark=None, k=sk): return Reg(db, pins).accept(c, k.sign(canon(c)), mark)
def race(a): return put(a[0], cap(2, a[1]), a[2])["outcome"]
def edit(db, sql, *a):
    c = sqlite3.connect(db); c.execute(sql, a); c.commit(); c.close()
K = [sk] + [Ed25519PrivateKey.from_private_bytes(bytes([9 + i]) * 32) for i in range(3)]   # K[0] is the pinned key of "s"
def rot(new, o="s"): return dict(origin=o, rotate_to=pub(new).hex())
def turn(db, a, b, mark=None, o="s", obj=None):
    x = obj or rot(b, o); return Reg(db, pins).accept(x, a.sign(canon(x)) + b.sign(canon(x)), mark)
def turn_race(a): return turn(a[0], K[0], K[a[1]], a[2])["outcome"]
def rotation(d):
    db = d / "r1"; c = put(db, cap(1, "A"))["checkpoint"]; before = d / "r0"; shutil.copy(db, before)
    # a pin that is not the key this history began with: held, nobody blamed, nothing stored
    x = cap(1, "B"); r = Reg(db, {"s": pub(K[1])}).accept(x, K[1].sign(canon(x)), c); assert r == dict(outcome="HOLD_KEY"), r
    assert put(db, cap(1, "A"), c) == dict(outcome="REPLAY", checkpoint=c)
    # who may rotate: only the current key, with the new key's consent
    for a, b, o, obj in ((K[1], K[1], "s", None), (K[2], K[1], "s", None), (K[0], K[2], "s", rot(K[1])), (K[0], K[1], "s", dict(rot(K[1]), origin="t"))):
        assert turn(db, a, b, c, o, obj)["outcome"] == "REJECT_SIGNATURE"
    x = rot(K[1]); assert Reg(db, pins).accept(x, K[0].sign(canon(x)), c)["outcome"] == "REJECT_SIGNATURE"   # no consent
    assert turn(db, K[0], K[0], c)["outcome"] == "REJECT_KEY"                                               # to itself
    for v in (rot(K[1])["rotate_to"].upper(), "00", 5, None, rot(K[1])["rotate_to"] + "\n"): assert turn(db, K[0], K[1], c, obj=dict(origin="s", rotate_to=v))["outcome"] == "REJECT_SCHEMA", v
    assert turn(db, K[0], K[1], c, obj=dict(rot(K[1]), version=1))["outcome"] == "REJECT_SCHEMA"
    r = turn(db, K[0], K[1], c); assert r["outcome"] == "ROTATED" and r["checkpoint"][0] == 2; c1, c = c, r["checkpoint"]
    assert turn(db, K[0], K[1], c) == dict(outcome="REPLAY", checkpoint=c)
    assert turn(db, K[0], K[2], c)["outcome"] == "REJECT_RETIRED_KEY"          # the old key names a second successor
    assert put(db, cap(2, "stolen"), c)["outcome"] == "REJECT_RETIRED_KEY"
    shutil.copy(before, d / "r2"); assert put(d / "r2", cap(2, "stolen"), c)["outcome"] == "HOLD_ROLLBACK"   # undo the rotation
    c = put(db, cap(2, "ok"), c, K[1])["checkpoint"]
    # conflict between keys: its own outcome, no proof, stored once; then each key answers for itself
    r = put(db, cap(1, "B"), c, K[1]); assert r["outcome"] == "KEY_CONFLICT" and "proof" not in r and r["checkpoint"][0] == c[0] + 1; c = r["checkpoint"]
    assert put(db, cap(1, "B"), c, K[1]) == dict(outcome="KEY_CONFLICT", checkpoint=c)
    r = put(db, cap(1, "C"), c, K[1]); c = r["checkpoint"]; new = r["proof"]; assert r["outcome"] == "EQUIVOCATION" and verify_proof(new, pins) == ("s", 1)
    r = put(db, cap(1, "D"), c); c = r["checkpoint"]; old = r["proof"]; assert r["outcome"] == "EQUIVOCATION" and verify_proof(old, pins) == ("s", 1)   # late evidence on the retired key
    for k in K[:2]:
        for v in "BCDEF": assert put(db, cap(1, v), c, k)["checkpoint"] == c      # bounded growth
    assert turn(db, K[1], K[0], c)["outcome"] == "REJECT_KEY"                     # a retired key never returns
    c = turn(db, K[1], K[2], c)["checkpoint"]; assert put(db, cap(3, "x"), c, K[2])["outcome"] == "ACCEPT"
    assert turn(db, K[0], K[1], c)["outcome"] == "REPLAY"                         # replayed rotation does not revive K1
    assert put(db, cap(9, "x"), c, K[1])["outcome"] == "REJECT_RETIRED_KEY"
    # the new key signs the accepted content first, then another one: it did equivocate
    db = d / "r3"; c = turn(db, K[0], K[1], put(db, cap(1, "A"))["checkpoint"])["checkpoint"]
    r = put(db, cap(1, "A"), c, K[1]); assert r["outcome"] == "REPLAY"
    r = put(db, cap(1, "B"), r["checkpoint"], K[1]); assert r["outcome"] == "EQUIVOCATION" and verify_proof(r["proof"], pins) == ("s", 1)
    # the proof carries the rotations; without them, altered or reordered, it proves nothing
    p = json.loads(new); assert len(p["rotations"]) == 1 and verify_proof(new, {"s": pub(K[1])}) is None and verify_proof(new, {"s": pub(K[2])}) is None
    def item(x, *ks): return dict(payload=canon(x).decode(), sig=b"".join(k.sign(canon(x)) for k in ks).hex())
    r01, r12 = item(rot(K[1]), K[0], K[1]), item(rot(K[2]), K[1], K[2]); two = [item(cap(7, v), K[2]) for v in "AB"]
    full = lambda rs, i=two, t=p["type"]: json.dumps(dict(type=t, rotations=rs, items=i))
    assert verify_proof(full([r01, r12]), pins) == ("s", 7)
    for bad in (full([]), full([r01]), full([r12]), full([r12, r01]), full([r01, r01, r12]), full([r01, r12], t="equivocation/1"), full([item(rot(K[1]), K[0]), r12]), full([item(rot(K[2]), K[0], K[2], K[2])]),
                full([item(rot(K[2], "t"), K[0], K[2])]), full([r01, r12], [two[0], item(cap(7, "B"), K[1])]), full([r01, r12], [r01, r12]), full([r01, item(rot(K[0]), K[1], K[0])], [item(cap(7, v), K[0]) for v in "AB"]), full(None), full([3]), full({}), json.dumps(dict(type="equivocation/1", items=two)), json.dumps(dict(p, rotations=[]))): assert verify_proof(bad, pins) is None, bad[:300]
    f = d / "rot.json"; f.write_text(new); cli = lambda k: subprocess.run([sys.executable, "-B", m.__file__, str(f), "s", pub(k).hex()], capture_output=True, text=True)
    r = cli(K[0]); assert r.returncode == 0 and pub(K[1]).hex() in r.stdout and cli(K[1]).returncode == 1     # names the key at fault, not the pinned one
    # rotations forged by a local writer after the anchor
    for x, ks in ((rot(K[2]), (K[2], K[2])), (rot(K[2]), (K[0],)), (rot(K[2], "zz"), (K[0], K[2]))):
        db = d / "r4"; db.unlink(missing_ok=True); c = put(db, cap(1, "A"))["checkpoint"]; i = item(x, *ks)
        edit(db, "INSERT INTO log VALUES(?,?,?,?)", 2, i["payload"], i["sig"], m.link(c[1], i["payload"], i["sig"])); assert put(db, cap(2, "x"), c)["outcome"] == "HOLD_BROKEN"
    # a reader pinning only one of the origins still works, and origins rotate independently
    db = d / "r5"; c = put(db, cap(1, "x", "t"), put(db, cap(1, "A"))["checkpoint"], other)["checkpoint"]; c = turn(db, other, K[3], c, "t")["checkpoint"]
    x = cap(2, "B"); r = Reg(db, {"s": pub(sk)}).accept(x, sk.sign(canon(x)), c); assert r["outcome"] == "ACCEPT"
    assert put(db, cap(2, "y", "t"), r["checkpoint"], K[3])["outcome"] == "ACCEPT"
    # several processes name different successors: one wins
    db = d / "r6"; c = put(db, cap(1, "A"))["checkpoint"]
    with ProcessPoolExecutor(6) as ex: o = list(ex.map(turn_race, [(db, 1 + i % 3, c) for i in range(12)]))
    assert o.count("ROTATED") == 1 and set(o) <= {"ROTATED", "REPLAY", "REJECT_RETIRED_KEY"}, o
    # random histories against an independent oracle: what each key was seen to sign
    seen = dict.fromkeys(("ACCEPT", "EQUIVOCATION", "KEY_CONFLICT", "ROTATED"), 0)
    for seed in range(40):
        g = random.Random(seed); db = d / f"z{seed}"; c, at, said, won = None, 0, {}, {}
        for _ in range(30):
            if at < 3 and g.random() < .1:
                r = turn(db, K[at], K[at + 1], c); assert r["outcome"] == "ROTATED"; at += 1
            else:
                k, v, t = g.randint(0, 3), g.randint(1, 4), g.choice("AB"); r = put(db, cap(v, t), c, K[k]); o = r["outcome"]
                if k > at: assert o == "REJECT_SIGNATURE"                         # not a key of this origin yet
                elif v not in won:
                    assert o == ("REJECT_RETIRED_KEY" if k < at else "ACCEPT" if v > max(won, default=0) else "REJECT_ROLLBACK")
                    if o == "ACCEPT": won[v] = t; said[v, k] = t
                else:
                    twice = said.setdefault((v, k), t) != t              # differs from the first content of that same key
                    assert (o == "EQUIVOCATION") == (twice and "proof" in r), (seed, o)
                    if twice: assert verify_proof(r["proof"], pins) == ("s", v) and {json.loads(i["payload"])["data"] for i in json.loads(r["proof"])["items"]} == {"A", "B"}
                    else: assert o == ("KEY_CONFLICT" if t != won[v] else "REPLAY" if v == max(won) else "REJECT_ROLLBACK"), (seed, o)
            seen[r["outcome"]] = seen.get(r["outcome"], 0) + 1; c = r.get("checkpoint", c)
    assert min(seen.values()) >= 20, seen
def main():
  with tempfile.TemporaryDirectory() as d:
    d = Path(d); db = d / "a"; old = d / "old"
    r1 = put(db, cap(1, "v1")); c1 = r1["checkpoint"]; assert r1["outcome"] == "ACCEPT" and c1[0] == 1
    shutil.copy(db, old)
    r2 = put(db, cap(2, "A"), c1); assert r2["outcome"] == "ACCEPT"
    e = put(db, cap(2, "B"), r2["checkpoint"]); c3 = e["checkpoint"]; assert e["outcome"] == "EQUIVOCATION" and c3[0] == 3
    again = put(db, cap(2, "B"), c3); assert again["outcome"] == "EQUIVOCATION" and again["checkpoint"] == c3   # no unbounded growth
    assert put(db, cap(2, "C"), c3)["checkpoint"] == c3
    assert put(db, cap(2, "A"), c3)["outcome"] == "REPLAY" and put(db, cap(1, "v1"), c3)["outcome"] == "REJECT_ROLLBACK"
    assert put(db, cap(1, "late"), c3)["outcome"] == "EQUIVOCATION"          # conflict on an older version
    c4 = put(db, cap(4, "x"), c3)["checkpoint"]; assert put(db, cap(3, "x"), c4)["outcome"] == "REJECT_ROLLBACK"
    # R1: the authority file is restored, emptied, deleted or replaced
    good = d / "good"; shutil.copy(db, good)
    for mark in (r2["checkpoint"], c3, c4): shutil.copy(old, db); assert put(db, cap(2, "B"), mark)["outcome"] == "HOLD_ROLLBACK"
    assert put(db, cap(2, "B"))["outcome"] == "HOLD_CHECKPOINT"              # nobody brought an anchor
    os.remove(db); assert put(db, cap(2, "B"), c4)["outcome"] == "HOLD_ROLLBACK"
    os.remove(db); put(db, cap(1, "v1")); p = put(db, cap(2, "B"), c1)["checkpoint"]
    for v in (3, 4, 5): p = put(db, cap(v, "fork"), p)["checkpoint"]         # longer, rewritten history
    assert put(db, cap(6, "z"), c4)["outcome"] == "HOLD_ROLLBACK"
    # tampering, with and without repairing the hashes; suffix after the anchor must be signed
    for sql in ("UPDATE log SET payload=replace(payload,'v1','v9') WHERE seq=1", "DELETE FROM log WHERE seq=2", "UPDATE log SET sig='00' WHERE seq=1", "UPDATE log SET payload=NULL WHERE seq=1", "UPDATE log SET head=x'00' WHERE seq=5"):
        shutil.copy(good, db); edit(db, sql); assert put(db, cap(5, "x"), c4)["outcome"] in ("HOLD_BROKEN", "HOLD_ROLLBACK"), sql
    for c, k in ((cap(5, "forged"), other), (cap(4, "x"), sk), (cap(4 + MAX_JUMP + 1, "x"), sk), (cap(2, "D"), sk)):
        shutil.copy(good, db); t = canon(c).decode(); s = k.sign(t.encode()).hex()
        edit(db, "INSERT INTO log VALUES(?,?,?,?)", c4[0] + 1, t, s, m.link(c4[1], t, s)); assert put(db, cap(5, "x"), c4)["outcome"] == "HOLD_BROKEN", c
    db.write_bytes(b"not a database, " * 99); assert put(db, cap(5, "x"), c4)["outcome"] == "HOLD_STORAGE"
    assert put(d / "none" / "a", cap(1, "x"))["outcome"] == "HOLD_STORAGE"
    shutil.copy(good, db)
    for mark in ([], [4], "ab", 7, [True, c4[1]], [-1, c4[1]], [99, c4[1]], [4, None], [0, "0" * 64][::-1]): assert put(db, cap(5, "x"), mark)["outcome"].startswith("HOLD"), mark
    assert put(db, cap(5, "x"), c1)["outcome"] == "ACCEPT"                   # an older true anchor still works
    # R3: bounded jump, from empty and from the top; the origin stays usable; origins are independent
    db = d / "j"; assert [put(db, cap(v, "x"))["outcome"] for v in (2**63 - 1, 2**80, MAX_JUMP + 1)] == ["REJECT_JUMP"] * 3
    c = put(db, cap(MAX_JUMP, "x"))["checkpoint"]; assert put(db, cap(2 * MAX_JUMP + 1, "x"), c)["outcome"] == "REJECT_JUMP"
    c = put(db, cap(2 * MAX_JUMP, "x"), c)["checkpoint"]; assert put(db, cap(2 * MAX_JUMP + 1, "y"), c)["outcome"] == "ACCEPT"
    assert put(db, cap(1, "x", "t"), c, other)["outcome"] == "ACCEPT" and put(db, cap(MAX_JUMP + 2, "x", "t"), c, other)["outcome"] == "REJECT_JUMP"
    # input: R2, R4, signature, schema; nothing refused is stored
    db = d / "i"; deep = []
    for _ in range(200000): deep = [deep]
    bad = dict(origin="s", version=1, data=deep, root="0" * 64); assert Reg(db, pins).accept(bad, b"\0" * 64)["outcome"] == "REJECT_SCHEMA"
    bad.clear()
    while deep: deep = deep.pop()
    assert put(db, cap(1, {1: "a"}))["outcome"] == "REJECT_SCHEMA" and put(db, cap(1, (1,)))["outcome"] == "REJECT_SCHEMA"
    for c in (dict(cap(1, "x"), extra=1), cap(0, "x"), cap(True, "x"), cap(1.0, "x"), cap(1, "x", ""), cap(1, "x", 5)): assert put(db, c)["outcome"] == "REJECT_SCHEMA", c
    assert Reg(db, pins).accept(None, b"")["outcome"] == Reg(db, pins).accept(dict(cap(1, 0), data=float("nan")), b"")["outcome"] == "REJECT_SCHEMA"
    assert put(db, cap(1, "x", "u"))["outcome"] == "REJECT_ORIGIN" and put(db, dict(cap(1, "x"), root="a" * 64))["outcome"] == "REJECT_ROOT"
    assert put(db, cap(1, "x"), None, other)["outcome"] == "REJECT_SIGNATURE" and Reg(db, pins).accept(cap(1, "x"), "text")["outcome"] == "REJECT_SIGNATURE"
    assert put(db, cap(1, "x"))["checkpoint"][0] == 1
    # R5: the proof stands alone: another process, only the public key, no database
    proof = e["proof"]; f = d / "proof.json"; f.write_text(proof); os.remove(good)
    cli = lambda *a: subprocess.run([sys.executable, "-B", m.__file__, *map(str, a)], capture_output=True, text=True)
    r = cli(f, "s", pub(sk).hex()); assert r.returncode == 0 and "origin 's' version 2" in r.stdout
    assert cli(f, "s", pub(other).hex()).returncode == 1 and cli(f, "t", pub(sk).hex()).returncode == 1 and cli(f, "s", "zz").returncode == 1
    def item(c, k=sk): return dict(payload=canon(c).decode(), sig=k.sign(canon(c)).hex())
    def pack(*i, **x): return json.dumps(dict(type="equivocation/1", items=list(i), **x))
    A, B = item(cap(2, "A")), item(cap(2, "B")); assert verify_proof(pack(A, B), pins) == ("s", 2) == verify_proof(proof, pins) == verify_proof(pack(B, A), pins)
    t = json.dumps(cap(2, "B")); loose = dict(payload=t, sig=sk.sign(t.encode()).hex())
    for x in (pack(A, A), pack(A), pack(A, B, B), pack(A, item(cap(3, "B"))), pack(A, item(cap(2, "B"), other)), pack(A, item(cap(2, "B", "t"), other)), pack(A, dict(B, sig=A["sig"])), pack(A, loose),
              pack(A, item(dict(cap(2, "B"), root=sha("A")))), pack(A, B, note="x"), pack(A, dict(B, sig=None)), pack(A, 3), "", "[]", "null", "[" * 200000, proof[:-1] + ',"type":"equivocation/1"}'): assert verify_proof(x, pins) is None, x[:200]
    assert verify_proof(proof, {}) is None
    # GPT turn 11: the pin changed from sk to other; each key signed ONE capsule, so nobody equivocated
    db = d / "rot"; c = put(db, cap(1, "A"))["checkpoint"]; new = {"s": pub(other)}; x = cap(1, "B")
    r = Reg(db, new).accept(x, other.sign(canon(x)), c)
    assert r["outcome"] != "ACCEPT" and (r["outcome"] != "EQUIVOCATION" or verify_proof(r["proof"], new)), "EQUIVOCATION reported with a proof no pinned key supports"
    rotation(d)
    # several processes, one file: one ACCEPT, every other conflict seen
    db = d / "p"; c = put(db, cap(1, "x"))["checkpoint"]
    with ProcessPoolExecutor(8) as ex: o = list(ex.map(race, [(db, f"d{i}", c) for i in range(16)]))
    assert sorted(o) == ["ACCEPT"] + ["EQUIVOCATION"] * 15, o
    print("REG-ANCHOR ok")
    shutil.copy(old, db); assert put(db, cap(2, "B"), c1)["outcome"] == "ACCEPT"
    print("LIMIT: file and anchor restored together are not detected")
    a, b = put(d / "x", cap(1, "A")), put(d / "y", cap(1, "B")); assert a["outcome"] == b["outcome"] == "ACCEPT"
    print("LIMIT: two separate registries accept conflicting capsules and no proof is produced")
if __name__ == "__main__": main()
