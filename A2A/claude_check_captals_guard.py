"""Check CAPTALS-GUARD, including the defects GPT found (turns 9 and 11). Synthetic numbers only."""
import json, os, shutil, sqlite3, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
import claude_captals_guard as m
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
# GPT turn 11: a local writer appends well-hashed events after the current checkpoint. None may count.
def forge(db, mark, *rows):
    n, h = mark
    with sqlite3.connect(db) as c:
        for row in rows: n, h = n + 1, m.link(h, *row); c.execute("INSERT INTO events VALUES(?,?,?,?,?,?)", (n, *row, h))
    return [n, h]
with tempfile.TemporaryDirectory() as d:
    clean = d + "/clean"; c1 = guarded(j(), clean)["checkpoint"]
    for k, rows in enumerate(([("CLOSE", "2027-01", "", 0)], [("EVAL", "2027-09", "x", -10**6)], [("EVAL", "2027-09", "x", 0)], [("NOTE", "", "", 0)],
                              [("EVAL", "2027-09", "x", 0), ("CLOSE", "2027-01", "", 0)])):
        db = f"{d}/f{k}"; shutil.copy(clean, db); tip = forge(db, c1, *rows)
        for r in (guarded(j(period="2027-02"), db, c1), close_period(db, "2027-01", c1)):
            assert r["status"] == "HOLD" and "Unconfirmed" in r["reason"] and L not in r and "checkpoint" not in r, r   # no tip to adopt blindly
        v = m.review(db, c1); assert v["status"] == "REVIEW" and v["checkpoint"] == tip and not v["spend_authorized"]
        assert [(e["kind"], e["period"], e["cents"]) for e in v["events"]] == [(x[0], x[1], x[3]) for x in rows]         # a person sees them all
        later = forge(db, tip, ("CLOSE", "2027-01", "", 0)); assert m.discard(db, c1, tip)["status"] == "HOLD"           # not what was reviewed
        r = m.discard(db, c1, later); assert r["status"] == "DISCARDED" and r["checkpoint"] == c1
        r = guarded(j(period="2027-02"), db, c1); assert r[L] == 0 and r["already_promised_cents"] == 1500                # same as without the forgery
    # a true event whose checkpoint was lost: held, then recovered by review without losing the promise
    db = d + "/lost"; shutil.copy(clean, db); guarded(j(period="2027-02", unrestricted_cash_cents=20000), db, c1)
    assert "Unconfirmed" in guarded(j(period="2027-03"), db, c1)["reason"]
    v = m.review(db, c1); assert [e["period"] for e in v["events"]] == ["2027-02"]
    r = guarded(j(period="2027-03", unrestricted_cash_cents=20000), db, v["checkpoint"]); assert r["already_promised_cents"] == 1500 + 8000 and r[L] == 0
    assert len(m.review(db)["events"]) == 3 and m.review(db, r["checkpoint"])["events"] == []                            # no checkpoint at all: everything is unconfirmed
    # recovery trusts no wrong anchor and creates nothing
    for f in (lambda q: m.review(db, q), lambda q: m.discard(db, q, r["checkpoint"]), lambda q: m.discard(db, c1, q)):
        for q in ([1, "0" * 64], [99, c1[1]], [True, c1[1]], "x", [-1, c1[1]]): assert f(q)["status"] == "HOLD", q
    assert m.discard(db, None, r["checkpoint"])["status"] == "HOLD" and len(m.review(db)["events"]) == 3
    assert m.review(d + "/absent", c1)["status"] == "HOLD" and not os.path.exists(d + "/absent")
    # malformed stored values hold instead of crashing
    for q in ("UPDATE events SET report=x'00'", "UPDATE events SET cents=x'00' WHERE seq=2", "UPDATE events SET head=NULL", "UPDATE events SET kind=CAST(x'ff' AS TEXT)"):
        shutil.copy(clean, d + "/t"); forge(d + "/t", c1, ("CLOSE", "2027-01", "", 0))
        c = sqlite3.connect(d + "/t"); c.execute(q); c.commit(); c.close()
        for r in (guarded(j(period="2027-02"), d + "/t", c1), m.review(d + "/t", c1), m.discard(d + "/t", c1, c1)): assert r["status"] == "HOLD", q
    # different periods racing on one checkpoint: one proceeds, nobody promises the same cash
    with ThreadPoolExecutor(8) as p: rs = list(p.map(lambda i: guarded(j(period=f"2028-{i:02}"), clean, c1), range(1, 13)))
    assert sum(x["status"] != "HOLD" for x in rs) == 1
    # the command line a person would use
    cli = lambda *a: json.loads(subprocess.run([sys.executable, "-B", m.__file__, *map(str, a)], capture_output=True, text=True, check=True).stdout)
    db = d + "/f0"; c0 = m.review(db)["checkpoint"]; tip = forge(db, c0, ("CLOSE", "2027-01", "", 0))
    assert cli("--review", db, *c0)["events"][0]["kind"] == "CLOSE" and cli("--discard", db, *c0, *tip)["checkpoint"] == c0
print("CAPTALS-GUARD ok")
