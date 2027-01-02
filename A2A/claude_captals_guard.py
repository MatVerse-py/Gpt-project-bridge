#!/usr/bin/env python3
"""Guard in front of captals_economic_gate.evaluate, without editing it. Never authorizes spending.
- strict JSON; each YYYY-MM period evaluated once;
- cash already proposed in an open period is not proposed again, until that period is closed;
- append-only hash chain. Every result returns a checkpoint: store it OUTSIDE this file and pass
  it next time. A non-empty state needs one. An older or replaced file then fails.
Limits: with no stored checkpoint, or an old one, a rollback to that point is not seen. Closing a
period relies on a person having reconciled it. Inputs are still declared, not verified."""
import hashlib, json, re, sqlite3, sys
from a2a_verify import unique, bad_constant, digest
from captals_economic_gate import evaluate
PERIOD = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])\Z")
ZERO = "0" * 64
def hold(why): return {"status": "HOLD", "reason": why, "spend_authorized": False}
def link(prev, *row): return hashlib.sha256(json.dumps([prev, *row], separators=(",", ":")).encode()).hexdigest()

def _locked(db, checkpoint, work):
    c = None
    try:
        c = sqlite3.connect(db, timeout=10, isolation_level=None)
        c.execute("BEGIN IMMEDIATE")
        c.execute("CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY, kind TEXT, period TEXT, report TEXT, cents INTEGER, head TEXT)")
        rows = c.execute("SELECT seq,kind,period,report,cents,head FROM events ORDER BY seq").fetchall()
        prev, heads = ZERO, [ZERO]
        for n, (seq, *row, head) in enumerate(rows, 1):
            if seq != n or link(prev, *row) != head: return hold("State chain is broken")
            prev = head; heads.append(head)
        if checkpoint is None:
            if rows: return hold("Checkpoint required for an existing state")
        else:
            try: n, h = checkpoint
            except (TypeError, ValueError): return hold("Invalid checkpoint")
            if type(n) is not int or not 0 <= n < len(heads) or heads[n] != h: return hold("Checkpoint mismatch: state was rolled back or replaced")
        result, row = work(rows)
        if row:
            prev = link(prev, *row); c.execute("INSERT INTO events VALUES(?,?,?,?,?,?)", (len(rows) + 1, *row, prev))
        c.execute("COMMIT")
        return dict(result, checkpoint=[len(rows) + bool(row), prev])
    except (sqlite3.Error, OSError): return hold("Storage unavailable")
    finally:
        if c is not None: c.close()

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
    if len(sys.argv) not in (3, 5): raise SystemExit("Usage: claude_captals_guard.py report.json state.sqlite [CHECKPOINT_SEQ CHECKPOINT_HASH]")
    with open(sys.argv[1], encoding="utf-8") as f: text = f.read()
    print(json.dumps(guarded(text, sys.argv[2], (int(sys.argv[3]), sys.argv[4]) if len(sys.argv) == 5 else None), sort_keys=True))
