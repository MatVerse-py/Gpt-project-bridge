"""Check P5-ODC: isolated x cooperative under the same budget and the same shocks, fixed seed, honest uncertainty,
and cases where cooperating loses. Synthetic numbers only. Three things here do not reuse the benchmark's code:
the shocks are derived again from the written recipe, every run is replayed by another simulator, and the true
expected values come from adding up every possible history, so the sampled intervals are compared with the truth."""
import hashlib, json, math, os, subprocess, sys
from itertools import product
from pathlib import Path
import claude_p5_odc as m
HERE = Path(__file__).resolve().parent
STOCK, INCOME, SHOCK, STEPS = 10, 4, 14, 10
case = lambda hit, common=0, coordination=0, loss=0, name="X": dict(name=name, hit=list(hit), common=common, coordination=coordination, loss=loss)
def fails(f, *a):
    try: f(*a)
    except (AssertionError, ValueError): return True
    return False

def table(seed, run, c):
    """The recipe in the docstring of the benchmark, written again."""
    out = []
    for t in range(STEPS):
        h = hashlib.sha512(f"{seed}/{run}/{t}".encode("ascii")).hexdigest(); u = [int(h[8 * i:8 * i + 8], 16) for i in range(16)]
        less = lambda x, pct: x * 100 < pct * 2**32
        out.append([less(u[0], p) if less(u[1 + 2 * i], c["common"]) else less(u[2 + 2 * i], p) for i, p in enumerate(c["hit"])])
    return out

def step(stock, hit, c, together, keep=0):
    """One step on a list of stocks, None = dead. Returns stocks and (income, paid, coordination, lost)."""
    alive = [i for i, s in enumerate(stock) if s is not None]; fee = c["coordination"] if together and len(alive) > 1 else 0
    new = {i: stock[i] + INCOME - fee - (SHOCK if hit[i] else 0) for i in alive}; lost = given = 0
    if together:
        for i in sorted((i for i in alive if new[i] < 0), key=lambda i: (-new[i], i)):
            send = math.ceil(-new[i] * 100 / (100 - c["loss"])); free = {j: new[j] - keep for j in alive if new[j] > keep}
            if sum(free.values()) < send: break
            for _ in range(send): j = min(free, key=lambda j: (-free[j], j)); free[j] -= 1; new[j] -= 1
            lost += send + new[i]; new[i] = 0
    dead = [i for i in alive if new[i] < 0]
    paid = sum(SHOCK for i in alive if hit[i]) + sum(new[i] for i in dead)          # a dead agent paid only what it had
    return [None if s is None or new[i] < 0 else new[i] for i, s in enumerate(stock)], (INCOME * len(alive), paid, fee * len(alive), lost)
def replay(c, shocks, together):
    stock, total = [STOCK] * len(c["hit"]), [0] * 4
    for hit in shocks: stock, x = step(stock, hit, c, together); total = [a + b for a, b in zip(total, x)]
    return dict(zip(("dead", "final", "income", "paid", "coordination", "lost"), (stock.count(None), sum(s or 0 for s in stock), *total)))

def exact(c, together, keep=0):
    """(expected share of dead agents, probability that all die), adding every history with its weight."""
    n, r, q = len(c["hit"]), c["common"] / 100, c["hit"][-1] / 100; odds = {}
    assert r == 0 or len(set(c["hit"])) == 1                                        # the mixture below needs equal agents
    for v in product((False, True), repeat=n):
        odds[v] = sum((q if g else 1 - q) * math.prod(r * (x == g) + (1 - r) * (p / 100 if x else 1 - p / 100) for x, p in zip(v, c["hit"])) for g in (False, True))
    first = sum(p != c["hit"][-1] for p in c["hit"]); now = {(STOCK,) * n: 1.0}
    for _ in range(STEPS):
        nxt = {}
        for s, w in now.items():
            for v, o in odds.items():
                if o:
                    z = step(s, v, c, together, keep)[0]; z = (*z[:first], *sorted(z[first:], key=lambda x: -1 if x is None else x)); nxt[z] = nxt.get(z, 0) + w * o
        now = nxt
    assert abs(sum(now.values()) - 1) < 1e-9
    return sum(w * s.count(None) for s, w in now.items()) / n, sum(w for s, w in now.items() if s.count(None) == n)

def fair(mod, runs=40):
    """Same budget, same shocks, and every unit accounted for, in every case."""
    for c in mod.CASES:
        for r in range(runs):
            t = [list(x) for x in mod.shocks(mod.SEED, r, c)]; assert t == table(mod.SEED, r, c), "shocks differ from the recipe"
            for together in (False, True):
                a = mod.play(c, t, together); assert a == replay(c, t, together), (c["name"], r, together, a)
                assert STOCK * len(c["hit"]) + a["income"] == a["final"] + a["paid"] + a["coordination"] + a["lost"] and (together or a["coordination"] == a["lost"] == 0)
def paired(mod):
    """What bench really hands to the two policies."""
    seen, real = [], mod.play
    def spy(c, t, together): seen.append((c["name"], together, json.dumps([list(map(int, x)) for x in t]))); return real(c, t, together)
    mod.play = spy
    try: mod.bench(mod.CASES[:3], mod.SEED, 5)
    finally: mod.play = real
    sides = [sorted((n, t) for n, k, t in seen if k is side) for side in (False, True)]; assert sides[0] == sides[1] and len(sides[0]) == 15
    for name in {n for n, _, _ in seen}:
        c = next(c for c in mod.CASES if c["name"] == name); assert sorted(t for n, t in sides[0] if n == name) == sorted(json.dumps([list(map(int, x)) for x in table(mod.SEED, r, c)]) for r in range(5))

def bound(values, comparisons):
    """Empirical Bernstein interval (Maurer and Pontil 2009, theorem 4), two-sided, values in [-1, 1]."""
    n = len(values); mean = sum(values) / n; var = sum((v - mean)**2 for v in values) / (n - 1); l = math.log(4 * comparisons / .05)
    w = math.sqrt(2 * var * l / n) + 14 * l / (3 * (n - 1)); return mean, max(-1, mean - w), min(1, mean + w)
def verdict(low, high): return "COOPERATION_BETTER" if low > 0 else "COOPERATION_WORSE" if high < 0 else "NOT_DISTINGUISHED"

def main():
  assert (m.SEED, m.STOCK, m.INCOME, m.SHOCK, m.STEPS) == (510859281488, STOCK, INCOME, SHOCK, STEPS) and len({c["name"] for c in m.CASES}) == len(m.CASES)
  # by hand: A is hit twice, then both are hit. Alone, B survives; together, the help given to A kills B too
  c = case([50, 50]); t = [[True, False], [True, False], [True, True]]
  assert m.play(c, t, False) == dict(dead=1, final=8, income=20, paid=32, coordination=0, lost=0) and m.play(c, t, True) == dict(dead=2, final=0, income=24, paid=44, coordination=0, lost=0)
  assert m.play(c, t[:2], False)["dead"] == 1 and m.play(c, t[:2], True)["dead"] == 0        # and one step earlier, helping was right
  assert m.play(case([50, 50], loss=50), t[:2], True)["dead"] == 1                            # 10 needed, 20 to send, 18 available
  assert m.play(case([50]), [[False]], True) == m.play(case([50]), [[False]], False)          # nobody to cooperate with, nothing to pay
  fair(m); paired(m)
  # the checks above notice a benchmark that favours one side
  play, shocks, cases = m.play, m.shocks, m.CASES
  def extra(c, t, k): a = play(c, t, k); return dict(a, final=a["final"] + k, income=a["income"] + k)
  for name, cheat in (("play", extra), ("play", lambda c, t, k: play(dict(c, coordination=0), t, k)), ("play", lambda c, t, k: play(dict(c, loss=0), t, k)), ("play", lambda c, t, k: play(c, t[1:] + t[:1] if k else t, k)),
                      ("shocks", lambda s, r, c: shocks(s, r + 1, c)), ("shocks", lambda s, r, c: shocks(s, r, dict(c, common=0)))):
    setattr(m, name, cheat)
    try: assert fails(fair, m), "an unfair benchmark passed"
    finally: m.play, m.shocks = play, shocks
  calls = []
  def fresh(s, r, c): calls.append(1); return shocks(s, len(calls), c)
  m.shocks = fresh
  try: assert fails(paired, m), "other shocks passed"
  finally: m.shocks = shocks
  # isolated agents face the same odds whatever is shared; only the joint risk changes
  grid = {(c["common"], c["coordination"]): c for c in cases if c["loss"] == 0 and len(set(c["hit"])) == 1}; assert len({x for x, _ in grid}) >= 3 and len({y for _, y in grid}) >= 3 and len({tuple(c["hit"]) for c in grid.values()}) == 1
  alone = {}                                                                          # fee and transport loss do not exist for isolated agents
  for c in cases: alone.setdefault((tuple(c["hit"]), c["common"]), exact(c, False))
  truth = {c["name"]: (alone[tuple(c["hit"]), c["common"]], exact(c, True)) for c in cases}
  assert max(abs(truth[c["name"]][0][0] - truth[cases[0]["name"]][0][0]) for c in grid.values()) < 1e-9
  # every published number recomputed; every interval holds the true value; no verdict against the truth
  rows = m.bench(); k = 2 * len(rows); assert [r["case"] for r in rows] == [c["name"] for c in cases] and all(r["runs"] == m.RUNS >= 2000 for r in rows); said = {}
  for c, r in zip(cases, rows):
    a, b = ([replay(c, t, side) for t in (table(m.SEED, i, c) for i in range(m.RUNS))] for side in (False, True)); n = len(c["hit"])
    assert r["runs_that_differ"] == sum(x["dead"] != y["dead"] for x, y in zip(a, b))
    for j, (what, f) in enumerate((("loss", lambda x: x["dead"] / n), ("collapse", lambda x: float(x["dead"] == n)))):
      q = r[what]; u, v = list(map(f, a)), list(map(f, b)); d, low, high = bound([x - y for x, y in zip(u, v)], k); real = truth[c["name"]][0][j] - truth[c["name"]][1][j]
      for key, x in (("isolated", sum(u) / len(u)), ("cooperative", sum(v) / len(v)), ("difference", d)): assert abs(float(q[key]) - x) <= .000051, (c["name"], what, key, q, x)
      assert low - .000101 <= float(q["low"]) <= low + 1e-9 and high - 1e-9 <= float(q["high"]) <= high + .000101, (c["name"], what, q, low, high)   # rounded outwards only
      assert q["verdict"] == verdict(float(q["low"]), float(q["high"])); assert float(q["low"]) <= real <= float(q["high"]), (c["name"], what, q, real); said.setdefault((what, q["verdict"]), []).append(c["name"])
  # cooperating wins somewhere, loses somewhere, and somewhere saves agents on average while making total ruin more likely
  assert said["loss", "COOPERATION_BETTER"] and said["loss", "COOPERATION_WORSE"] and set(said["loss", "COOPERATION_BETTER"]) & set(said["collapse", "COOPERATION_WORSE"]), said
  assert any("NOT_DISTINGUISHED" in (r["loss"]["verdict"], r["collapse"]["verdict"]) for r in rows)                                    # doubt is reported as doubt
  same = next(r for c, r in zip(cases, rows) if c["common"] == 100 and c["coordination"] == 0); assert same["runs_that_differ"] == 0 and same["loss"]["difference"] == "0.0000"   # one shared fate and no fee: nothing to gain
  # other seeds: the intervals miss the truth no more often than they admit, and the seed does matter
  few = [c for c in cases if c["common"] == 50]; miss = 0; seen = set()
  for s in range(40):
    x = m.bench(few, s, 200); seen.add(json.dumps(x)); miss += any(not float(r[w]["low"]) <= truth[r["case"]][0][j] - truth[r["case"]][1][j] <= float(r[w]["high"]) for r in x for j, w in enumerate(("loss", "collapse")))
  assert miss <= 2 and len(seen) == 40, miss
  for bad in (case([]), case([25] * 8), case([101]), case([-1]), case([25.0]), case([True]), case([25], 101), case([25], 0, INCOME + 1), case([25], 0, -1), case([25], 0, 0, 100), dict(case([25]), x=1)): assert fails(m.bench, [bad], 1, 10), bad
  for runs in (0, 1, -5): assert fails(m.bench, few, 1, runs)
  assert fails(m.bench, [], 1, 10) and fails(m.bench, [few[0], few[0]], 1, 10)
  # the command line: same bytes in any process, language and folder; the table says what it does not prove
  cli = lambda *a, cwd=HERE, **e: subprocess.run([sys.executable, "-B", str(HERE / "claude_p5_odc.py"), *a], cwd=cwd, capture_output=True, env=dict(os.environ, **e))
  a, b = cli("--json", PYTHONHASHSEED="1", LC_ALL="C"), cli("--json", cwd="/", PYTHONHASHSEED="2", TZ="Asia/Tokyo"); assert a.returncode == 0 and a.stdout == b.stdout and json.loads(a.stdout)["rows"] == rows
  x = cli(); text = x.stdout.decode(); assert x.returncode == 0 and hashlib.sha256(a.stdout).hexdigest() in text and all(r["case"] in text for r in rows) and "chosen" in text and "not evidence" in text; assert cli("--x").returncode not in (0, None)
  print("P5-ODC ok")
  # the benchmark knows one way of helping; another one changes the answer, by exact count
  c = next(c for c in cases if c["name"] == "DRAIN"); full, kept = truth["DRAIN"][1], exact(c, True, 12)
  if kept[0] < full[0] - .01 and kept[1] < full[1] - .01: print(f"LIMIT: a rule where helpers keep a reserve loses less than the only rule tested, loss {kept[0]:.4f} x {full[0]:.4f}, collapse {kept[1]:.4f} x {full[1]:.4f}")
if __name__ == "__main__": main()
