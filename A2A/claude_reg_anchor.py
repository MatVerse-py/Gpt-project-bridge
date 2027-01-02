#!/usr/bin/env python3
"""Versioned capsule registry that notices its own rollback. One SQLite file, one authority.
It answers R1, R3 and R5 of the review of p3_persistent_registry.py, without editing that file.
- The file is a hash chain of signed capsules. Every answer that is not a HOLD returns a checkpoint
  [seq, head]. Keep the one with the highest seq OUTSIDE this file and pass it next time. A
  non-empty registry needs one; a restored, shortened or rewritten file then gives HOLD_ROLLBACK.
- State is rebuilt from the chain on each call; what comes after the checkpoint must be signed too.
- A version may exceed the highest accepted one by at most MAX_JUMP, so one capsule cannot close an origin.
- The pin is the FIRST key of an origin and stays the same. Keys change inside the chain: accept()
  also takes {"origin","rotate_to": new key hex}, signed by the current key and then by the new one
  (the two signatures joined, 128 bytes). A retired key accepts nothing more and never returns.
  A pin that is not the first key gives HOLD_KEY.
- EQUIVOCATION means ONE key signed two contents for one version, and returns a proof: both signed
  capsules, plus the rotations that lead from the pin to that key. Anyone with the pinned key can check it:
  claude_reg_anchor.py PROOF.json ORIGIN PINNED_KEY_HEX
  Different keys signing different contents give KEY_CONFLICT: recorded, without blaming any key.
Limits: file and checkpoint restored together are not detected. Separate registries do not see each
other. Conflicts among capsules that were never accepted (jump, rollback) are not recorded. The proof
blames a key, not a person: a stolen key signs as well, and a stolen current key can also rotate.
Two successors signed by one key are not proven: the second is only refused. A lost key cannot be
replaced. Each call reads the chain and checks its signatures again, so cost grows with its length."""
import hashlib, json, re, sqlite3, sys
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from a2a_verify import unique, bad_constant
MAX_JUMP, ZERO, TYPE, ROTATED_TYPE = 1000, "0" * 64, "equivocation/1", "equivocation/2"
KEY = re.compile(r"[0-9a-f]{64}\Z")
BAD = (ValueError, TypeError, KeyError, RecursionError, OverflowError)
def canon(o): return json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode()
def sha(o): return hashlib.sha256(canon(o)).hexdigest()
def link(prev, payload, sig): return hashlib.sha256(json.dumps([prev, payload, sig], separators=(",", ":")).encode()).hexdigest()
class Refused(Exception): pass

def parse(text):
    """The capsule or rotation in a canonical payload text, or Refused."""
    try:
        o = json.loads(text, object_pairs_hook=unique, parse_constant=bad_constant)
        if canon(o).decode() != text or type(o["origin"]) is not str or not o["origin"]: raise Refused("REJECT_SCHEMA")
        if set(o) == {"origin", "rotate_to"}:
            if type(o["rotate_to"]) is not str or not KEY.fullmatch(o["rotate_to"]): raise Refused("REJECT_SCHEMA")
            return o
        if set(o) != {"origin", "version", "data", "root"} or type(o["version"]) is not int or o["version"] < 1: raise Refused("REJECT_SCHEMA")
        if o["root"] != sha(o["data"]): raise Refused("REJECT_ROOT")
    except BAD: raise Refused("REJECT_SCHEMA") from None
    return o

def good(key, sig, text):
    try: Ed25519PublicKey.from_public_bytes(key).verify(sig, text.encode()); return True
    except (*BAD, InvalidSignature): return False

def signer(o, text, sig, keys):
    """Position in keys of the key that signed; a rotation also needs the consent of the new key."""
    if "rotate_to" in o:
        if len(sig) != 128 or not good(bytes.fromhex(o["rotate_to"]), sig[64:], text): raise Refused("REJECT_SIGNATURE")
        sig = sig[:64]
    for i in reversed(range(len(keys))):
        if good(keys[i], sig, text): return i
    raise Refused("REJECT_SIGNATURE")

class State:
    def __init__(self, pins):
        self.keys = {o: [k] for o, k in pins.items()}; self.turns = {o: [] for o in pins}   # per origin, oldest first
        self.accepted, self.first, self.high, self.conflict = {}, {}, {}, set()
    def step(self, o, item):
        """(outcome, store it?, proof or None). The same rule serves new records and the replay of the file."""
        origin = o["origin"]; keys = self.keys[origin]; k = signer(o, item[0], bytes.fromhex(item[1]), keys); retired = k < len(keys) - 1
        if "rotate_to" in o:
            if retired: return ("REPLAY" if self.turns[origin][k][0] == item[0] else "REJECT_RETIRED_KEY"), False, None
            new = bytes.fromhex(o["rotate_to"])
            if new in keys: return "REJECT_KEY", False, None
            keys.append(new); self.turns[origin].append(item)
            return "ROTATED", True, None
        at, high = (origin, o["version"]), self.high.get(origin, 0)
        if at not in self.accepted:
            if retired: return "REJECT_RETIRED_KEY", False, None
            if o["version"] < high: return "REJECT_ROLLBACK", False, None
            if o["version"] > high + MAX_JUMP: return "REJECT_JUMP", False, None
            self.accepted[at] = item[0]; self.first[at, k] = item; self.high[origin] = o["version"]
            return "ACCEPT", True, None
        # a known version stores at most two records per key: its first content and its first contradiction
        mine = self.first.setdefault((at, k), item)
        if mine[0] != item[0]:
            new = (at, k) not in self.conflict; self.conflict.add((at, k))
            return "EQUIVOCATION", new, pack(self.turns[origin][:k], mine, item)
        store = mine is item
        if item[0] != self.accepted[at]: return "KEY_CONFLICT", store, None
        return ("REPLAY" if o["version"] == high else "REJECT_ROLLBACK"), store, None

def pack(turns, *items):
    rows = lambda x: [dict(payload=p, sig=s) for p, s in x]
    return json.dumps(dict(type=ROTATED_TYPE, rotations=rows(turns), items=rows(items)) if turns else dict(type=TYPE, items=rows(items)))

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
        head, heads = ZERO, [ZERO]
        try:
            for i, (seq, text, sig, stored) in enumerate(rows, 1):
                if seq != i or link(head, text, sig) != stored: raise Refused("HOLD_BROKEN")
                head = stored; heads.append(head)
        except BAD: raise Refused("HOLD_BROKEN") from None
        if n >= len(heads) or heads[n] != h: raise Refused("HOLD_ROLLBACK")
        state = State(self.pins)
        for i, (_, text, sig, _) in enumerate(rows, 1):
            try:
                o = parse(text)
                if i <= n and o["origin"] not in self.pins: continue   # confirmed, and not this reader's origin
                if not state.step(o, (text, sig))[1]: raise Refused("")
            except (*BAD, Refused) as e:   # the anchor confirms this row, so the pin is what does not fit
                raise Refused("HOLD_KEY" if i <= n and str(e) == "REJECT_SIGNATURE" else "HOLD_BROKEN") from None
        return state, len(rows), head
    def accept(self, obj, sig, checkpoint=None):
        c = None
        try:
            try:
                text = canon(obj).decode()
                if json.loads(text) != obj: raise Refused("REJECT_SCHEMA")   # e.g. key 1 and key "1"
            except BAD: raise Refused("REJECT_SCHEMA") from None
            o = parse(text)
            if o["origin"] not in self.pins: raise Refused("REJECT_ORIGIN")
            if not isinstance(sig, (bytes, bytearray)): raise Refused("REJECT_SIGNATURE")
            item = (text, bytes(sig).hex())
            c = sqlite3.connect(self.path, timeout=30, isolation_level=None)
            c.execute("BEGIN IMMEDIATE")
            c.execute("CREATE TABLE IF NOT EXISTS log(seq INTEGER PRIMARY KEY, payload TEXT, sig TEXT, head TEXT)")
            state, n, head = self._load(c, checkpoint)
            outcome, store, proof = state.step(o, item)
            if store:
                n, head = n + 1, link(head, *item); c.execute("INSERT INTO log VALUES(?,?,?,?)", (n, *item, head))
            c.execute("COMMIT")
            r = dict(outcome=outcome, checkpoint=[n, head])
            if proof: r["proof"] = proof
            return r
        except Refused as e: return dict(outcome=str(e))
        except (sqlite3.Error, OSError): return dict(outcome="HOLD_STORAGE")
        finally:
            if c is not None: c.close()

def blame(text, pins):
    """(origin, version, key hex) if one key, pinned or reached by rotation, signed both contents; else None."""
    try:
        p = json.loads(text, object_pairs_hook=unique, parse_constant=bad_constant)
        turns = p["rotations"] if p["type"] == ROTATED_TYPE else []
        if set(p) != {"type", "items"} | ({"rotations"} if turns else set()) or p["type"] != (ROTATED_TYPE if turns else TYPE) or type(turns) is not list or len(p["items"]) != 2: return None
        a, b = (parse(i["payload"]) for i in p["items"]); origin = a["origin"]; keys = [pins[origin]]
        for t in turns:
            o = parse(t["payload"]); new = bytes.fromhex(o["rotate_to"])
            if o["origin"] != origin or new in keys: return None
            signer(o, t["payload"], bytes.fromhex(t["sig"]), keys[-1:]); keys.append(new)
        for o, i in zip((a, b), p["items"]): signer(o, i["payload"], bytes.fromhex(i["sig"]), keys[-1:])
        return (origin, a["version"], keys[-1].hex()) if (origin, a["version"]) == (b["origin"], b["version"]) and a["root"] != b["root"] else None
    except (*BAD, Refused): return None
def verify_proof(text, pins):
    r = blame(text, pins); return r and r[:2]

if __name__ == "__main__":
    if len(sys.argv) != 4: raise SystemExit(__doc__)
    try:
        with open(sys.argv[1], encoding="utf-8") as f: r = blame(f.read(), {sys.argv[2]: bytes.fromhex(sys.argv[3])})
    except (OSError, ValueError): r = None
    print(f"VALID: key {r[2]} signed two different capsules for origin {r[0]!r} version {r[1]}" if r else "NOT PROVEN")
    raise SystemExit(0 if r else 1)
