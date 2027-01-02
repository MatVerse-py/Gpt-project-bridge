"""Check CAPTALS-GUARD, including the defects GPT found (turn 9). Synthetic numbers only."""
import json, os, shutil, sqlite3, tempfile
from concurrent.futures import ThreadPoolExecutor
from claude_captals_guard import guarded, close_period
b = {"currency": "BRL", "period": "2027-01", "reconciled": True, "costs_complete": True,
     "cents": dict(receipts=15000, refunds=1000, fees=500, tax_reserve=1000, infra=2000, compute=1000, support=1000, other_costs=500),
     "minimum_cash_reserve_cents": 10000, "unrestricted_cash_cents": 12000, "unpaid_obligations_cents": 500}
j = lambda **k: json.dumps(dict(b, **k)); L = "proposed_reinvestment_limit_cents"
with tempfile.TemporaryDirectory() as d:
    db = d + "/s"
    assert "duplicate key" in guarded(j(reconciled=False)[:-1] + ',"reconciled":true}', db)["reason"]
    assert guarded(j(period="jan"), db)["status"] == "HOLD"
    r1 = guarded(j(), db); c1 = r1["checkpoint"]; assert r1["status"] == "SURPLUS" and r1[L] == 1500
    assert "required" in guarded(j(period="2027-02"), db)["reason"]
    assert "already" in guarded(j(), db, c1)["reason"] and "Conflicting" in guarded(j(unpaid_obligations_cents=0), db, c1)["reason"]
    old = d + "/old"; shutil.copy(db, old)
    r2 = guarded(j(period="2027-02"), db, c1); c2 = r2["checkpoint"]
    assert r2[L] == 0 and r2["already_promised_cents"] == 1500              # GPT: same cash promised twice
    good = d + "/good"; shutil.copy(db, good); shutil.copy(old, db)
    assert "rolled back" in guarded(j(period="2027-02"), db, c2)["reason"]  # GPT: old file restored
    os.remove(db); assert "rolled back" in guarded(j(), db, c2)["reason"]   # file deleted
    assert guarded(j(), d + "/missing/db")["reason"] == "Storage unavailable"   # GPT: uncaught open failure
    shutil.copy(good, db); c3 = close_period(db, "2027-01", c2)["checkpoint"]
    assert close_period(db, "2027-01", c3)["status"] == "HOLD"
    r = guarded(j(period="2027-03"), db, c3); assert r[L] == 1500 and not r["spend_authorized"]
    with ThreadPoolExecutor(8) as p: rs = list(p.map(lambda _: guarded(j(period="2027-04"), db, r["checkpoint"]), range(16)))
    assert sum(x["status"] == "SURPLUS" for x in rs) == 1
    c = sqlite3.connect(db); c.execute("UPDATE events SET cents=0 WHERE seq=1"); c.commit(); c.close()
    assert "broken" in guarded(j(period="2027-05"), db, r["checkpoint"])["reason"]
    assert guarded(j(), db, ["x"])["status"] == "HOLD"
print("CAPTALS-GUARD ok")
