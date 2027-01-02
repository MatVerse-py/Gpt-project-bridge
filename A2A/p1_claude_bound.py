#!/usr/bin/env python3
"""P1-BOUND: exact worst-case size of a capsule that survives up to k revocations.

Model. n base records, known to both sides. One derived claim, whose support is any
monotone Boolean function of the surviving records. After a revocation set R with
|R|<=k the capsule must say, without the ledger and without error, if the claim holds.
Statement. Two supports need different capsules iff they differ on some |R|<=k. Each
class is fixed by its minimal cut sets of size <=k, which form an antichain. Hence
  L(n,k) = log2 #antichains of subsets of [n] with size <=k,
  C(n,k) <= L(n,k) <= sum_{i<=k} C(n,i).   Fixed k: order n^k bits.
Worst case over the class: a particular ledger may be far smaller."""
import random
from itertools import combinations
from math import comb, log2
SEED = 510859281488

def monotone(n):
    """Every monotone truth table on n bits, built by pairing f<=g. No cut sets used."""
    fs = [0, 1]
    for i in range(n):
        w = 1 << i
        fs = [f | (g << w) for f in fs for g in fs if f & ~g == 0]
    return fs

def brute_monotone(n):
    """Independent check of monotone(): filter all 2^(2^n) tables."""
    N = 1 << n
    pairs = [(a, a | 1 << i) for a in range(N) for i in range(n) if not a >> i & 1]
    return {t for t in range(1 << N) if all(not (t >> a & 1) or t >> b & 1 for a, b in pairs)}

def revs(n, k): return [sum(1 << i for i in c) for j in range(k + 1) for c in combinations(range(n), j)]
def holds(t, n, R): return t >> (((1 << n) - 1) & ~R) & 1

def oracle(n, k, fs):
    rs = revs(n, k)
    return len({tuple(holds(t, n, R) for R in rs) for t in fs})

def antichains(n, k):
    sets = revs(n, k)
    def go(i, chosen):
        if i == len(sets): return 1
        s, total = sets[i], go(i + 1, chosen)
        if all(c & s != c and c & s != s for c in chosen): total += go(i + 1, chosen + [s])
        return total
    return go(0, [])

def encode(t, n, k):
    cuts = []
    for R in revs(n, k):  # by increasing size, so only minimal cuts are kept
        if not holds(t, n, R) and not any(c & R == c for c in cuts): cuts.append(R)
    return tuple(cuts)
def decode(cuts, R): return int(not any(c & R == c for c in cuts))

def main():
    for n in range(5): assert set(monotone(n)) == brute_monotone(n)
    print("n k classes(oracle) antichains L_bits lower upper")
    for n in range(1, 6):
        fs = monotone(n)
        for k in range(n + 1):
            o, a = oracle(n, k, fs), antichains(n, k)
            lo, up = comb(n, k), sum(comb(n, i) for i in range(k + 1))
            assert o == a and lo <= log2(o) <= up
            codes = set()
            for t in fs:
                c = encode(t, n, k); codes.add(c)
                assert all(decode(c, R) == holds(t, n, R) for R in revs(n, k))
            assert len(codes) == o  # no class gets two codes: the encoding is minimal
            print(n, k, o, a, f"{log2(o):.3f}", lo, up)
    # Counterexample A: a k-capsule cannot serve k+1, for any k<n.
    for n in range(1, 6):
        full = (1 << n) - 1
        for k in range(n):
            S = (1 << (k + 1)) - 1
            always = sum(1 << x for x in range(1 << n))
            some = sum(1 << x for x in range(1 << n) if x & S)
            assert encode(always, n, k) == encode(some, n, k)
            assert holds(always, n, S) != holds(some, n, S)
    print("A: same k-capsule, opposite answers at k+1, for every n<=5 and k<n")
    # Counterexample B: keeping one justification per claim already fails at k=1.
    n, full_s, kept = 2, [0b01, 0b10], [0b01]
    ans = lambda sup, R: int(any(s & R == 0 for s in sup))
    assert ans(full_s, 0) == ans(kept, 0) == 1 and ans(full_s, 1) == 1 and ans(kept, 1) == 0
    print("B: claim = r0 OR r1; storing only r0 answers wrongly after revoking r0")
    # Random ledgers, n=10: larger than the exhaustive range, fixed seed.
    rng = random.Random(SEED); n = 10
    for k in (0, 1, 2, 3):
        sizes = []
        for _ in range(200):
            sup = [sum(1 << i for i in rng.sample(range(n), rng.randint(1, 3))) for _ in range(rng.randint(1, 8))]
            t = sum(1 << x for x in range(1 << n) if any(s & x == s for s in sup))
            c = encode(t, n, k); sizes.append(len(c))
            assert all(decode(c, R) == holds(t, n, R) for R in revs(n, k))
        print(f"random n=10 k={k}: 200/200 exact; cut sets mean {sum(sizes)/200:.2f} max {max(sizes)}")
if __name__ == "__main__": main()
