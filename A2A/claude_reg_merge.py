#!/usr/bin/env python3
"""Join registries made by claude_reg_anchor.py and prove what no single one could see. Read-only.
merge(sources, pins): sources is a list of (file, checkpoint), each checkpoint kept outside its file.
The result does not depend on the order of the sources. It holds
- proofs, one per key and version (EQUIVOCATION: one key signed two contents for one version) and one
  per key that named two successors (ROTATION_FORK). Anyone with the pinned key can check them;
- key_conflicts: versions where DIFFERENT keys signed different contents. Recorded, nobody blamed;
- unexamined_origins: present in a file, without a pin, so their signatures were not checked;
- sources: the current checkpoint of each file, to be kept.
If any input is tampered with, unsigned, rolled back or unreadable, the whole merge is REFUSED and
every bad input is named: a partial answer could pass for "no conflict".
  claude_reg_merge.py PINS.json FILE SEQ HASH FILE SEQ HASH [FILE SEQ HASH ...]    PINS: {"origin": "key hex"}
  claude_reg_merge.py --verify PROOF.json ORIGIN PINNED_KEY_HEX
Limits: it sees only what the registries kept: a capsule refused for rollback or jump left no trace.
A file whose owner hides records and hands over a matching checkpoint looks complete. A key that
goes on signing after it was rotated elsewhere is a key conflict, not a proof. All files must start
from the same pinned key. A proof blames a key, not a person. It proves the past; it does not choose
which content is right, nor write a joined registry."""
import json, sqlite3, sys
from pathlib import Path
from a2a_verify import unique, bad_constant
from claude_reg_anchor import BAD, AnchoredRegistry, Refused, blame, pack, parse, signer
FORK = "rotation-fork/1"

class Rows:
    """Rows already read, given to the registry's own verification: one read, one snapshot."""
    def __init__(self, rows): self.rows = rows
    def execute(self, _): return self
    def fetchall(self): return self.rows

def load(path, pins, checkpoint):
    """Rows, length and head of one verified registry, or Refused. Never writes, not even side files."""
    try:
        with open(path, "rb") as f:
            if f.read(20)[18:] != b"\1\1": raise Refused("HOLD_STORAGE")   # empty, not SQLite, or WAL mode
        c = sqlite3.connect(Path(path).absolute().as_uri() + "?mode=ro", uri=True, timeout=10)
        try: rows = c.execute("SELECT seq,payload,sig,head FROM log ORDER BY seq").fetchall()
        finally: c.close()
    except (sqlite3.Error, OSError, ValueError): raise Refused("HOLD_STORAGE") from None
    _, n, head = AnchoredRegistry(path, pins)._load(Rows(rows), checkpoint)
    return rows, n, head

def merge(sources, pins):
    sources = list(sources)
    if len(sources) < 2: return dict(outcome="REFUSED", refused=[["", "HOLD_INPUT"]])
    loaded, refused = [], []
    for path, checkpoint in sources:
        try: loaded.append((str(path), *load(path, pins, checkpoint)))
        except Refused as e: refused.append([str(path), str(e)])
    if refused: return dict(outcome="REFUSED", refused=sorted(refused, key=lambda x: x[::-1]))
    said, named, way, unpinned = {}, {}, {}, set()
    def note(where, at, text, sig): d = where.setdefault(at, {}); d[text] = min(sig, d.get(text, sig))   # a text can have many valid signatures
    for _, rows, _, _ in loaded:
        keys, turns = {o: [k] for o, k in pins.items()}, {o: [] for o in pins}
        for _, text, sig, _ in rows:
            o = parse(text); origin = o["origin"]
            if origin not in pins: unpinned.add(origin); continue
            sig = bytes.fromhex(sig); k = signer(o, text, sig, keys[origin]); key = keys[origin][k].hex()
            path = turns[origin][:k]; at = origin, key
            way[at] = min(way.get(at, path), path, key=lambda p: (len(p), p))   # one way from the pin to this key
            if "rotate_to" in o:
                note(named, at, text, sig.hex()); keys[origin].append(bytes.fromhex(o["rotate_to"])); turns[origin].append((text, sig.hex()))
            else: note(said, (origin, o["version"], key), text, sig.hex())
    proofs, contents = [], {}
    for (origin, version, key), d in said.items():
        who = contents.setdefault((origin, version), {}); who[key] = set(d)
        if len(d) > 1: proofs.append(pack(way[origin, key], *sorted(d.items())[:2]))
    for at, d in named.items():
        if len(d) > 1:
            rows = lambda x: [dict(payload=p, sig=s) for p, s in x]
            proofs.append(json.dumps(dict(type=FORK, rotations=rows(way[at]), items=rows(sorted(d.items())[:2]))))
    return dict(outcome="MERGED", proofs=sorted(proofs), key_conflicts=sorted([*at] for at, who in contents.items() if len(who) > 1 and len(set().union(*who.values())) > 1),
                unexamined_origins=sorted(unpinned), sources=sorted([p, n, h] for p, _, n, h in loaded))

def verify(text, pins):
    """(kind, origin, version or None, key hex) for a valid proof of either kind, else None."""
    r = blame(text, pins)
    if r: return ("EQUIVOCATION", *r)
    try:
        p = json.loads(text, object_pairs_hook=unique, parse_constant=bad_constant)
        if set(p) != {"type", "rotations", "items"} or p["type"] != FORK or type(p["rotations"]) is not list or len(p["items"]) != 2: return None
        a, b = (parse(i["payload"]) for i in p["items"]); origin = a["origin"]; keys = [pins[origin]]
        if b["origin"] != origin or a["rotate_to"] == b["rotate_to"]: return None
        for t in p["rotations"]:
            o = parse(t["payload"]); new = bytes.fromhex(o["rotate_to"])
            if o["origin"] != origin or new in keys: return None
            signer(o, t["payload"], bytes.fromhex(t["sig"]), keys[-1:]); keys.append(new)
        for o, i in zip((a, b), p["items"]): signer(o, i["payload"], bytes.fromhex(i["sig"]), keys[-1:])
        return "ROTATION_FORK", origin, None, keys[-1].hex()
    except (*BAD, Refused): return None

def main(a):
    try:
        if len(a) == 4 and a[0] == "--verify":
            with open(a[1], encoding="utf-8") as f: r = verify(f.read(), {a[2]: bytes.fromhex(a[3])})
            what = r and ("named two successors" if r[2] is None else f"signed two different capsules for version {r[2]}")
            print(f"VALID {r[0]}: key {r[3]} {what}, origin {r[1]!r}" if r else "NOT PROVEN"); return 0 if r else 1
        if len(a) < 7 or len(a) % 3 != 1: raise ValueError
        with open(a[0], encoding="utf-8") as f: pins = {o: bytes.fromhex(k) for o, k in json.loads(f.read(), object_pairs_hook=unique).items()}
        sources = [(a[i], (int(a[i + 1]), a[i + 2])) for i in range(1, len(a), 3)]
    except (OSError, ValueError, TypeError, AttributeError): raise SystemExit(__doc__)
    r = merge(sources, pins); print(json.dumps(r)); return 0 if r["outcome"] == "MERGED" else 1
if __name__ == "__main__": raise SystemExit(main(sys.argv[1:]))
