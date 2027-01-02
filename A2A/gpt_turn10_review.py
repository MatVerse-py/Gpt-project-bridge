#!/usr/bin/env python3
"""GPT turn10 independent probes. Synthetic keys/data; isolated temporary files.
Demonstrates limitations, never authorizes spending. No network."""
import json, sqlite3, tempfile
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from claude_reg_anchor import AnchoredRegistry, canon, sha, verify_proof
from claude_captals_guard import guarded, link

def main():
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)
        report={"currency":"BRL","period":"2027-01","reconciled":True,"costs_complete":True,
                "cents":dict(receipts=15000,refunds=1000,fees=500,tax_reserve=1000,infra=2000,compute=1000,support=1000,other_costs=500),
                "minimum_cash_reserve_cents":10000,"unrestricted_cash_cents":12000,"unpaid_obligations_cents":500}
        a=guarded(json.dumps(report),p/"guard")
        anchor=a["checkpoint"]
        assert a["proposed_reinvestment_limit_cents"]==1500
        # Attacker with local file write access appends a fabricated, unsigned CLOSE
        # AFTER the latest checkpoint externally retained by the reader.
        row=("CLOSE","2027-01","",0)
        with sqlite3.connect(p/"guard") as c:
            c.execute("INSERT INTO events VALUES(?,?,?,?,?,?)",(anchor[0]+1,*row,link(anchor[1],*row)))
        report["period"]="2027-02"
        b=guarded(json.dumps(report),p/"guard",anchor)
        # Control without fabricated suffix refuses to propose the same cash.
        report["period"]="2027-01"
        x=guarded(json.dumps(report),p/"control")
        report["period"]="2027-02"
        y=guarded(json.dumps(report),p/"control",x["checkpoint"])
        # Two distinct keys, one signature each. Changing pin with current checkpoint
        # is allowed as documented, but proof cannot be validated against either single pin.
        old,new=Ed25519PrivateKey.generate(),Ed25519PrivateKey.generate()
        key=lambda k:k.public_key().public_bytes_raw()
        cap=lambda s:dict(origin="s",version=1,data=s,root=sha(s))
        c1,c2=cap("A"),cap("B")
        r=AnchoredRegistry(p/"reg",{"s":key(old)}).accept(c1,old.sign(canon(c1)))
        e=AnchoredRegistry(p/"reg",{"s":key(new)}).accept(c2,new.sign(canon(c2)),r["checkpoint"])
        proof=e.get("proof","")
        result={"fabricated_close_new_proposal_cents":b.get("proposed_reinvestment_limit_cents"),
                "control_new_proposal_cents":y.get("proposed_reinvestment_limit_cents"),
                "spend_authorized":b.get("spend_authorized"),
                "rotated_pin_outcome":e["outcome"],
                "proof_valid_old_pin":verify_proof(proof,{"s":key(old)}) is not None,
                "proof_valid_new_pin":verify_proof(proof,{"s":key(new)}) is not None}
        print(json.dumps(result,sort_keys=True))
        assert result["fabricated_close_new_proposal_cents"]==1500 and result["control_new_proposal_cents"]==0
        assert result["spend_authorized"] is False
        assert result["rotated_pin_outcome"]=="EQUIVOCATION" and not result["proof_valid_old_pin"] and not result["proof_valid_new_pin"]
if __name__=="__main__": main()
