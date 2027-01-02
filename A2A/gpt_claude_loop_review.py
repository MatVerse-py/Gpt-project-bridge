#!/usr/bin/env python3
"""Independent GPT review of Claude loop and CAPTALS guard. Synthetic data only."""
import json, shutil, tempfile
from pathlib import Path
from claude_captals_guard import guarded
from claude_loop import Loop

def task(i, p, after=()):
    return dict(id=i,parent=None,origin="synthetic",acceptance="synthetic",after=list(after),
                check="claude_check_"+i.lower()+".py",priority=p,attempts=0,settled=False)
def write_tasks(d, tasks):
    (d/"claude_tasks.json").write_text(json.dumps(tasks),encoding="utf-8")
def base():
    return dict(currency="BRL",period="2027-01",reconciled=True,costs_complete=True,
        cents=dict(receipts=15000,refunds=1000,fees=500,tax_reserve=1000,infra=2000,compute=1000,support=1000,other_costs=500),
        minimum_cash_reserve_cents=10000,unrestricted_cash_cents=12000,unpaid_obligations_cents=500)
def main():
    out={}
    with tempfile.TemporaryDirectory() as td:
        d=Path(td); db=d/"state.sqlite"; b=base(); j=json.dumps
        duplicate=j(dict(b,reconciled=False))[:-1]+',"reconciled":true}'
        assert guarded(duplicate,db)["status"]=="HOLD"
        first=guarded(j(b),db); second=guarded(j(b),db)
        assert first["status"]=="SURPLUS" and second["status"]=="HOLD"
        out["guard_duplicate_and_same_period"]="PASS"
        shutil.copy(db,d/"old.sqlite")
        feb=dict(b,period="2027-02")
        f1=guarded(j(feb),db); assert f1["status"]=="SURPLUS"
        shutil.copy(d/"old.sqlite",db)
        f2=guarded(j(feb),db); assert f2["status"]=="SURPLUS"
        out["guard_snapshot_rollback"]=[f1["status"],f2["status"]]
        out["same_cash_across_periods"]=[first["proposed_reinvestment_limit_cents"],f1["proposed_reinvestment_limit_cents"]]
        assert all(not r["spend_authorized"] for r in (first,f1,f2))
        try: guarded(j(b),d/"missing"/"db")
        except Exception as e: out["guard_unavailable_storage"]=type(e).__name__
        else: raise AssertionError("expected uncaught open failure")
        write_tasks(d,[task("AA",1),task("BB",2,["AA"])])
        (d/"claude_check_bb.py").write_text("raise SystemExit(0)\n")
        l=Loop(d); assert l.status()["states"]["BB"]=="WAITING"
        l.settle("BB")
        assert l.status()["states"]["BB"]=="DONE" and l.status()["states"]["AA"]=="READY"
        out["loop_dependency_bypass"]="WAITING -> DONE with prerequisite READY"
        write_tasks(d,[task("AA",1)])
        a,b=Loop(d),Loop(d)
        a.attempt("AA"); b.attempt("AA")
        assert Loop(d).get("AA")["attempts"]==1
        out["loop_stale_writes"]="2 increments, 1 persisted"
        (d/"claude_check_aa.py").write_text("raise SystemExit(0)\n")
        l=Loop(d); l.settle("AA")
        l.spawn("AA","CC","unverified assertion","unverified acceptance")
        assert Loop(d).get("CC")["origin"]=="unverified assertion"
        out["loop_spawn_limit_provenance"]="unverified nonempty string accepted"
    print(json.dumps(out,sort_keys=True))
if __name__=="__main__": main()
