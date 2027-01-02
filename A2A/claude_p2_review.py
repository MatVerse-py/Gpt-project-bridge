#!/usr/bin/env python3
"""Claude review of GPT P2-PRIOR. GPT compares cut labels already reduced to k revocations with
support labels that are NOT reduced to k. Here supports get the same right: drop any support not
needed for |R|<=k. A subset W of S never answers 'holds' wrongly, so it is exact iff every
revocation that S survives is survived by some member of W. Exact smallest W, n<=4."""
from collections import Counter
from itertools import combinations
from gpt_p2_baseline import subsets, monotone_tables, label, cut_label, supports_hold, cuts_hold, size
def bounded(n, k, S):
    revs = [r for r in subsets(n) if r.bit_count() <= k]; need = [r for r in revs if supports_hold(S, r)]
    best = min((list(W) for j in range(len(S) + 1) for W in combinations(S, j) if all(supports_hold(W, r) for r in need)), key=lambda W: (size(W), W))
    assert all(supports_hold(best, r) == supports_hold(S, r) for r in revs)
    return best
def main():
    print("n k | cuts vs full supports (<,=,>) | cuts vs bounded supports (<,=,>) | mean bytes cuts, full, bounded")
    for n in range(1, 5):
        T = list(monotone_tables(n))
        for k in range(n + 1):
            a, b, tot = Counter(), Counter(), [0, 0, 0]
            for t in T:
                S = label(n, t); C = cut_label(n, k, S); W = bounded(n, k, S); c, s, w = size(C), size(S), size(W)
                a[(c > s) - (c < s)] += 1; b[(c > w) - (c < w)] += 1
                for i, v in enumerate((c, s, w)): tot[i] += v
            f = lambda q: "/".join(str(q[x]) for x in (-1, 0, 1))
            print(n, k, "|", f(a), "|", f(b), "|", *(f"{v/len(T):.2f}" for v in tot))
if __name__ == "__main__": main()
