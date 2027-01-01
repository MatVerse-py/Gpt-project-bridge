#!/usr/bin/env python3
"""CAPTALS economic gate. Accounting inputs must be reconciled externally.
No bank integration, payment, transaction, or authorization to spend."""
import json
import sys

CATEGORIES={"receipts","refunds","fees","tax_reserve","infra","compute","support","other_costs"}

def evaluate(report):
    if not isinstance(report,dict) or report.get("currency")!="BRL":
        return {"status":"HOLD","reason":"Define currency BRL and a reporting period"}
    if not isinstance(report.get("period"),str) or not report["period"].strip():
        return {"status":"HOLD","reason":"Missing reporting period"}
    if report.get("reconciled") is not True or report.get("costs_complete") is not True:
        return {"status":"HOLD","reason":"Missing external reconciliation or complete cost data"}
    values=report.get("cents")
    if not isinstance(values,dict) or set(values)!=CATEGORIES or any(type(v) is not int or v<0 for v in values.values()):
        return {"status":"HOLD","reason":"Invalid or incomplete integer-cent categories"}
    reserve=report.get("minimum_cash_reserve_cents")
    cash=report.get("unrestricted_cash_cents")
    liabilities=report.get("unpaid_obligations_cents")
    if any(type(v) is not int or v<0 for v in (reserve,cash,liabilities)):
        return {"status":"HOLD","reason":"Missing validated reserve, cash balance, or outstanding obligations"}
    revenue=values["receipts"]-values["refunds"]
    operating_cost=sum(values[k] for k in CATEGORIES-{"receipts","refunds"})
    surplus=revenue-operating_cost
    free_cash=max(0,cash-reserve-liabilities)
    capacity=max(0,min(surplus,free_cash))
    state="SURPLUS" if surplus>0 else ("BREAK_EVEN" if surplus==0 else "DEFICIT")
    return {"status":state,"revenue_cents":revenue,"cost_cents":operating_cost,
            "surplus_cents":surplus,"proposed_reinvestment_limit_cents":capacity,
            "spend_authorized":False,"note":"Conditional on reconciled inputs; requires separate authorization for spending"}

def test():
    base={"currency":"BRL","period":"synthetic-month","reconciled":True,"costs_complete":True,
          "cents":dict(receipts=15000,refunds=1000,fees=500,tax_reserve=1000,infra=2000,compute=1000,support=1000,other_costs=500),
          "minimum_cash_reserve_cents":10000,"unrestricted_cash_cents":12000,"unpaid_obligations_cents":500}
    assert evaluate(base)["surplus_cents"]==8000 and evaluate(base)["proposed_reinvestment_limit_cents"]==1500
    assert evaluate(dict(base,reconciled=False))["status"]=="HOLD"
    assert evaluate(dict(base,costs_complete=False))["status"]=="HOLD"
    assert evaluate(dict(base,cents=dict(base["cents"],receipts=5000)))["status"]=="DEFICIT"
    assert evaluate(dict(base,cents=dict(base["cents"],receipts=7000)))["status"]=="BREAK_EVEN"
    assert evaluate(dict(base,unrestricted_cash_cents=10000))["proposed_reinvestment_limit_cents"]==0
    assert evaluate(dict(base,cents=dict(base["cents"],fees=-1)))["status"]=="HOLD"
    assert evaluate(dict(base,cents=dict(base["cents"],fees=True)))["status"]=="HOLD"
    assert evaluate(base)["spend_authorized"] is False
    print("9/9 synthetic assertions passed; no real revenue or expense verified")

if __name__=="__main__":
    if len(sys.argv)==2 and sys.argv[1]=="--self-test": test()
    elif len(sys.argv)==2:
        with open(sys.argv[1],encoding="utf-8") as f: print(json.dumps(evaluate(json.load(f)),sort_keys=True))
    else: raise SystemExit("Usage: captals_economic_gate.py --self-test | report.json")
