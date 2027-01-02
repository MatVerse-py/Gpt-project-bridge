#!/usr/bin/env python3
"""Guard in front of captals_economic_gate.evaluate, without editing it. Never authorizes spending.
- strict JSON; each YYYY-MM period evaluated once;
- cash already proposed in an open period is not proposed again, until that period is closed;
- append-only hash chain. Every result returns a checkpoint: store it OUTSIDE this file and pass
  it next time. A non-empty state needs one. An older or replaced file then fails;
- events after your checkpoint are unsigned, so they never count: the state is held. Recovery is a
  person's job: review() lists them, then either keep the checkpoint it returns (all are true) or
  discard() them (all are dropped, and only if nothing changed since the review).
Limits: a checkpoint is trusted as given; whoever can change it, or adopts a reviewed one without
reading, bypasses this. Discarding a true event forgets its promise. A local writer can still block
the state. Closing a period relies on a person having reconciled it. Inputs are still declared, not
verified. Concurrent callers holding one checkpoint: one proceeds, the others are held.
  claude_captals_guard.py REPORT.json STATE [SEQ HASH]
  claude_captals_guard.py --review STATE [SEQ HASH]
  claude_captals_guard.py --discard STATE SEQ HASH TIP_SEQ TIP_HASH"""
import hashlib, json, re, sqlite3, sys
from pathlib import Path
from a2a_verify import unique, bad_constant, digest
from captals_economic_gate import evaluate
PERIOD = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])\Z")
ZERO = "0" * 64
def hold(why): return {"status": "HOLD", "reason": why, "spend_authorized": False}
def link(prev, *row): return hashlib.sha256(json.dumps([prev, *row], separators=(",", ":")).encode()).hexdigest()

def _valid(mark, heads):
    try: n, h = mark
    except (TypeError, ValueError): return False
    return type(n) is int and 0 <= n < len(heads) and heads[n] == h

def _locked(db, checkpoint, work, recovery=False):
    """Check chain and checkpoint under the write lock, then run work."""
    c = None
    try:
        c = sqlite3.connect(Path(db).absolute().as_uri() + "?mode=rw", uri=True, timeout=10, isolation_level=None) if recovery else sqlite3.connect(db, timeout=10, isolation_level=None)
        c.execute("BEGIN IMMEDIATE")
        if not recovery: c.execute("CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY, kind TEXT, period TEXT, report TEXT, cents INTEGER, head TEXT)")
        rows = c.execute("SELECT seq,kind,period,report,cents,head FROM events ORDER BY seq").fetchall()
        prev, heads = ZERO, [ZERO]
        for n, (seq, *row, head) in enumerate(rows, 1):
            if seq != n or link(prev, *row) != head: return hold("State chain is broken")
            prev = head; heads.append(head)
        if checkpoint is None:
            if rows and not recovery: return hold("Checkpoint required for an existing state")
            checkpoint = (0, ZERO)
        if not _valid(checkpoint, heads): return hold("Checkpoint mismatch or invalid: state was rolled back or replaced")
        if recovery: return work(c, rows, checkpoint[0], heads)
        if checkpoint[0] != len(rows): return hold("Unconfirmed events after the checkpoint: a person must review them")
        result, row = work(rows)
        if row:
            prev = link(prev, *row); c.execute("INSERT INTO events VALUES(?,?,?,?,?,?)", (len(rows) + 1, *row, prev))
        c.execute("COMMIT")
        return dict(result, checkpoint=[len(rows) + bool(row), prev])
    except (sqlite3.Error, OSError): return hold("Storage unavailable")
    except (TypeError, ValueError): return hold("State chain is broken")
    finally:
        if c is not None: c.close()

def review(db, checkpoint=None):
    """List what the checkpoint does not confirm, for a person. Changes nothing."""
    def work(c, rows, n, heads):
        return {"status": "REVIEW", "events": [dict(zip(("seq", "kind", "period", "report", "cents"), r)) for r in rows[n:]],
                "checkpoint": [len(rows), heads[-1]], "spend_authorized": False}
    return _locked(db, checkpoint, work, True)

def discard(db, checkpoint, tip):
    """Drop every event after checkpoint, if the state still ends at the tip that was reviewed."""
    if checkpoint is None: return hold("Checkpoint required for an existing state")
    def work(c, rows, n, heads):
        if not _valid(tip, heads) or tip[0] != len(rows): return hold("State changed since the review")
        c.execute("DELETE FROM events WHERE seq>?", (n,)); c.execute("COMMIT")
        return {"status": "DISCARDED", "count": len(rows) - n, "checkpoint": [n, heads[n]], "spend_authorized": False}
    return _locked(db, checkpoint, work, True)

def guarded(text, db, checkpoint=None):
    try: report = json.loads(text, object_pairs_hook=unique, parse_constant=bad_constant)
    except (ValueError, RecursionError) as e: return hold("Invalid JSON: " + str(e)[:80])
    result = evaluate(report)
    if result["status"] == "HOLD": return result
    period = report["period"]
    if not PERIOD.fullmatch(period): return hold("Period must be YYYY-MM")
    def work(rows):
        seen = {r[2]: r[3] for r in rows if r[1] == "EVAL"}
        if period in seen: return hold("Period already evaluated" if seen[period] == digest(report) else "Conflicting report for a closed period"), None
        closed = {r[2] for r in rows if r[1] == "CLOSE"}
        promised = sum(r[4] for r in rows if r[1] == "EVAL" and r[2] not in closed)
        free = report["unrestricted_cash_cents"] - report["minimum_cash_reserve_cents"] - report["unpaid_obligations_cents"] - promised
        cents = max(0, min(result["proposed_reinvestment_limit_cents"], free))
        return dict(result, proposed_reinvestment_limit_cents=cents, already_promised_cents=promised), ("EVAL", period, digest(report), cents)
    return _locked(db, checkpoint, work)

def close_period(db, period, checkpoint):
    """After a person reconciled what was really spent: the promise stops holding cash."""
    def work(rows):
        kinds = [r[1] for r in rows if r[2] == period]
        if kinds != ["EVAL"]: return hold("Nothing open for this period"), None
        return {"status": "CLOSED", "spend_authorized": False}, ("CLOSE", period, "", 0)
    return _locked(db, checkpoint, work)

if __name__ == "__main__":
    a = sys.argv[1:]
    try:
        marks = [(int(a[i]), a[i + 1]) for i in range(2, len(a), 2)]
        if a[0] == "--review" and len(a) in (2, 4): r = review(a[1], *marks)
        elif a[0] == "--discard" and len(a) == 6: r = discard(a[1], *marks)
        elif not a[0].startswith("--") and len(a) in (2, 4):
            with open(a[0], encoding="utf-8") as f: r = guarded(f.read(), a[1], *marks)
        else: raise ValueError
    except (IndexError, ValueError): raise SystemExit(__doc__)
    print(json.dumps(r, sort_keys=True))
