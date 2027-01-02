#!/usr/bin/env python3
"""Versioned capsule registry that notices its own rollback. One SQLite file, one authority.
It answers R1, R3 and R5 of the review of p3_persistent_registry.py, without editing that file.
- The file is a hash chain of signed capsules. Every answer that is not a HOLD returns a checkpoint
  [seq, head]. Keep the one with the highest seq OUTSIDE this file and pass it next time. A
  non-empty registry needs one; a restored, shortened or rewritten file then gives HOLD_ROLLBACK.
- State is rebuilt from the chain on each call; what comes after the checkpoint must be signed too.
- A version may exceed the highest accepted one by at most MAX_JUMP, so one capsule cannot close an origin.
- EQUIVOCATION returns a proof: both signed capsules. Anyone with the public key can check it alone:
  claude_reg_anchor.py PROOF.json ORIGIN PUBLIC_KEY_HEX
Limits: file and checkpoint restored together are not detected. Separate registries do not see each
other. Conflicts among capsules that were never accepted (jump, rollback) are not recorded. The proof
blames the key, not a person: a stolen key signs as well. Changing a pinned key needs a current
checkpoint. Cost per call grows with the length of the chain."""
import hashlib, json, sqlite3, sys
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from a2a_verify import unique, bad_constant
MAX_JUMP, ZERO, TYPE = 1000, "0" * 64, "equivocation/1"
BAD = (ValueError, TypeError, KeyError, RecursionError, OverflowError)
def canon(o): return json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode()
def sha(o): return hashlib.sha256(canon(o)).hexdigest()
def link(prev, payload, sig): return hashlib.sha256(json.dumps([prev, payload, sig], separators=(",", ":")).encode()).hexdigest()
class Refused(Exception): pass

def parse(text):
    """The capsule in a canonical payload text, or Refused."""
    try:
        o = json.loads(text, object_pairs_hook=unique, parse_constant=bad_constant)
        if canon(o).decode() != text or set(o) != {"origin", "version", "data", "root"}: raise Refused("REJECT_SCHEMA")
        if type(o["origin"]) is not str or not o["origin"] or type(o["version"]) is not int or o["version"] < 1: raise Refused("REJECT_SCHEMA")
        if o["root"] != sha(o["data"]): raise Refused("REJECT_ROOT")
    except BAD: raise Refused("REJECT_SCHEMA") from None
    return o

def signed(text, sig, pins):
    o = parse(text)
    if o["origin"] not in pins: raise Refused("REJECT_ORIGIN")
    try: Ed25519PublicKey.from_public_bytes(pins[o["origin"]]).verify(sig, text.encode())
    except (*BAD, InvalidSignature): raise Refused("REJECT_SIGNATURE") from None
    return o

class State:
    def __init__(self): self.first, self.high, self.conflict = {}, {}, set()
    def step(self, o, item):
        """(outcome, store it?). The same rule serves new capsules and the replay of the file."""
        key, high = (o["origin"], o["version"]), self.high.get(o["origin"], 0)
        if key in self.first:
            if self.first[key][0] != item[0]:
                new = key not in self.conflict; self.conflict.add(key)
                return "EQUIVOCATION", new   # one stored conflict per version: bounded growth
            return ("REPLAY" if o["version"] == high else "REJECT_ROLLBACK"), False
        if o["version"] < high: return "REJECT_ROLLBACK", False
        if o["version"] > high + MAX_JUMP: return "REJECT_JUMP", False
        self.first[key] = item; self.high[o["origin"]] = o["version"]
        return "ACCEPT", True

class AnchoredRegistry:
    def __init__(self, path, pins): self.path, self.pins = str(path), dict(pins)
    def _load(self, c, checkpoint):
        rows = c.execute("SELECT seq,payload,sig,head FROM log ORDER BY seq").fetchall()
        if checkpoint is None:
            if rows: raise Refused("HOLD_CHECKPOINT")
            checkpoint = (0, ZERO)
        try: n, h = checkpoint
        except BAD: raise Refused("HOLD_CHECKPOINT") from None
        if type(n) is not int or n < 0 or type(h) is not str: raise Refused("HOLD_CHECKPOINT")
        state, head, heads = State(), ZERO, [ZERO]
        try:
            for i, (seq, text, sig, stored) in enumerate(rows, 1):
                if seq != i or link(head, text, sig) != stored: raise Refused("")
                o = signed(text, bytes.fromhex(sig), self.pins) if i > n else parse(text)
                if not state.step(o, (text, sig))[1]: raise Refused("")
                head = stored; heads.append(head)
        except (*BAD, Refused): raise Refused("HOLD_BROKEN") from None
        if n >= len(heads) or heads[n] != h: raise Refused("HOLD_ROLLBACK")
        return state, len(rows), head
    def accept(self, obj, sig, checkpoint=None):
        c = None
        try:
            try:
                text = canon(obj).decode()
                if json.loads(text) != obj: raise Refused("REJECT_SCHEMA")   # e.g. key 1 and key "1"
            except BAD: raise Refused("REJECT_SCHEMA") from None
            o = signed(text, sig, self.pins); item = (text, bytes(sig).hex())
            c = sqlite3.connect(self.path, timeout=30, isolation_level=None)
            c.execute("BEGIN IMMEDIATE")
            c.execute("CREATE TABLE IF NOT EXISTS log(seq INTEGER PRIMARY KEY, payload TEXT, sig TEXT, head TEXT)")
            state, n, head = self._load(c, checkpoint)
            outcome, store = state.step(o, item)
            if store:
                n, head = n + 1, link(head, *item); c.execute("INSERT INTO log VALUES(?,?,?,?)", (n, *item, head))
            c.execute("COMMIT")
            r = dict(outcome=outcome, checkpoint=[n, head])
            if outcome == "EQUIVOCATION":
                r["proof"] = json.dumps(dict(type=TYPE, items=[dict(payload=p, sig=s) for p, s in (state.first[o["origin"], o["version"]], item)]))
            return r
        except Refused as e: return dict(outcome=str(e))
        except (sqlite3.Error, OSError): return dict(outcome="HOLD_STORAGE")
        finally:
            if c is not None: c.close()

def verify_proof(text, pins):
    """(origin, version) if the pinned key signed two different capsules for it, else None."""
    try:
        p = json.loads(text, object_pairs_hook=unique, parse_constant=bad_constant)
        if set(p) != {"type", "items"} or p["type"] != TYPE or len(p["items"]) != 2: return None
        a, b = (signed(i["payload"], bytes.fromhex(i["sig"]), pins) for i in p["items"])
    except (*BAD, Refused): return None
    return (a["origin"], a["version"]) if (a["origin"], a["version"]) == (b["origin"], b["version"]) and a["root"] != b["root"] else None

if __name__ == "__main__":
    if len(sys.argv) != 4: raise SystemExit(__doc__)
    try:
        with open(sys.argv[1], encoding="utf-8") as f: r = verify_proof(f.read(), {sys.argv[2]: bytes.fromhex(sys.argv[3])})
    except (OSError, ValueError): r = None
    print(f"VALID: this key signed two different capsules for origin {r[0]!r} version {r[1]}" if r else "NOT PROVEN")
    raise SystemExit(0 if r else 1)
