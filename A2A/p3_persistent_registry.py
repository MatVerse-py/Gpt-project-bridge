#!/usr/bin/env python3
"""P3: synthetic persistent registry, single SQLite authority; not distributed consensus."""
import hashlib
import json
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from concurrent.futures import ThreadPoolExecutor
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.exceptions import InvalidSignature

def canon(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("utf-8")

def sha(obj):
    return hashlib.sha256(canon(obj)).hexdigest()

def capsule(org, version, data):
    return dict(origin=org, version=version, data=data, root=sha(data))

class Registry:
    def __init__(self, path, pins):
        self.path = str(path)
        self.pins = dict(pins)
        with sqlite3.connect(self.path, timeout=10) as c:
            c.execute("CREATE TABLE IF NOT EXISTS accepted(origin TEXT NOT NULL, version INTEGER NOT NULL, root TEXT NOT NULL, PRIMARY KEY(origin,version))")
    def accept(self, obj, sig):
        if not isinstance(obj, dict) or set(obj) != {"origin","version","data","root"}:
            return "REJECT_SCHEMA"
        org, version = obj["origin"], obj["version"]
        if not isinstance(org,str) or not org or type(version) is not int or not 1 <= version <= 2**63-1:
            return "REJECT_SCHEMA"
        if org not in self.pins:
            return "REJECT_ORIGIN"
        try:
            payload=canon(obj)
            if obj["root"] != sha(obj["data"]): return "REJECT_ROOT"
            Ed25519PublicKey.from_public_bytes(self.pins[org]).verify(sig,payload)
        except (ValueError, TypeError, InvalidSignature, OverflowError):
            return "REJECT_SIGNATURE_OR_PAYLOAD"
        c=sqlite3.connect(self.path, timeout=10, isolation_level=None)
        try:
            c.execute("BEGIN IMMEDIATE")
            found=c.execute("SELECT root FROM accepted WHERE origin=? AND version=?",(org,version)).fetchone()
            high=c.execute("SELECT MAX(version) FROM accepted WHERE origin=?",(org,)).fetchone()[0]
            if found and found[0]!=obj["root"]:
                outcome="EQUIVOCATION"
            elif high is not None and version<high:
                outcome="REJECT_ROLLBACK"
            elif found:
                outcome="REPLAY"
            else:
                c.execute("INSERT INTO accepted VALUES (?,?,?)",(org,version,obj["root"]))
                outcome="ACCEPT"
            c.commit()
            return outcome
        except sqlite3.Error:
            c.rollback()
            return "HOLD_STORAGE"
        finally:
            c.close()

def test():
    results={}
    sk=Ed25519PrivateKey.generate()
    pins={"synthetic":sk.public_key().public_bytes_raw()}
    def submit(r,c,k=sk): return r.accept(c,k.sign(canon(c)))
    with TemporaryDirectory() as td:
        path=Path(td)/"authority.sqlite"
        a=Registry(path,pins); b=Registry(path,pins)
        x,y=capsule("synthetic",1,"A"),capsule("synthetic",1,"B")
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes=list(pool.map(lambda pair:submit(*pair),[(a,x),(b,y)]))
        assert sorted(outcomes)==["ACCEPT","EQUIVOCATION"]
        results["concurrent_conflict"]=sorted(outcomes)
        win=x if outcomes[0]=="ACCEPT" else y
        lose=y if win is x else x
        r=Registry(path,pins)
        results["restart_conflict"]=submit(r,lose)
        results["idempotent"]=submit(r,win)
        results["version2"]=submit(r,capsule("synthetic",2,"new"))
        results["rollback"]=submit(r,win)
        results["version4"]=submit(r,capsule("synthetic",4,"later"))
        results["unseen_older"]=submit(r,capsule("synthetic",3,"older"))
        assert results["version4"]=="ACCEPT"
        results["forged"]=submit(r,capsule("synthetic",3,"new"),Ed25519PrivateKey.generate())
        invalid=capsule("synthetic",3,"x"); invalid["root"]="a"*64
        results["false_root"]=submit(r,invalid)
        assert [results[k] for k in ("restart_conflict","idempotent","version2","rollback","unseen_older","forged","false_root")]==["EQUIVOCATION","REPLAY","ACCEPT","REJECT_ROLLBACK","REJECT_ROLLBACK","REJECT_SIGNATURE_OR_PAYLOAD","REJECT_ROOT"]
        # A distinct empty authority cannot detect conflicts: explicit non-goal.
        r2=Registry(Path(td)/"separate.sqlite",pins)
        results["separate_authority"]=submit(r2,lose)
        assert results["separate_authority"]=="ACCEPT"
    print(json.dumps(results,sort_keys=True))
if __name__=="__main__":
    test()
