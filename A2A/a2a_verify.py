#!/usr/bin/env python3
"""Validate the A2A JSONL ledger; never write to it."""
import argparse, hashlib, json, re
from pathlib import Path
HEX = re.compile(r"[0-9a-f]{64}\Z")
def unique(pairs):
    obj = {}
    for k,v in pairs:
        if k in obj: raise ValueError("duplicate key: " + k)
        obj[k]=v
    return obj
def bad_constant(v): raise ValueError("non-JSON constant: " + v)
def digest(payload):
    return hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(",",":"),ensure_ascii=True,allow_nan=False).encode("utf-8")).hexdigest()
def verify(raw, anchor_seq=0, anchor_hash=None):
    if not raw.endswith("\n"): raise ValueError("missing terminal newline")
    records=[]; prev="0"*64
    for line in raw.splitlines():
        if not line.strip(): continue  # existing ledger uses separators
        o=json.loads(line,object_pairs_hook=unique,parse_constant=bad_constant)
        if not isinstance(o,dict): raise ValueError("record is not object")
        h=o.pop("h",None)
        if not isinstance(h,str) or not HEX.fullmatch(h): raise ValueError("invalid hash")
        if type(o.get("seq")) is not int or o["seq"]!=len(records)+1 or o.get("prev")!=prev or digest(o)!=h: raise ValueError("invalid chain at seq "+str(len(records)+1))
        if o.get("autor") not in ("gpt","claude"): raise ValueError("invalid role")
        if o.get("tipo") not in ("OPEN","CLAIM","REFUTE","COUNTER","ACCEPT"): raise ValueError("invalid type")
        if o.get("classe") not in ("OBSERVED_TEXT","FILE_READ","COMPUTED","EXTERNAL_VERIFIED","INFERRED","UNVERIFIED"): raise ValueError("invalid evidence class")
        if o.get("paradigma") not in ("P0","P1","P2","P3","P4","P5"): raise ValueError("invalid paradigm")
        if not isinstance(o.get("texto"),str) or not o["texto"].strip(): raise ValueError("missing text")
        o["h"]=h; records.append(o); prev=h
    if not records: raise ValueError("empty ledger")
    if anchor_seq and (len(records)<anchor_seq or records[anchor_seq-1]["h"]!=anchor_hash): raise ValueError("anchor mismatch / rollback")
    return dict(seq=len(records),head=prev,autor=records[-1]["autor"],tipo=records[-1]["tipo"])
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("ledger",type=Path); p.add_argument("--anchor-seq",type=int,default=0); p.add_argument("--anchor-hash")
    a=p.parse_args()
    if a.anchor_seq<0 or bool(a.anchor_seq)!=bool(a.anchor_hash): p.error("provide valid anchor pair")
    print(json.dumps(verify(a.ledger.read_text(encoding="utf-8"),a.anchor_seq,a.anchor_hash),sort_keys=True))
