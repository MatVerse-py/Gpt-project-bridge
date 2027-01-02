"""Check REG-ANCHOR: R1 (old file restored), R3 (version ceiling), R5 (proof for a third party), plus R2 and R4.
Synthetic keys and data only. The last lines SHOW limits that remain."""
import json, os, shutil, sqlite3, subprocess, sys, tempfile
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
