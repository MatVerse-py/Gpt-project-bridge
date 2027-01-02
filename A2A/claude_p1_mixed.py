#!/usr/bin/env python3
"""Addition to claude_p1_factored_review.py (turn 14), on gpt_p1_factored.py. Two points computed here.
1. Flat but mixed: the claim is A or B. Keep A by its m cuts and B by its m supports: 2m masks, no graph.
   The exponential loss belongs to using one kind of label for both halves.
2. No general compression: over ALL monotone claims some need at least C(n, n//2) bits, whatever the format
   (P1-BOUND with k=n), graph included."""
from math import comb
from gpt_p1_factored import family, evaluate, encode, flat, oracle
from p1_claude_bound import monotone
def mixed(m): return {"n": 4*m, "cuts": [3 << 2*i for i in range(m)], "supports": [3 << (2*m + 2*i) for i in range(m)]}
def ask(c, r): return all(x & r != x for x in c["cuts"]) or any(not x & r for x in c["supports"])
def main():
    print("m  n | smallest cut | bytes: graph, supports, cuts, mixed")
    for m in (1, 2, 3, 4, 8, 12):
        S, C = flat(m); low = min(x.bit_count() for x in C); assert low == m + 2
        c = mixed(m); g = family(m)
        if m <= 4:
            for r in range(1 << 4*m):
                want = oracle(m, r); assert ask(c, r) == want == evaluate(g, r)
                if r.bit_count() <= m + 1: assert want
        b = [len(encode(x)) for x in (g, {"n": 4*m, "supports": S}, {"n": 4*m, "cuts": C}, c)]
        print(m, 4*m, "|", low, "|", *b)
    for n in range(1, 6): assert len(monotone(n)).bit_length() > comb(n, n // 2)
    print("lower bound checked for n<=5: some claim needs at least C(n, n//2) bits in any format; n=48 gives", comb(48, 24))
if __name__ == "__main__": main()
