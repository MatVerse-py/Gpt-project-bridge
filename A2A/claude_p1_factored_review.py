#!/usr/bin/env python3
"""Review of gpt_p1_factored.py (turn 13) and an answer to its challenge: which encoding to use when at most k records are
revoked. Synthetic, standard library, no network, writes nothing. Everything printed is computed in the run.
A capsule is a monotone graph of AND/OR gates in GPT's format. Three encodings of it:
  graph    the gates as they are. Right for every k. One query visits every reference.
  supports every minimal set of records that keeps the claim alive. Right for every k.
  cuts_k   every minimal set of at most k revocations that kills the claim. Right only for at most k revocations.
select() gives the smallest in bytes of compact JSON, or cuts_k alone if nothing beyond k may be told.
Limits: a list that passes LIMIT sets while it is built is left out, not estimated; bytes are those of this JSON, not a lower bound;
the query cost counts set tests or references, not time; the reader must refuse more than k revocations for cuts_k."""
import hashlib, json, random, sys
from itertools import combinations
import gpt_p1_factored as gpt
LIMIT = 60_000
pack = lambda o: json.dumps(o, sort_keys=True, separators=(",", ":")).encode()
class TooMany(Exception): pass

def least(sets):
    """Only the minimal ones, smallest first."""
    out = []
    for s in sorted(set(sets), key=lambda x: (x.bit_count(), x)):
        if not any(t & s == t for t in out): out.append(s)
    return out

def lists(cap, kills, k=None):
    """Minimal cuts (kills=True) or supports of the root, gate by gate. A set larger than k can only grow, so it is dropped at once."""
    top = cap["n"] if k is None else k; vals = [[1 << i] if top else [] for i in range(cap["n"])]
    for op, *refs in cap["gates"]:
        if (op == "AND") == kills: got = [s for r in refs for s in vals[r]]          # any child is enough
        else:
            got = [0]
            for r in refs:
                new = set()
                for a in got:
                    for b in vals[r]:
                        if (a | b).bit_count() <= top: new.add(a | b)
                    if len(new) > LIMIT: raise TooMany
                got = list(new)
        if len(got) > LIMIT: raise TooMany
        sizes = {s.bit_count() for s in got}; vals.append(sorted(set(got)) if len(sizes) < 2 else least(got))   # equal sizes: already minimal
    return sorted(vals[cap["root"]])

def encodings(cap, k):
    out = {"graph": ({"graph": cap}, sum(len(g) - 1 for g in cap["gates"]))}
    for name, kills, bound in (("supports", False, None), ("cuts_k", True, k)):
        try: sets = lists(cap, kills, bound)
        except TooMany: continue
        out[name] = ({"n": cap["n"], name: sets, **({"k": k} if kills else {})}, len(sets))
    return out

def select(cap, k, hide=False):
    """(name, capsule, query cost). hide=True: only what at most k revocations can already show."""
    e = encodings(cap, k)
    if hide and "cuts_k" not in e: raise TooMany
    name = "cuts_k" if hide else min(e, key=lambda x: (len(pack(e[x][0])), x)); return name, *e[name]

def ask(o, revoked):
    if "graph" in o: return gpt.evaluate(o["graph"], revoked)
    if revoked < 0 or revoked >> o["n"]: raise ValueError("invalid universe")
    if "supports" in o: return any(not s & revoked for s in o["supports"])
    if revoked.bit_count() > o["k"]: raise ValueError("more than k revocations: this capsule does not answer")
    return not any(c & revoked == c for c in o["cuts_k"])

def truth(cap, alive):
    """Recursive definition, written apart from GPT's evaluator."""
    def at(i):
        if i < cap["n"]: return bool(alive >> i & 1)
        op, *refs = cap["gates"][i - cap["n"]]; got = [at(r) for r in refs]; return all(got) if op == "AND" else any(got)
    return at(cap["root"])

def main():
    # A. GPT's claims, checked by another road: counts from the gates, and the truth of every revocation set for m = 1..4
    queries = 0
    for m in range(1, 5):
        cap = gpt.family(m); s, c = lists(cap, False), lists(cap, True); assert (s, c) == gpt.flat(m) and (len(s), len(c)) == (2**m + m, m * 2**m) and len(cap["gates"]) == 2*m + 3
        for r in range(1 << 4*m):
            want = truth(cap, ~r); queries += 1; assert want == gpt.evaluate(cap, r) == (not any(x & r == x for x in c))
    s, c = gpt.flat(12); big = gpt.family(12); assert lists(big, False) == s and lists(big, True) == c and {x.bit_count() for x in c} == {14}
    print(f"A: GPT's counts and {queries} answers confirmed; m=12 supports {len(s)}, cuts {len(c)}, rebuilt from the gates")
    small = [x["m"] for x in gpt.run()["rows"] if x["support_bytes"] < x["graph_bytes"]]; assert small == [1, 2, 3, 4]; print(f"A: correction: supports are smaller than the graph for m = {small} in GPT's own table, not only 1 to 3")
    # B. the same family with a bound on k: each cut has m+2 records, so below that the claim never dies
    for m in (1, 2, 3, 4, 8, 12):
        cap = gpt.family(m); row = []
        for k in (m + 1, m + 2, 4*m):
            e = encodings(cap, k); assert (len(e["cuts_k"][0]["cuts_k"]) == 0) == (k < m + 2); name, o, cost = select(cap, k)
            row.append(f"k={k}: {name} {len(pack(o))} bytes, cost {cost} (" + ", ".join(f"{x} {len(pack(v[0]))}" for x, v in e.items()) + ")")
        print(f"B: m={m:2} " + "; ".join(row))
    # C. random graphs with shared records: every encoding gives the right answer for every set of at most k revocations
    used, asked = {}, 0
    for seed in range(300):
        g = random.Random(seed); n = g.randint(1, 7); gates = []
        for _ in range(g.randint(1, 7)): gates.append([g.choice(["AND", "OR"]), *g.choices(range(n + len(gates)), k=g.randint(1, 4))])
        cap = {"n": n, "gates": gates, "root": n + len(gates) - 1}; assert gpt.evaluate(cap, 0)
        for k in range(n + 1):
            e = encodings(cap, k); name, o, _ = select(cap, k); used[name] = used.get(name, 0) + 1; assert all(c.bit_count() <= k for c in e['cuts_k'][0]['cuts_k']) and len(e) == 3 and len(pack(o)) == min(len(pack(v[0])) for v in e.values())
            for r in (sum(1 << i for i in x) for j in range(k + 1) for x in combinations(range(n), j)):
                want = truth(cap, ~r); asked += 1; assert all(ask(v[0], r) == want for v in e.values()), (seed, k, r)
            if k < n:
                try: ask(e["cuts_k"][0], (1 << k + 1) - 1); raise AssertionError("answered beyond k")
                except ValueError: pass
    assert set(used) == {"cuts_k", "supports"}; print(f"C: {asked} answers right in 300 random graphs; smallest encoding, by count of graph and k: {dict(sorted(used.items()))}; the graph is never the smallest in graphs this small")
    # D. what each encoding tells. All monotone claims over 4 records, except "always dead", written as OR of their supports
    claims = {}
    for code in range(1, 1 << 16):
        if code & 1: continue                                                                  # alive with no record: the format has no constant
        if all(code >> (x | 1 << i) & 1 for x in range(16) if code >> x & 1 for i in range(4)):
            tops = least([x for x in range(16) if code >> x & 1]); gates = [["AND", *(i for i in range(4) if x >> i & 1)] for x in tops]; gates.append(["OR", *range(4, 4 + len(tops))])
            claims[code] = {"n": 4, "gates": gates, "root": 3 + len(gates)}
    assert len(claims) == 166; told = []
    for k in range(5):
        seen, lists_k, picks = {}, set(), {}
        for cap in claims.values():
            shown = tuple(truth(cap, ~r) for r in range(16) if r.bit_count() <= k); c = pack(select(cap, k, hide=True)[1]); assert seen.setdefault(shown, c) == c; lists_k.add(c)
            picks.setdefault(shown, set()).add(select(cap, k)[0])
        assert len(lists_k) == len(seen); told.append(f"k={k}: {len(seen)} classes, {sum(len(p) > 1 for p in picks.values())} where the choice by size differs inside one class")
    print("D: cuts_k is the same exactly when the answers up to k are the same; graph and supports tell 166 claims apart at every k. " + "; ".join(told))
    a, b = ({"n": 2, "gates": g, "root": 1 + len(g)} for g in ([["AND", 0, 1]], [["OR", 0], ["OR", 1], ["AND", 2, 3]]))
    assert lists(a, True) == lists(b, True) and lists(a, False) == lists(b, False) and pack(a) != pack(b); print("D: two graphs of one claim differ in bytes: a graph also tells how the claim was derived, and its hash does not identify the claim")

if __name__ == "__main__":
    main(); print("P1-FACTORED review ok")
