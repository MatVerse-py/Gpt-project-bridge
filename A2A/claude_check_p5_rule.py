"""Check P5-RULE: a family of helping rules with a reserve, fixed in a plan before the results, in exact numbers.
Not taken from the tool: who is hit (another formula), the step (the simulator of claude_check_p5_odc.py), the sum
over histories (one by one for small cases, in plain states without pruning for the rest), the sampled replay of the
written shock recipe, and every comparison, choice and judgement. Synthetic only."""
import contextlib, hashlib, io, json, math, os, subprocess, sys
from fractions import Fraction as F
from itertools import product
from pathlib import Path
import claude_p5_odc as p5
import claude_p5_rule as m
from claude_check_p5_odc import STOCK, bound, case, fails, step, table
HERE = Path(__file__).resolve().parent
PLAN_SHA = "780527852a51ba6811af6e5e65921ea2456efc00f212659c09a18696bd1ab23e"   # published alone, in the commit before the results

def chances(c):
    """P(who is hit): choose who follows the common draw; one draw must fall between their thresholds."""
    hit, r, out = [F(p, 100) for p in c["hit"]], F(c["common"], 100), {}
    for v in product((False, True), repeat=len(hit)):
        t = F(0)
        for follow in product((False, True), repeat=len(hit)):
            low = max([p for p, h, f in zip(hit, v, follow) if f and not h], default=F(0)); high = min([p for p, h, f in zip(hit, v, follow) if f and h], default=F(1)); w = max(F(0), high - low)
            for p, h, f in zip(hit, v, follow): w *= r if f else (1 - r) * (p if h else 1 - p)
            t += w
        if t: out[v] = t
    assert sum(out.values()) == 1; return out
def one(stock, v, c, reserve): return step(stock, v, c, reserve is not None, reserve or 0)[0]
def histories(c, reserve, steps):
    """Every history, one by one: no states merged."""
    odds = chances(c); n = len(c["hit"]); dead = gone = F(0)
    for h in product(odds, repeat=steps):
        s, w = [STOCK] * n, F(1)
        for v in h: s = one(s, v, c, reserve); w *= odds[v]
        dead += w * s.count(None) / n; gone += w * (s.count(None) == n)
    return dead, gone
def states(c, reserve, steps):
    odds = {v: float(w) for v, w in chances(c).items()}; n = len(c["hit"]); tail = len(set(c["hit"][1:])) == 1 and n > 1; now, memo = {(STOCK,) * n: 1.0}, {}
    for _ in range(steps):
        new = {}
        for s, w in now.items():
            if s not in memo:
                to = {}
                for v, o in odds.items(): z = one(s, v, c, reserve); z = (z[0], *sorted(z[1:], key=lambda x: -1 if x is None else x)) if tail else tuple(z); to[z] = to.get(z, 0) + o
                memo[s] = to
            for z, o in memo[s].items(): new[z] = new.get(z, 0) + w * o
        now = new
    assert abs(sum(now.values()) - 1) < 1e-9; return sum(w * s.count(None) for s, w in now.items()) / n, sum(w for s, w in now.items() if s.count(None) == n)
def sampled(c, reserve, runs):
    dead = []
    for r in range(runs):
        s = [STOCK] * len(c["hit"])
        for v in table(p5.SEED, r, c): s = one(s, v, c, reserve)
        dead.append(s.count(None))
    n = len(c["hit"]); return [x / n for x in dead], [float(x == n) for x in dead]
close = lambda a, b: all(abs(float(x) - y) < 1e-9 for x, y in zip(a, b))

def relation(a, b):
    if a == b: return "EQUAL"
    if a[0] <= b[0] and a[1] <= b[1]: return "BETTER"
    if a[0] >= b[0] and a[1] >= b[1]: return "WORSE"
    return "TRADE"
def expected(known, new, value, reserves):
    """The whole report, written again from the plan. value[name, reserve or None] = (loss, collapse)."""
    show = lambda x: format(round(x * 10**10) / 10**10, ".10f"); rows = []
    for c in known + new:
        iso, rule = value[c["name"], None], {r: value[c["name"], r] for r in reserves}; low = [(any(v[j] < iso[j] for v in rule.values())) for j in (0, 1)]; both = [r for r, v in rule.items() if v[0] < iso[0] and v[1] < iso[1]]
        rows.append(dict(case=c["name"], new=c in new, isolated=dict(loss=show(iso[0]), collapse=show(iso[1])),
            rules=[dict(reserve=r, loss=show(v[0]), collapse=show(v[1]), versus_isolation=relation(v, iso)) for r, v in rule.items()],
            not_beaten=[r for r, v in rule.items() if all(relation(u, v) != "BETTER" for u in rule.values())], lower_in_both=both, help="BOTH" if both else "PART" if any(low) else "NONE"))
    total = {r: sum((sum(value[c["name"], r]) for c in known), F(0)) for r in reserves}; chosen = min(reserves, key=lambda r: (total[r], r)); judged = []
    for c in new:
        v = lambda r: value[c["name"], r]
        best = min(reserves, key=lambda r: (sum(v(r)), r)); judged.append(dict(case=c["name"], versus_isolation=relation(v(chosen), v(None)), versus_reserve_0=relation(v(chosen), v(0)), not_beaten=all(relation(v(r), v(chosen)) != "BETTER" for r in reserves), best_reserve=best, extra_over_best=show(sum(v(chosen)) - sum(v(best)))))
    return rows, dict(reserve=chosen, sums=[dict(reserve=r, sum=show(total[r])) for r in reserves]), judged

def main():
  # the plan is the published one, its new cases follow from the seed, and the tool uses exactly it
  raw = (HERE / "claude_p5_rule_plan.json").read_bytes(); assert hashlib.sha256(raw).hexdigest() == PLAN_SHA; plan = json.loads(raw); o = plan["options"]; reserves = plan["reserves"]
  for i, c in enumerate(plan["new_cases"]):
    h = hashlib.sha512(f"{p5.SEED}/rule/{i}".encode()).hexdigest(); u = [int(h[8 * k:8 * k + 8], 16) for k in range(5)]; x = [o[k][u[j] % len(o[k])] for j, k in enumerate(("first_hit", "other_hit", "common", "coordination", "loss"))]
    assert c == case([x[0]] + [x[1]] * 3, *x[2:], name=f"NEW{i:02d}")
  known, new = p5.CASES, plan["new_cases"]; assert len(new) == 12 and reserves[0] == 0 and len(reserves) == 6 and m.RESERVES == reserves and m.KNOWN == known and m.NEW == new
  # by hand: with 4 and hit it owes 6; the other holds 18 + 4 = 22 and can give 22 minus the reserve
  two = case([50, 50]); assert m.after((4, 18), (True, False), 0, 0, 0) == [0, 16] and m.after((4, 18), (True, False), 0, 0, 16) == [0, 16] and m.after((4, 18), (True, False), 0, 0, 17) == [-1, 22] and m.after((4, 18), (True, False), 0, 0, None) == [-1, 22]
  assert m.after((4, 18), (True, False), 1, 50, 7) == [0, 7] and m.after((4, 18), (True, False), 1, 50, 8) == [-1, 21] and m.after((6, 18), (True, False), 0, 50, 0) == [0, 14]
  # who is hit, for every case and some harder ones
  odd = [case([20, 70, 50], 30, 1, 25), case([0, 100, 35], 60), case([40, 40, 10, 40], 50, 2), case([33, 67], 1), case([25] * 4, 100), case([10, 20, 30, 40], 75)]
  for c in known + new + odd: w, t = m.odds(c); assert {v: F(x, t) for v, x in w.items()} == chances(c), c
  # one step: 20 000 states, hits, fees, losses and reserves against the other simulator, units conserved there
  import random
  g = random.Random(p5.SEED)
  for _ in range(20000):
    n = g.randint(1, 5); s = tuple(g.choice((-1, g.randint(0, 14), g.randint(0, 50))) for _ in range(n)); v = tuple(g.random() < .5 for _ in s); c = case([1] * n, 0, g.randint(0, 4), g.choice((0, 25, 50, 99))); r = g.choice((None, 0, g.randint(0, 30)))
    want = one([None if x < 0 else x for x in s], v, c, r); assert m.after(s, v, c["coordination"], c["loss"], r) == [-1 if x is None else x for x in want], (s, v, c, r)
  # the sum: exactly equal to adding every history, then equal to unmerged weights at full length
  for c, t in [(two, 4), (case([30, 80], 40, 1, 25), 5), (case([0, 100], 20, 2), 5), (case([25]), 8)] + [(x, 3) for x in odd[:2]]:
    for r in (None, 0, 3, 8): assert m.exact(c, r, t) == histories(c, r, t), (c, r)
  light = {"NEW00", "NEW01", "NEW03", "NEW07", "NEW11", "COMMON0-FEE2", "COMMON50-FEE2", "COMMON100-FEE0", "COMMON100-FEE1", "COMMON100-FEE2"}
  for c in known + new + odd:
    for r in (None, *reserves): assert close(m.exact(c, r, 5), states(c, r, 5)), (c, r)
  # the published result: one run, its exact values caught on the way out
  with contextlib.redirect_stdout(io.StringIO()) as out: m.main(["--json"])
  text = out.getvalue(); doc = json.loads(text); value = dict(m.values()); assert set(value) == {(c["name"], r) for c in known + new for r in (None, *reserves)} and all(type(x) is F for v in value.values() for x in v)
  for c in known + new:
    if c["name"] in light:
      for r in (None, *reserves): assert close(value[c["name"], r], states(c, r, 10)), (c, r)
  heavy = [(c, r) for c in known + new if c["name"] not in light for r in (0, 12, 20)]; k = 2 * len(heavy)
  for c, r in heavy:                                   # the recipe of P5-ODC replayed, against the exact value
    for got, real in zip(sampled(c, r, 400), value[c["name"], r]): _, low, high = bound(got, k); assert low <= real <= high, (c, r, low, float(real), high)
  # isolation does not depend on what only the group shares; with a reserve nobody exceeds and no fee, a rule is isolation
  for c in known + new:
    a = value[c["name"], None]; assert a[0] == sum(m.exact(case([p]), None)[0] for p in c["hit"]) / len(c["hit"])
  for c in (case([60, 25, 25], 50), case([25] * 4, 50)): assert m.exact(c, 50) == m.exact(c, None) != m.exact(c, 0)
  for name in ("COMMON100-FEE0", "COMMON100-FEE1", "COMMON100-FEE2"): assert all((value[name, r] == value[name, None]) if name.endswith("FEE0") else relation(value[name, r], value[name, None]) == "WORSE" for r in reserves)
  # differences too small for the second route to see must be exact ties, or the words below would rest on noise
  for c in known + new:
    v = [value[c["name"], r] for r in (None, *reserves)]
    assert all(a[j] == b[j] or abs(a[j] - b[j]) > 1e-8 for a in v for b in v for j in (0, 1)), c["name"]
  rows, choice, judged = expected(known, new, value, reserves); assert (doc["rows"], doc["choice"], doc["judged"]) == (rows, choice, judged)
  assert doc["plan_sha256"] == PLAN_SHA and [r["new"] for r in rows] == [False] * 11 + [True] * 12 and any(r["help"] == "NONE" for r in rows)
  # the words on invented values: ties, differences of 1e-60, a choice that must ignore the new cases
  tiny = F(1, 10**60)
  for t in range(300):
    a, b = [dict(c) for c in known[:2]], [dict(c) for c in new[:2]]; pool = [F(1, 2), F(1, 2) + tiny, F(1, 2) - tiny, F(1, 3), F(2, 3)]
    val = {(c["name"], r): (g.choice(pool), g.choice(pool)) for c in a + b for r in (None, *reserves)}; got = m.report(a, b, val); assert (got["rows"], got["choice"], got["judged"]) == expected(a, b, val, reserves)
    other = {k: v if k[0] in {c["name"] for c in a} else (g.choice(pool), g.choice(pool)) for k, v in val.items()}; assert m.report(a, b, other)["choice"] == got["choice"]
  for bad in (-1, 1.0, True, "4"): assert fails(m.exact, two, bad), bad
  for bad in (case([]), case([101]), case([25], 101), case([25], 0, 0, 100), dict(case([25]), x=1)): assert fails(m.exact, bad, 0), bad
  # the command line: same bytes in any process, language and folder; the table carries the hash and says what it does not prove
  cli = lambda *a, cwd=HERE, **e: subprocess.run([sys.executable, "-B", str(HERE / "claude_p5_rule.py"), *a], cwd=cwd, capture_output=True, env=dict(os.environ, **e))
  a, b = cli("--case", "NEW01", PYTHONHASHSEED="1", LC_ALL="C"), cli("--case", "NEW01", cwd="/", PYTHONHASHSEED="2"); assert a.returncode == 0 and a.stdout == b.stdout and json.loads(a.stdout) == next(r for r in rows if r["case"] == "NEW01")
  for bad in (("--x",), ("--case", "NOPE"), ("--case",)): assert cli(*bad).returncode not in (0, None)
  with contextlib.redirect_stdout(io.StringIO()) as out: m.main([])
  said = out.getvalue(); assert hashlib.sha256(text.encode()).hexdigest() in said and all(r["case"] in said for r in rows) and "not evidence" in said
  print("P5-RULE ok")
if __name__ == "__main__": main()
