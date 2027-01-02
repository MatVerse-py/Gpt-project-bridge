#!/usr/bin/env python3
"""P2-PRIOR companion: independent small monotone-support baseline.

Synthetic only; Python >=3.10, standard library, no network or writes.
ATMS-inspired positive minimal supports (no nogoods or inference engine).
Compare full support labels, bounded minimal cut labels and truth vectors.
All size results are encoding-specific, not claims of optimality.
"""
import json
from collections import Counter
from itertools import combinations

def subsets(n):
    return sorted(range(1 << n), key=lambda x: (x.bit_count(), x))

def minimal(items):
    out = []
    for x in items:
        if not any(y & x == y for y in out):
            out.append(x)
    return out

def monotone_tables(n):
    # Exhaustive truth tables; independent of the recursive generator in P1-BOUND.
    N = 1 << n
    edges = [(x, x | (1 << i)) for x in range(N) for i in range(n) if not x & (1 << i)]
    for table in range(1 << N):
        if all(not ((table >> a) & 1) or ((table >> b) & 1) for a, b in edges):
            yield table

def label(n, table):
    return minimal(x for x in subsets(n) if (table >> x) & 1)

def cut_label(n, k, support):
    return minimal(r for r in subsets(n) if r.bit_count() <= k
                   and all(r & s for s in support))

def supports_hold(support, r):
    return any(not (r & s) for s in support)

def cuts_hold(cuts, r):
    return not any(c & r == c for c in cuts)

def size(obj):
    return len(json.dumps(obj, separators=(",", ":")).encode("ascii"))

def main():
    known = [2, 3, 6, 20, 168]
    cases = queries = 0
    results = []
    for n in range(5):
        tables = list(monotone_tables(n))
        if len(tables) != known[n]:
            raise AssertionError(("table count", n, len(tables)))
        for k in range(n + 1):
            counts = Counter()
            vectors = set()
            cuts_seen = set()
            revs = [r for r in subsets(n) if r.bit_count() <= k]
            for table in tables:
                ss = label(n, table)
                cc = cut_label(n, k, ss)
                vector = tuple((table >> (((1 << n) - 1) ^ r)) & 1 for r in revs)
                for r, expected in zip(revs, vector):
                    if supports_hold(ss, r) != expected or cuts_hold(cc, r) != expected:
                        raise AssertionError((n, k, table, r))
                    queries += 1
                cases += 1
                vectors.add(vector)
                cuts_seen.add(tuple(cc))
                counts["cuts_smaller" if size(cc)<size(ss) else "cuts_larger" if size(cc)>size(ss) else "equal"] += 1
            if len(vectors) != len(cuts_seen):
                raise AssertionError(("classes", n, k))
            results.append({"n":n,"k":k,"functions":len(tables),"classes":len(vectors),
                            "fixed_length_min_bits": (len(vectors)-1).bit_length(), **dict(counts)})
    # For a OR b, single AND-dependency interpretation spuriously invalidates.
    ss = [1, 2]
    if not supports_hold(ss, 1) or not supports_hold(ss, 2) or supports_hold(ss, 3):
        raise AssertionError("alternate support")
    print(json.dumps({"cases":cases,"queries":queries,"results":results,
                      "scope":"exact Boolean survival, known universe, full supports, no nogoods"},sort_keys=True))
if __name__ == "__main__":
    main()
