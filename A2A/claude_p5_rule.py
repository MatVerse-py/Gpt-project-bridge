#!/usr/bin/env python3
"""P5-RULE: does a reserve kept by the helpers change the verdict of P5-ODC? Exact numbers, no sampling.
Usage: claude_p5_rule.py [--json]. Standard library, claude_p5_odc.py and claude_p5_rule_plan.json (read only).

Model. Everything is as in claude_p5_odc.py (stock, income, shock, steps, fee, loss on the way, order of debts, richest helper
first) except one number: a helper gives only what it holds above the reserve. Reserve 0 is the rule of P5-ODC.
The family of reserves, the cases and the way of choosing were written in the plan before the results.
Exact. Every state the group can reach is kept with its integer weight, so loss (expected share of dead agents) and
collapse (probability that all die) are fractions, and rules are compared without rounding or intervals.
Hit chances are the percentages of the case; the 32-bit recipe of P5-ODC differs from them by less than 2^-32 per draw.
"""
import functools, hashlib, json, sys
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction
from itertools import product
from math import gcd
from pathlib import Path
import claude_p5_odc as p5
PLAN = Path(__file__).resolve().parent / "claude_p5_rule_plan.json"
DEAD = -1

def odds(c):
    """{who is hit: integer weight}, total. Agents under the common event share one draw, each with its own threshold."""
    hit, r, cuts, out = c["hit"], c["common"], sorted({0, 100, *c["hit"]}), {}
    for v in product((False, True), repeat=len(hit)):
        w = 0
        for a, b in zip(cuts, cuts[1:]):                      # the common draw falls between a% and b%
            x = b - a
            for p, h in zip(hit, v): x *= 100 * r * (h == (b <= p)) + (100 - r) * (p if h else 100 - p)
            w += x
        if w: out[v] = w
    g = gcd(*out.values()); return {v: w // g for v, w in out.items()}, sum(out.values()) // g

def after(stock, hit, fee, loss, reserve):
    """Stocks after one step. reserve None: isolated. A dead agent is -1 and stays so."""
    alive = [i for i, x in enumerate(stock) if x >= 0]; gain = p5.INCOME - (fee if reserve is not None and len(alive) > 1 else 0)
    s = [x if x < 0 else x + gain - p5.SHOCK if h else x + gain for x, h in zip(stock, hit)]; owing = [(-s[i], i) for i in alive if s[i] < 0]
    if not owing: return s
    if reserve is not None:
        owing.sort(); give = [i for i in alive if s[i] > reserve]
        for debt, i in owing:
            send = -(-100 * debt // (100 - loss))
            if send > sum([s[j] - reserve for j in give]): break
            for _ in range(send):                             # one unit at a time from the richest, lower index first
                top = give[0]
                for j in give:
                    if s[j] > s[top]: top = j
                s[top] -= 1
            s[i] = 0
    return [x if x >= 0 else DEAD for x in s]

def exact(c, reserve, steps=None):
    """(loss, collapse) as fractions. Neighbours with the same hit chance are interchangeable, so their stocks are sorted.
    An agent loses at most `worst` in a step: a group whose living members all hold worst * (steps left) has no more deaths."""
    p5.validate(c)
    if reserve is not None and (type(reserve) is not int or reserve < 0): raise ValueError("invalid reserve")
    steps = p5.STEPS if steps is None else steps; hit = c["hit"]; n = len(hit); weight, total = odds(c); worst = p5.SHOCK + c["coordination"] - p5.INCOME
    runs, moves = [0] + [i for i in range(1, n) if hit[i] != hit[i - 1]] + [n], {}; now, dead, gone = {(p5.STOCK,) * n: 1}, 0, 0
    for left in range(steps, -1, -1):
        new, scale = {}, total**left
        for stock, w in now.items():
            if all([x < 0 or x >= worst * left for x in stock]):
                k = stock.count(DEAD); dead += k * w * scale; gone += w * scale if k == n else 0; continue
            if left == 1:                                     # last step: only the number of dead matters
                for v, o in weight.items(): k = after(stock, v, c["coordination"], c["loss"], reserve).count(DEAD); dead += k * w * o; gone += w * o if k == n else 0
                continue
            if stock not in moves:
                to = moves[stock] = {}
                for v, o in weight.items():
                    s = after(stock, v, c["coordination"], c["loss"], reserve); z = ()
                    for a, b in zip(runs, runs[1:]): z += tuple(sorted(s[a:b]))
                    to[z] = to.get(z, 0) + o
            for z, o in moves[stock].items(): new[z] = new.get(z, 0) + w * o
        now = new
    return Fraction(dead, n * total**steps), Fraction(gone, total**steps)

_plan = json.loads(PLAN.read_text(encoding="utf-8"))
RESERVES, KNOWN, NEW = _plan["reserves"], p5.CASES, _plan["new_cases"]
NOTE = ("Synthetic model. The plan was written by the author of the tool, who also chose the known cases and the ranges the new ones were drawn from: "
        "how many cases each side wins is not evidence about real organisms, teams or models. One family of rules, four agents, one kind of shock, ten steps.")

def _job(x): return x[0]["name"], x[1], exact(*x)
@functools.cache
def values():
    """{(case, reserve or None): (loss, collapse)} for the whole plan; two processes, about half a minute."""
    jobs = [(c, r) for c in KNOWN + NEW for r in (None, *RESERVES)]
    with ProcessPoolExecutor(2) as pool: return {(n, r): v for n, r, v in pool.map(_job, jobs)}

def versus(a, b):
    if a == b: return "EQUAL"
    return "BETTER" if a[0] <= b[0] and a[1] <= b[1] else "WORSE" if b[0] <= a[0] and b[1] <= a[1] else "TRADE"
def show(x): return f"{round(x * 10**10) / 10**10:.10f}"
def row(c, new, iso, rule):
    both = [r for r, v in rule.items() if v[0] < iso[0] and v[1] < iso[1]]; some = any(v[0] < iso[0] or v[1] < iso[1] for v in rule.values())
    return dict(case=c["name"], new=new, isolated=dict(loss=show(iso[0]), collapse=show(iso[1])),
                rules=[dict(reserve=r, loss=show(v[0]), collapse=show(v[1]), versus_isolation=versus(v, iso)) for r, v in rule.items()],
                not_beaten=[r for r, v in rule.items() if not any(versus(u, v) == "BETTER" for u in rule.values())], lower_in_both=both, help="BOTH" if both else "PART" if some else "NONE")

def report(known, new, val):
    of = lambda c: {r: val[c["name"], r] for r in RESERVES}; rows = [row(c, side, val[c["name"], None], of(c)) for side, cs in ((False, known), (True, new)) for c in cs]
    total = {r: sum(sum(val[c["name"], r]) for c in known) for r in RESERVES}; pick = min(RESERVES, key=lambda r: (total[r], r)); judged = []
    for c in new:
        v = of(c); best = min(RESERVES, key=lambda r: (sum(v[r]), r))
        judged.append(dict(case=c["name"], versus_isolation=versus(v[pick], val[c["name"], None]), versus_reserve_0=versus(v[pick], v[0]),
                           not_beaten=not any(versus(u, v[pick]) == "BETTER" for u in v.values()), best_reserve=best, extra_over_best=show(sum(v[pick]) - sum(v[best]))))
    return dict(rows=rows, choice=dict(reserve=pick, sums=[dict(reserve=r, sum=show(t)) for r, t in total.items()]), judged=judged)

def main(a):
    if len(a) == 2 and a[0] == "--case":
        c = next((c for c in KNOWN + NEW if c["name"] == a[1]), None)
        if c is None: raise SystemExit("unknown case")
        print(json.dumps(row(c, c in NEW, exact(c, None), {r: exact(c, r) for r in RESERVES}), indent=1)); return
    if a not in ([], ["--json"]): raise SystemExit(__doc__)
    doc = dict(plan_sha256=hashlib.sha256(PLAN.read_bytes()).hexdigest(), **report(KNOWN, NEW, values()), note=NOTE); text = json.dumps(doc, indent=1) + "\n"
    if a: sys.stdout.write(text); return
    for what in ("loss", "collapse"):
        print(f"{what:<15}{'isolated':>9}" + "".join(f"{'res. ' + str(r):>9}" for r in RESERVES) + "  not beaten")
        for r in doc["rows"]: print(f"{r['case']:<15}{float(r['isolated'][what]):>9.4f}" + "".join(f"{float(x[what]):>9.4f}" for x in r["rules"]) + f"  {r['not_beaten']}  help: {r['help']}")
        print()
    print(f"chosen on the known cases: reserve {doc['choice']['reserve']}   sums: " + ", ".join(f"{x['reserve']}: {float(x['sum']):.4f}" for x in doc["choice"]["sums"]))
    for j in doc["judged"]: print(f"  {j['case']}: {j['versus_isolation']:<6} x isolation, {j['versus_reserve_0']:<6} x reserve 0, best here {j['best_reserve']:>2}, extra {float(j['extra_over_best']):.4f}")
    print("\n" + NOTE + "\nsha256 of --json: " + hashlib.sha256(text.encode()).hexdigest())
if __name__ == "__main__": main(sys.argv[1:])
