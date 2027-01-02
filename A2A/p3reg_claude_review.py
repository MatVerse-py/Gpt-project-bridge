#!/usr/bin/env python3
"""Claude review of P3-REG and CAPTALS. Synthetic data only.
Each probe prints what was OBSERVED; it does not modify the reviewed files."""
import json, shutil, tempfile
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from p3_persistent_registry import Registry, capsule, canon
import captals_economic_gate as cg

sk = Ed25519PrivateKey.generate()
pins = {"s": sk.public_key().public_bytes_raw()}
def submit(r, c): return r.accept(c, sk.sign(canon(c)))
out = {}
with tempfile.TemporaryDirectory() as td:
    td = Path(td)
    # R1: the authority file itself is restored from an older copy
    p = td / "a.sqlite"; r = Registry(p, pins)
    submit(r, capsule("s", 1, "v1")); shutil.copy(p, td / "old.sqlite")
    first = submit(r, capsule("s", 2, "A"))
    before = submit(r, capsule("s", 2, "B"))
    shutil.copy(td / "old.sqlite", p)
    out["R1_storage_rollback"] = [first, before, submit(Registry(p, pins), capsule("s", 2, "B"))]
    # R2: unsigned, deeply nested in-memory object. LOW severity: with CPython 3.13 json.loads
    # refuses this nesting first, so it was NOT reachable from standard JSON text in our test
    deep = []
    for _ in range(200000): deep = [deep]
    bad = dict(origin="s", version=1, data=deep, root="0" * 64)
    try: out["R2_unsigned_nested"] = Registry(td / "b.sqlite", pins).accept(bad, b"\0" * 64)
    except RecursionError: out["R2_unsigned_nested"] = "UNCAUGHT RecursionError"
    # drop iteratively, so that freeing the nesting is not part of the probe
    bad.clear()
    while deep: deep = deep.pop()
    # R3: one signed maximum version closes the origin for good
    r = Registry(td / "c.sqlite", pins)
    out["R3_version_ceiling"] = [submit(r, capsule("s", 2**63 - 1, "x")), submit(r, capsule("s", 2, "legit"))]
    # R4: distinct in-memory objects with one canonical form
    r = Registry(td / "d.sqlite", pins)
    out["R4_key_coercion"] = [submit(r, capsule("s", 1, {1: "a"})), submit(r, capsule("s", 1, {"1": "a"}))]
    # R5: what is left on disk to prove an equivocation to a third party
    import sqlite3
    c = sqlite3.connect(td / "d.sqlite")
    out["R5_stored_columns"] = [x[1] for x in c.execute("PRAGMA table_info(accepted)")]; c.close()
# C1: a duplicated key in the report file, last one wins
base = {"currency": "BRL", "period": "synthetic", "reconciled": False, "costs_complete": True,
        "cents": dict(receipts=15000, refunds=1000, fees=500, tax_reserve=1000, infra=2000, compute=1000, support=1000, other_costs=500),
        "minimum_cash_reserve_cents": 10000, "unrestricted_cash_cents": 12000, "unpaid_obligations_cents": 500}
text = json.dumps(base)[:-1] + ',"reconciled":true}'
out["C1_duplicate_key"] = [cg.evaluate(base)["status"], cg.evaluate(json.loads(text))["status"]]
# C2: stateless: the same period evaluated twice proposes the limit twice
ok = dict(base, reconciled=True)
out["C2_same_period_twice"] = [cg.evaluate(ok)["proposed_reinvestment_limit_cents"] for _ in range(2)]
for k, v in out.items(): print(f"{k}: {v}")
