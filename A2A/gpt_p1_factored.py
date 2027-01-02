#!/usr/bin/env python3
"""P1 extension: synthetic, exact under all cumulative revocations.
Independent of Claude's implementation. No network or persistent state.
"""
from itertools import product
import json, hashlib

def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()

def family(m):
    # n=4m; live records are implicit leaf indices 0..n-1.
    n=4*m
    gates=[]
    def gate(op, *args):
        gates.append([op,*args])
        return n+len(gates)-1
    a=gate("AND", *(gate("OR",2*i,2*i+1) for i in range(m)))
    b=gate("OR", *(gate("AND",2*m+2*i,2*m+2*i+1) for i in range(m)))
    return {"n":n,"gates":gates,"root":gate("OR",a,b)}

def evaluate(cap, revoked):
    n=cap["n"]
    if type(n) is not int or n<1 or type(revoked) is not int or not 0<=revoked<1<<n:
        raise ValueError("invalid universe")
    vals=[not revoked>>i&1 for i in range(n)]
    for g in cap["gates"]:
        op,*refs=g
        if op not in ("AND","OR") or not refs or any(type(i) is not int or not 0<=i<len(vals) for i in refs):
            raise ValueError("invalid gate/reference")
        vals.append(all(vals[i] for i in refs) if op=="AND" else any(vals[i] for i in refs))
    root=cap["root"]
    if type(root) is not int or not 0<=root<len(vals): raise ValueError("invalid root")
    return vals[root]

def flat(m):
    # Minimal live supports for A or B; minimal revocation sets that kill both.
    def choices(offset):
        return [sum(1<<(offset+2*i+p) for i,p in enumerate(ps)) for ps in product((0,1),repeat=m)]
    supports=choices(0)+[3<<(2*m+2*i) for i in range(m)]
    cuts=[(3<<(2*i))|c for i in range(m) for c in choices(2*m)]
    return sorted(supports),sorted(cuts)

def oracle(m,r):
    # Independent direct truth definition, not graph evaluation or flat compilation.
    a=all((r>>(2*i)&3)!=3 for i in range(m))
    b=any((r>>(2*m+2*i)&3)==0 for i in range(m))
    return a or b

def minimal(pred, n):
    return [x for x in range(1<<n) if pred(x) and all(not pred(x^(1<<i)) for i in range(n) if x>>i&1)]

def run():
    cases=0; rows=[]
    for m in (1,2,3,4,8,12):
        cap=family(m); n=4*m; full=(1<<n)-1
        supports,cuts=flat(m)
        assert len(supports)==2**m+m and len(cuts)==m*2**m
        if m<=4:
            truth=[oracle(m,r) for r in range(1<<n)]
            assert supports==minimal(lambda x:truth[full^x],n)
            assert cuts==minimal(lambda x:not truth[x],n)
            for r,expected in enumerate(truth):
                assert evaluate(cap,r)==expected==any(not (s&r) for s in supports)==(not any(c&r==c for c in cuts))
                cases+=1
        rows.append(dict(m=m,n=n,gates=len(cap["gates"]),supports=len(supports),cuts=len(cuts),
                         graph_bytes=len(encode(cap)),support_bytes=len(encode({"n":n,"supports":supports})),
                         cut_bytes=len(encode({"n":n,"cuts":cuts})),exhaustive=m<=4))
    bad=family(2); bad["gates"][0]=["OR",8]
    try: evaluate(bad,0)
    except ValueError: pass
    else: raise AssertionError("forward reference accepted")
    return {"seed":510859281488,"scope":"synthetic full revocation universe; exact count formulas; no empirical LLM claim","queries":cases,"rows":rows}
if __name__=="__main__":
    raw=encode(run())
    print(raw.decode())
    print("sha256(json without newline):",hashlib.sha256(raw).hexdigest())
