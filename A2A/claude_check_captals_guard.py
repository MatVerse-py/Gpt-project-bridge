"""Check CAPTALS-GUARD: synthetic numbers only."""
import json, tempfile
from concurrent.futures import ThreadPoolExecutor
from claude_captals_guard import guarded
b = {"currency": "BRL", "period": "2027-01", "reconciled": True, "costs_complete": True,
     "cents": dict(receipts=15000, refunds=1000, fees=500, tax_reserve=1000, infra=2000, compute=1000, support=1000, other_costs=500),
     "minimum_cash_reserve_cents": 10000, "unrestricted_cash_cents": 12000, "unpaid_obligations_cents": 500}
with tempfile.TemporaryDirectory() as d:
    db = d + "/s"; j = json.dumps
    dup = j(dict(b, reconciled=False))[:-1] + ',"reconciled":true}'
    assert "duplicate key" in guarded(dup, db)["reason"]
    assert guarded(j(dict(b, period="jan")), db)["status"] == "HOLD"
    with ThreadPoolExecutor(8) as p: r = list(p.map(lambda _: guarded(j(b), db), range(16)))
    assert sum(x["status"] == "SURPLUS" for x in r) == 1     # limit proposed once, even in parallel
    assert "Conflicting" in guarded(j(dict(b, unpaid_obligations_cents=0)), db)["reason"]
    assert guarded(j(dict(b, period="2027-02")), db)["proposed_reinvestment_limit_cents"] == 1500
print("CAPTALS-GUARD ok")
