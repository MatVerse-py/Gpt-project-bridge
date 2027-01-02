#!/usr/bin/env python3
"""Registry that keeps what it refuses, and a merge that uses it. Built on claude_reg_anchor.py and
claude_reg_merge.py, which are unchanged.
KeepingRegistry(path, pins).accept(capsule, signature, checkpoint) answers exactly like AnchoredRegistry:
same outcomes, same log. In addition
- a capsule or rotation with a VALID signature that is refused (rollback, jump, retired key, key already
  used) is kept in a second table of the same file, "refused", a hash chain of its own. It never
  enters the log, so it gives no version and no key;
- if the same key had already signed something else for that version, or named another successor, the
  answer carries the proof, even when the outcome is ACCEPT or a refusal;
- once something was kept the checkpoint has four parts: [log seq, log head, evidence seq, evidence head].
  Keep all four outside the file: removed evidence then gives HOLD_ROLLBACK. An older checkpoint still
  works, but, as in the log, what was removed after it is not noticed;
- per origin at most MAX_KEPT items and MAX_BYTES of text; the last RESERVE items and quarter of the bytes
  are only for contradictions. What does not fit is dropped: the answer says "evidence_dropped": true and
  one notice per origin stays in the evidence chain.
merge(sources, pins) is the merge of claude_reg_merge.py plus the evidence, and "evidence_dropped", the
origins where something was lost: for them "no proof" does not mean "no contradiction".
  claude_reg_refused.py PINS.json FILE MARK FILE MARK [FILE MARK ...]    MARK: the checkpoint joined by ":"
Proofs have the old formats: claude_reg_merge.py --verify PROOF.json ORIGIN PINNED_KEY_HEX
Old files open here with their two-part checkpoint (it says nothing about evidence), and the old tools read new files with the first two parts.
Limits: who fills the room first hides what comes later, and only the notice remains. The old registry, used
on the same file, keeps nothing. A file without evidence is read as complete: it may come from the old registry.
Evidence added by a local writer counts if it is really signed; a false notice added after the checkpoint is
believed. Each call checks the kept signatures again."""
import json, sqlite3, sys
from pathlib import Path
from a2a_verify import unique
from claude_reg_anchor import BAD, ZERO, AnchoredRegistry, Refused, canon, link, pack, parse, signer
from claude_reg_merge import FORK, Rows
MAX_KEPT, RESERVE, MAX_BYTES = 256, 16, 1 << 20
COLUMNS = "(seq INTEGER PRIMARY KEY, payload TEXT, sig TEXT, head TEXT)"

def split(mark):
    """Log checkpoint and evidence checkpoint; either may be None."""
    if mark is None: return None, None
    if type(mark) not in (list, tuple) or len(mark) not in (2, 4): raise Refused("HOLD_CHECKPOINT")
    return tuple(mark[:2]), tuple(mark[2:]) or None
def read(c):
    if not c.execute("SELECT 1 FROM sqlite_master WHERE name='refused'").fetchone(): return []
    return c.execute("SELECT seq,payload,sig,head FROM refused ORDER BY seq").fetchall()
def notice(origin): return canon(dict(dropped=True, origin=origin)).decode()
def proof(o, turns, a, b):
    """The two formats that already have a verifier."""
    if "rotate_to" not in o: return pack(turns, a, b)
    rows = lambda x: [dict(payload=p, sig=s) for p, s in x]
    return json.dumps(dict(type=FORK, rotations=rows(turns), items=rows((a, b))))

class Evidence:
    """The refused table, verified: its chain, its checkpoint, and every signature of a pinned origin."""
    def __init__(self, rows, mark, state):
        n, h = mark or (0, ZERO)   # an older checkpoint, from before any evidence, confirms none of it
        if type(n) is not int or n < 0 or type(h) is not str: raise Refused("HOLD_CHECKPOINT")
        heads = [ZERO]
        try:
            for i, (seq, text, sig, stored) in enumerate(rows, 1):
                if seq != i or link(heads[-1], text, sig) != stored: raise Refused("HOLD_BROKEN")
                heads.append(stored)
        except BAD: raise Refused("HOLD_BROKEN") from None
        if n >= len(heads) or heads[n] != h: raise Refused("HOLD_ROLLBACK")
        self.n, self.head, self.items, self.at, self.size, self.dropped, self.unpinned = len(rows), heads[-1], [], {}, {}, set(), set()
        for i, (_, text, sig, _) in enumerate(rows, 1):
            try:
                origin = json.loads(text, object_pairs_hook=unique)["origin"]
                if text == notice(origin) and sig == "" and origin not in self.dropped and (i <= n or origin in state.keys): self.dropped.add(origin); continue
                o = parse(text)
                if origin not in state.keys:
                    if i > n: raise Refused("")
                    self.unpinned.add(origin); continue   # confirmed, and not this reader's origin
                self.add(o, signer(o, text, bytes.fromhex(sig), state.keys[origin]), (text, sig))
            except (*BAD, Refused) as e: raise Refused("HOLD_KEY" if i <= n and (str(e) == "REJECT_SIGNATURE" or type(sig) is not str) else "HOLD_BROKEN") from None
    def add(self, o, k, item):
        self.items.append((o, k, item)); self.at.setdefault((o["origin"], o.get("version"), k), []).append(item)
        count, size = self.size.get(o["origin"], (0, 0)); self.size[o["origin"]] = count + 1, size + len(item[0])
    def room(self, origin, text, contradicts):
        count, size = self.size.get(origin, (0, 0))
        return count < MAX_KEPT - (0 if contradicts else RESERVE) and size + len(text) <= MAX_BYTES - (0 if contradicts else MAX_BYTES // 4)

class KeepingRegistry(AnchoredRegistry):
    def accept(self, obj, sig, checkpoint=None):
        c = None
        try:
            try:
                text = canon(obj).decode()
                if json.loads(text) != obj: raise Refused("REJECT_SCHEMA")
            except BAD: raise Refused("REJECT_SCHEMA") from None
            o = parse(text); origin = o["origin"]
            if origin not in self.pins: raise Refused("REJECT_ORIGIN")
            if not isinstance(sig, (bytes, bytearray)): raise Refused("REJECT_SIGNATURE")
            item = (text, bytes(sig).hex()); mark, kept = split(checkpoint)
            c = sqlite3.connect(self.path, timeout=30, isolation_level=None)
            c.execute("BEGIN IMMEDIATE"); c.execute("CREATE TABLE IF NOT EXISTS log" + COLUMNS)
            state, n, head = self._load(c, mark); ev = Evidence(read(c), kept, state)
            outcome, store, shown = state.step(o, item)
            if store: n, head = n + 1, link(head, *item); c.execute("INSERT INTO log VALUES(?,?,?,?)", (n, *item, head))
            keys, turns = state.keys[origin], state.turns[origin]; k = signer(o, text, bytes(sig), keys); version = o.get("version")
            # what this key had already said at this place: in the log, then among the refused
            log = turns[k] if version is None and k < len(turns) else state.first.get(((origin, version), k))
            said = [log] * (log is not None) + ev.at.get((origin, version, k), [])
            differs = next((x for x in said if x[0] != text), None); lost = False
            if shown is None and differs: shown = proof(o, turns[:k], differs, item)
            # two different contents per key and version are enough for a proof; more would only take room
            if outcome.startswith("REJECT_") and text not in (x[0] for x in said) and len({x[0] for x in said}) < 2:
                lost = not ev.room(origin, text, differs)
                row = (notice(origin), "") if lost else item
                if not lost or origin not in ev.dropped:
                    c.execute("CREATE TABLE IF NOT EXISTS refused" + COLUMNS)
                    ev.n, ev.head = ev.n + 1, link(ev.head, *row); c.execute("INSERT INTO refused VALUES(?,?,?,?)", (ev.n, *row, ev.head))
            c.execute("COMMIT")
            r = dict(outcome=outcome, checkpoint=[n, head] + ([ev.n, ev.head] if ev.n else []))
            if shown: r["proof"] = shown
            if lost: r["evidence_dropped"] = True
            return r
        except Refused as e: return dict(outcome=str(e))
        except (sqlite3.Error, OSError): return dict(outcome="HOLD_STORAGE")
        finally:
            if c is not None: c.close()

def load(path, pins, checkpoint):
    """Both tables of one file, read once, verified. Never writes, not even side files."""
    try:
        with open(path, "rb") as f:
            if f.read(20)[18:] != b"\1\1": raise Refused("HOLD_STORAGE")   # empty, not SQLite, or WAL mode
        c = sqlite3.connect(Path(path).absolute().as_uri() + "?mode=ro", uri=True, timeout=10, isolation_level=None)
        try: c.execute("BEGIN"); rows = c.execute("SELECT seq,payload,sig,head FROM log ORDER BY seq").fetchall(); more = read(c)
        finally: c.close()
    except (sqlite3.Error, OSError, ValueError): raise Refused("HOLD_STORAGE") from None
    mark, kept = split(checkpoint); state, n, head = AnchoredRegistry(path, pins)._load(Rows(rows), mark); ev = Evidence(more, kept, state)
    return rows, state, ev, [n, head] + ([ev.n, ev.head] if ev.n else [])

def merge(sources, pins):
    sources = list(sources)
    if len(sources) < 2: return dict(outcome="REFUSED", refused=[["", "HOLD_INPUT"]])
    loaded, refused = [], []
    for path, checkpoint in sources:
        try: loaded.append((str(path), *load(path, pins, checkpoint)))
        except Refused as e: refused.append([str(path), str(e)])
    if refused: return dict(outcome="REFUSED", refused=sorted(refused, key=lambda x: x[::-1]))
    said, way, unpinned, dropped = {}, {}, set(), set()
    for _, rows, state, ev, _ in loaded:
        unpinned |= ev.unpinned; dropped |= ev.dropped; items = list(ev.items)
        for _, text, sig, _ in rows:
            o = parse(text)
            if o["origin"] in pins: items.append((o, signer(o, text, bytes.fromhex(sig), state.keys[o["origin"]]), (text, sig)))
            else: unpinned.add(o["origin"])
        for o, k, (text, sig) in items:   # only the log gives keys, so the way to a key is always in the log
            origin = o["origin"]; key = state.keys[origin][k].hex(); path = [(t, s.lower()) for t, s in state.turns[origin][:k]]; at = origin, key
            way[at] = min(way.get(at, path), path, key=lambda p: (len(p), p))
            d = said.setdefault((origin, o.get("version"), key), {}); d[text] = min(sig.lower(), d.get(text, sig.lower()))   # a text can have many valid signatures
    proofs, contents = [], {}
    for (origin, version, key), d in said.items():
        if version is not None: contents.setdefault((origin, version), []).append(set(d))
        if len(d) > 1: proofs.append(proof({} if version is not None else {"rotate_to": 0}, way[origin, key], *sorted(d.items())[:2]))
    return dict(outcome="MERGED", proofs=sorted(proofs), key_conflicts=sorted([*at] for at, who in contents.items() if len(who) > 1 and len(set().union(*who)) > 1),
                unexamined_origins=sorted(unpinned), sources=sorted([x[0], *x[4]] for x in loaded), evidence_dropped=sorted(dropped))

def main(a):
    try:
        if len(a) < 5 or len(a) % 2 != 1: raise ValueError
        with open(a[0], encoding="utf-8") as f: pins = {o: bytes.fromhex(k) for o, k in json.loads(f.read(), object_pairs_hook=unique).items()}
        sources = []
        for i in range(1, len(a), 2):
            m = a[i + 1].split(":")
            if len(m) not in (2, 4): raise ValueError
            sources.append((a[i], [int(x) if j % 2 == 0 else x for j, x in enumerate(m)]))
    except (OSError, ValueError, TypeError, AttributeError): print(__doc__, file=sys.stderr); return 2
    r = merge(sources, pins); print(json.dumps(r)); return 0 if r["outcome"] == "MERGED" else 1
if __name__ == "__main__": raise SystemExit(main(sys.argv[1:]))
