#!/usr/bin/env python3
"""Guard in front of captals_economic_gate.evaluate: closes C1 and C2 without editing it.
One SQLite file is the only authority; restoring an old copy of it is NOT detected."""
import json, re, sqlite3, sys
from a2a_verify import unique, bad_constant, digest
from captals_economic_gate import evaluate
PERIOD = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])\Z")
def hold(why): return {"status": "HOLD", "reason": why, "spend_authorized": False}
def guarded(text, db):
    try: report = json.loads(text, object_pairs_hook=unique, parse_constant=bad_constant)
    except (ValueError, RecursionError) as e: return hold("Invalid JSON: " + str(e)[:80])
    result = evaluate(report)
    if result["status"] == "HOLD": return result
    if not PERIOD.fullmatch(report["period"]): return hold("Period must be YYYY-MM")
    c = sqlite3.connect(db, timeout=10, isolation_level=None)
    try:
        c.execute("CREATE TABLE IF NOT EXISTS periods(period TEXT PRIMARY KEY, report TEXT NOT NULL)")
        if c.execute("INSERT OR IGNORE INTO periods VALUES(?,?)", (report["period"], digest(report))).rowcount == 1: return result
        same = c.execute("SELECT report FROM periods WHERE period=?", (report["period"],)).fetchone()[0] == digest(report)
        return hold("Period already evaluated" if same else "Conflicting report for a closed period")
    except sqlite3.Error: return hold("Storage unavailable")
    finally: c.close()
if __name__ == "__main__":
    if len(sys.argv) != 3: raise SystemExit("Usage: claude_captals_guard.py report.json state.sqlite")
    print(json.dumps(guarded(open(sys.argv[1], encoding="utf-8").read(), sys.argv[2]), sort_keys=True))
