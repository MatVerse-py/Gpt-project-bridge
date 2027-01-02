#!/usr/bin/env python3
"""P1-SHARED: exact worst-case size of one capsule for several claims that share supports.
Usage: claude_p1_shared.py [--json]. Standard library and p1_claude_bound.py; nothing read or written.

Model. n base records, known to both sides. A pool of at most s supports; a support is a set of records and
stands while none of them is revoked. Each of c claims names some supports of the pool and holds while one of
them stands (none named: never holds). After any set R of at most k revocations the capsule answers, without the
ledger and without error, whether each claim holds. Both sides know n, k, c, s.
Count. Two ledgers need different capsules iff some answer differs. A pool W allows a set F(W) of answer lists for
one claim, so the capsules needed are N = |union over W of F(W)^c|, and the exact cost is ceil(log2 N) bits.
Group the lists by the set T of distinct answers they use: N = sum_j t_j * j! * S(c,j), where t_j counts the
j-sets T inside some F(W) and S is the Stirling number. t_j is 0 for j > 2^s, so a few t_j give N for any number of claims.
Consequence. N <= 2^(s(n+c)): write the pool (s*n bits), then who uses what (s*c bits). That is pack() below; it
serves every k. For 1 <= k and s <= n, N >= 2^(s*c): with supports [n] minus {i}, revoking record i alone tells if
support i was named. So with n and s fixed each extra claim costs s bits, whatever k is, while claims with no
shared pool cost log2(A(n,k)) >= C(n,k) bits each (p1_claude_bound.py)."""
import hashlib, json, sys
from itertools import combinations
from math import comb
from p1_claude_bound import antichains, revs
SEED, LIMIT = 510859281488, 3_000_000
ROWS = [(4, k, 3, 2) for k in range(5)] + [(4, 2, c, s) for s in (1, 2) for c in (1, 2, 4, 10, 100)] + [(4, 2, c, 3) for c in (1, 2, 3, 4)] + [(5, 2, c, 2) for c in (2, 10, 100)]

def whole(x, a, b=None): return type(x) is int and a <= x and (b is None or x <= b)
def need(ok, what):
    if not ok: raise ValueError(what)

def facets(n, k, s):
    """Distinct F(W), each answer list as an integer with one bit per revocation set."""
    R = revs(n, k); stands = {sum(1 << i for i, r in enumerate(R) if not S & r) for S in range(1 << n)}; s = min(s, len(stands))
    need(comb(len(stands), s) << min(s, 40) <= LIMIT or s == len(stands), "too large to count")
    out = set()
    for W in combinations(sorted(stands), s):   # a smaller pool allows nothing that a larger one containing it does not
        F = {0}
        for a in W: F |= {a | f for f in F}; need(len(F) <= 100_000, "too large to count")
        out.add(frozenset(F))
    return out

def count(n, k, claims, supports):
    need(whole(n, 1, 8) and whole(k, 0, n) and whole(claims, 1) and whole(supports, 0), "invalid size")
    F = facets(n, k, supports); every = frozenset().union(*F)
    if every in F: return len(every)**claims    # one pool allows everything: no restriction left
    top = min(claims, max(map(len, F))); need(sum(comb(len(f) - 1, j) for f in F for j in range(top + 1)) <= LIMIT, "too large to count")
    # "never holds" (0) is in every F(W): count the sets of the other answers, then add it or not
    u = [len({T for f in F for T in combinations(sorted(f - {0}), j)}) for j in range(top + 1)]; total = 0
    for j in range(1, top + 1):
        onto = sum((-1)**i * comb(j, i) * (j - i)**claims for i in range(j + 1))   # j! S(claims, j)
        total += (u[j] + u[j - 1]) * onto
    return total

def bits(n, k, claims, supports): return (count(n, k, claims, supports) - 1).bit_length()
def unrestricted(n, k): return antichains(n, k)
def direct_bits(n, claims, supports): return supports * (n + claims)

def pack(n, s, supports, claims):
    """One integer below 2^(s(n+c)). supports: lists of records. claims: lists of positions in supports."""
    need(whole(n, 1) and whole(s, 0) and len(supports) <= s and len(claims) >= 1, "invalid size"); code = at = 0
    for S in supports:
        for r in S: need(whole(r, 0, n - 1), "unknown record")
        code |= sum(1 << r for r in set(S)) << at; at += n
    at = s * n
    for c in claims:
        for i in c: need(whole(i, 0, len(supports) - 1), "unknown support")
        code |= sum(1 << i for i in set(c)) << at; at += s
    return code

def answer(code, n, claims, s, claim, revoked):
    need(whole(n, 1) and whole(s, 0) and whole(claims, 1) and whole(claim, 0, claims - 1) and whole(code, 0) and code >> direct_bits(n, claims, s) == 0, "invalid capsule or claim")
    for r in revoked: need(whole(r, 0, n - 1), "unknown record")
    R = sum(1 << r for r in set(revoked)); named = code >> s * n + s * claim
    return any(named >> i & 1 and not code >> i * n & R for i in range(s))

def main(a):
    if a not in ([], ["--json"]): raise SystemExit(__doc__)
    rows = []
    for n, k, c, s in ROWS:
        v = count(n, k, c, s); rows.append(dict(records=n, k=k, claims=c, supports=s, classes=str(v), exact_bits=(v - 1).bit_length(), direct_bits=direct_bits(n, c, s), unshared_bits=(unrestricted(n, k)**c - 1).bit_length()))
    text = json.dumps(dict(rows=rows), indent=1) + "\n"
    if a: sys.stdout.write(text); return
    print("records  k  claims  supports  exact bits  direct capsule  claims without a shared pool")
    for r in rows: print(f"{r['records']:>7}{r['k']:>3}{r['claims']:>8}{r['supports']:>10}{r['exact_bits']:>12}{r['direct_bits']:>16}{r['unshared_bits']:>30}")
    print("\nAll values are the worst case over ledgers of that shape; one ledger may need less. Synthetic model, no real ledger measured.\nsha256 of --json: " + hashlib.sha256(text.encode()).hexdigest())
if __name__ == "__main__": main(sys.argv[1:])
