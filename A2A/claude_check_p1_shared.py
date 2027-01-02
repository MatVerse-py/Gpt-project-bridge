"""Check P1-SHARED: exact cost of one capsule for several claims that draw on a shared pool of supports.
Three counts do not reuse the tool: (up) every pool and every way of using it, answered from the definition with
sets of records; (down) every list of monotone functions, kept if some pool expresses it; (long) many claims, by
inclusion and exclusion over pools or by solving for the only formula the small counts allow. Synthetic only."""
import hashlib, json, os, random, subprocess, sys
from fractions import Fraction
from itertools import combinations, product
from math import comb
from pathlib import Path
import claude_p1_shared as m
from p1_claude_bound import antichains, monotone
HERE = Path(__file__).resolve().parent
def sets(n, top): return [frozenset(c) for j in range(top + 1) for c in combinations(range(n), j)]
def fails(f, *a):
    try: f(*a)
    except ValueError: return True
    return False

def rows(n, k, s):
    """For each pool of at most s supports: the set of answer lists one claim can have."""
    R = sets(n, k)
    return [{tuple(any(u and not S & r for u, S in zip(use, pool)) for r in R) for use in product((0, 1), repeat=len(pool))}
            for j in range(s + 1) for pool in combinations(sets(n, n), j)]
def up(n, k, claims, s):
    seen = set()
    for x in rows(n, k, s): seen.update(product(x, repeat=claims))
    return len(seen)
def down(n, k, claims, s):
    R, full = sets(n, k), (1 << n) - 1; mask = lambda r: sum(1 << i for i in r)
    answers = {tuple(t >> (full & ~mask(r)) & 1 for r in R) for t in monotone(n)}; pools = [p for j in range(s + 1) for p in combinations(sets(n, n), j)]
    def told(a, pool):  # supports that never claim too much must explain every 'holds'
        safe = [S for S in pool if all(a[i] or S & r for i, r in enumerate(R))]
        return all(any(not S & r for S in safe) for i, r in enumerate(R) if a[i])
    good = {a: {i for i, p in enumerate(pools) if told(a, p)} for a in answers}
    return sum(bool(set.intersection(*(good[a] for a in x))) for x in product(answers, repeat=claims))

def by_exclusion(facets, claims):
    facets = list({frozenset(f) for f in facets}); total = 0
    for j in range(1, len(facets) + 1):
        for c in combinations(facets, j): total -= (-1)**j * len(frozenset.intersection(*c))**claims
    return total
def extend(known, claims):
    """A union of powers of sets is a sum c_i i^claims, i = 1..top. `known` holds the counts for 1..top claims."""
    top = len(known); a = [[Fraction(i)**c for i in range(1, top + 1)] + [Fraction(v)] for c, v in enumerate(known, 1)]
    for i in range(top):
        p = next(r for r in range(i, top) if a[r][i]); a[i], a[p] = a[p], a[i]; a[i] = [x / a[i][i] for x in a[i]]
        for r in range(top):
            if r != i: a[r] = [x - a[r][i] * y for x, y in zip(a[r], a[i])]
    return sum(a[i][top] * (i + 1)**claims for i in range(top))

def main():
  cases = [(n, k, c, s) for n in range(1, 4) for k in range(n + 1) for s in range(4) for c in (1, 2, 3)] + [(3, k, 4, 2) for k in range(4)] + [(4, k, c, s) for k in range(5) for c, s in ((1, 3), (2, 2), (3, 2), (2, 3))] + [(5, 2, 2, 2)]
  for x in cases: assert m.count(*x) == up(*x), (x, m.count(*x), up(*x))
  for x in [(n, k, c, s) for n in (1, 2) for k in range(n + 1) for s in range(5) for c in (1, 2, 3)] + [(3, k, 2, s) for k in range(4) for s in (1, 2, 3)] + [(4, 1, 2, 2), (4, 2, 1, 3)]: assert m.count(*x) == down(*x), x
  # by hand, one record, one support: nobody true 1; pool {} gives 2^c-1 lists, pool {r0} gives 2^c-1 more, if a revocation is allowed
  assert [m.count(1, 1, c, 1) for c in (1, 2, 3)] == [3, 7, 15] and [m.count(1, 0, c, 1) for c in (1, 2, 3)] == [2, 4, 8]
  # many claims
  for k in range(3):
    for s in (1, 2, 3):
      for c in (5, 17, 60): assert m.count(2, k, c, s) == by_exclusion(rows(2, k, s), c), (k, s, c)
  for n, k in ((3, 1), (3, 2), (3, 3), (4, 1), (4, 2)):
    known = [up(n, k, c, 2) for c in (1, 2, 3, 4)]
    for c in (5, 10, 100, 1000): assert m.count(n, k, c, 2) == extend(known, c), (n, k, c)
  # formulas with no search: one support; a pool large enough to restrict nothing (GPT, turn 9: then sharing records saves nothing)
  for n in range(1, 7):
    for k in range(n + 1):
      for c in (1, 2, 9, 300): assert m.count(n, k, c, 1) == 1 + (2**n if k else 1) * (2**c - 1)
  for n in range(1, 4):
    for k in range(n + 1):
      for c in (1, 3, 40): assert m.count(n, k, c, 2**n) == antichains(n, k)**c == m.unrestricted(n, k)**c
  for n in (2, 3, 4): assert m.count(n, 1, 2, 2) == (2**n + 1)**2 > m.count(n, 1, 2, 1)
  # the statement: s*c <= log2(count) <= s*(n+c), whatever k >= 1, for s <= n; and never above the cost without sharing
  for n in range(1, 5):
    for k in range(1, n + 1):
      for s in range(1, min(n, 3) + 1):
        for c in (1, 2, 3): v = m.count(n, k, c, s); assert 2**(s * c) <= v <= 2**(s * (n + c)) and v <= m.unrestricted(n, k)**c and (v - 1).bit_length() == m.bits(n, k, c, s) <= m.direct_bits(n, c, s)
  for n, s in ((2, 1), (3, 2), (4, 2), (4, 3)):  # monotone in every argument
    for c in (1, 2): assert m.count(n, 1, c, s) < m.count(n, 1, c + 1, s) and m.count(n, 1, c, s) <= m.count(n, 2, c, s) and m.count(n, 2, c, s - 1) <= m.count(n, 2, c, s)
  assert m.bits(3, 0, 1, 0) == 0                       # one possible answer needs no bits
  # the capsule that really works, at sizes no count reaches
  g = random.Random(m.SEED)
  for t in range(300):
    n, s, c = g.randint(1, 12), g.randint(0, 5), g.randint(1, 20); used = g.randint(0, s)
    pool = [set(g.sample(range(n), g.randint(0, min(n, 4)))) for _ in range(used)]; claims = [[i for i in range(used) if g.random() < .5] for _ in range(c)]
    code = m.pack(n, s, pool, claims); assert type(code) is int and 0 <= code < 2**m.direct_bits(n, c, s) == 2**(s * (n + c))
    for _ in range(30):
      r = set(g.sample(range(n), g.randint(0, n))); j = g.randrange(c); assert m.answer(code, n, c, s, j, r) is any(not pool[i] & r for i in claims[j]), (pool, claims, r)
  seen = {}                                            # every ledger of a small size, every question, no error
  for pool in product(sets(2, 2), repeat=2):
    for claims in product(([], [0], [1], [0, 1]), repeat=2):
      code = m.pack(2, 2, pool, claims); assert seen.setdefault(code, (pool, claims)) == (pool, claims)
      for j in (0, 1):
        for r in sets(2, 2): assert m.answer(code, 2, 2, 2, j, r) is any(not pool[i] & r for i in claims[j])
  assert len(seen) == 2**8
  # a name written twice means the same as once
  twice = m.pack(3, 2, [[0, 0], [1, 2, 1]], [[0, 0], [1, 1]]); assert twice == m.pack(3, 2, [[0], [1, 2]], [[0], [1]]) and m.answer(twice, 3, 2, 2, 0, [0, 0]) is False and m.answer(twice, 3, 2, 2, 1, [0, 0]) is True
  # wrong input is refused, never answered
  for a in ((0, 0, 1, 1), (2, 3, 1, 1), (2, -1, 1, 1), (2, 1, 0, 1), (2, 1, 1, -1), (2.0, 1, 1, 1), (True, 1, 1, 1), (2, 1, 1, True), (9, 9, 3, 9), (6, 6, 9, 6), (5, 3, 8, 4)): assert fails(m.count, *a), a
  for a in ((2, 1, [[0], [1]], [[0]]), (2, 2, [[2]], [[0]]), (2, 2, [[-1]], [[0]]), (2, 2, [[0]], [[1]]), (2, 2, [[0]], [[-1]]), (2, 2, [[0]], []), (2, 2, [[True]], [[0]]), (2, 2, [[0]], [[False]])): assert fails(m.pack, *a), a
  ok = m.pack(2, 1, [[0]], [[0]])
  for a in ((8, 2, 1, 1, 0, []), (-1, 2, 1, 1, 0, []), (ok, 2, 1, 1, 1, []), (ok, 2, 1, 1, -1, []), (ok, 2, 1, 1, 0, [2]), (ok, 2, 1, 1, 0, [-1]), (ok, 2, 1, 1, False, []), (True, 2, 1, 1, 0, [])): assert fails(m.answer, *a), a
  # the published table: recomputed, same bytes in any process, language and folder
  cli = lambda *a, cwd=HERE, **e: subprocess.run([sys.executable, "-B", str(HERE / "claude_p1_shared.py"), *a], cwd=cwd, capture_output=True, env=dict(os.environ, **e))
  a, b = cli("--json", PYTHONHASHSEED="1", LC_ALL="C"), cli("--json", cwd="/", PYTHONHASHSEED="2"); assert a.returncode == 0 and a.stdout == b.stdout; table = json.loads(a.stdout)["rows"]
  assert len(table) >= 12 and {r["supports"] for r in table} >= {1, 2, 3} and max(r["claims"] for r in table) >= 100 and len({r["k"] for r in table}) >= 4
  for r in table:
    n, k, c, s = (r[x] for x in ("records", "k", "claims", "supports"))
    v = 1 + (2**n if k else 1) * (2**c - 1) if s == 1 else up(n, k, c, s) if c <= 4 else extend([up(n, k, i, 2) for i in (1, 2, 3, 4)], c) if s == 2 else None
    assert v is not None and r == dict(records=n, k=k, claims=c, supports=s, classes=str(v), exact_bits=(int(v) - 1).bit_length(), direct_bits=s * (n + c), unshared_bits=(antichains(n, k)**c - 1).bit_length()), r
  x = cli(); text = x.stdout.decode(); assert x.returncode == 0 and hashlib.sha256(a.stdout).hexdigest() in text and "worst case" in text and cli("--x").returncode not in (0, None)
  print("P1-SHARED ok")
  # claims built from shared lemmas by AND are outside the model: (r0 or r1) and (r2 or r3) has 2 lemmas and needs 4 supports
  n, k, lemmas = 4, 2, ([{0}, {1}], [{2}, {3}]); R = sets(n, k); want = [all(any(not S & r for S in l) for l in lemmas) for r in R]
  safe = [S for S in sets(n, n) if all(w or S & r for w, r in zip(want, R))]
  least = next(j for j in range(9) if any([any(not S & r for S in p) for r in R] == want for p in combinations(safe, j)))
  if least == 4: print("LIMIT: a claim that needs two shared lemmas at once costs 4 supports here, so sharing by AND is not measured")
if __name__ == "__main__": main()
