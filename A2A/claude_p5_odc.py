#!/usr/bin/env python3
"""Synthetic benchmark: the same agents alone (isolated) or helping each other (cooperative).
Usage: claude_p5_odc.py [--json]. Standard library only, integers only, nothing read or written.

Model. Each agent starts with STOCK units. At each of STEPS steps a living agent receives INCOME and, if hit,
owes SHOCK. Below zero it dies and stays dead. Isolated: nothing else. Cooperative, while two or more live:
each pays `coordination` out of the same budget; then debts are covered, smallest first (ties: lower index),
each in full or not at all, one unit at a time from the richest (ties: lower index), never below zero.
`loss` percent is lost on the way: covering d takes ceil(100 d / (100 - loss)) units. The first debt that
cannot be covered ends the help of that step. Both sides have equal stock, equal income per living agent and step, equal shocks.
Shocks, fixed before either side plays and read by both: for run r and step t, sha512(ascii "seed/r/t") gives
sixteen big-endian 32-bit numbers u0..u15. "u below p%" means 100 u < p 2^32. Agent i takes the common event
(u0 below its hit%) if u[1+2i] is below common%, otherwise its own (u[2+2i] below its hit%). So `common`
changes how shocks coincide, never how often one agent is hit.
Measures, per run: loss = share of agents dead at the end; collapse = 1 if all are dead. difference is
isolated minus cooperative, so positive favours cooperating. Intervals: empirical Bernstein (Maurer and
Pontil 2009), 95% for all comparisons of the table together, no normality assumed, rounded outwards.
"""
import hashlib, json, sys
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_EVEN, Decimal, localcontext
SEED, RUNS = 510859281488, 4000
STOCK, INCOME, SHOCK, STEPS = 10, 4, 14, 10
def _case(name, hit=(25,) * 4, common=0, coordination=0, loss=0): return dict(name=name, hit=list(hit), common=common, coordination=coordination, loss=loss)
CASES = [_case(f"COMMON{r}-FEE{c}", common=r, coordination=c) for r in (0, 50, 100) for c in (0, 1, 2)] + [_case("LOSSY", loss=50), _case("DRAIN", hit=(90, 25, 25, 25))]
NOTE = ("The cases were chosen by the author to cover different regimes: how many each side wins is not evidence about real organisms, teams or models. "
        "One rule of help, one size of group, one kind of shock. The ledger never defined the variables of 'ad>bc', so this does not test it.")

def validate(c):
    whole = lambda x, a, b: type(x) is int and a <= x <= b
    if set(c) != {"name", "hit", "common", "coordination", "loss"} or type(c["hit"]) not in (list, tuple) or not 1 <= len(c["hit"]) <= 7 or not all(whole(p, 0, 100) for p in c["hit"]) \
       or not whole(c["common"], 0, 100) or not whole(c["coordination"], 0, INCOME) or not whole(c["loss"], 0, 99): raise ValueError("invalid case")

def shocks(seed, run, c):
    out = []
    for t in range(STEPS):
        b = hashlib.sha512(f"{seed}/{run}/{t}".encode("ascii")).digest(); below = lambda k, pct: int.from_bytes(b[4 * k:4 * k + 4], "big") * 100 < pct << 32
        out.append([below(0 if below(1 + 2 * i, c["common"]) else 2 + 2 * i, p) for i, p in enumerate(c["hit"])])
    return out

def play(c, table, together):
    """One run. Units are conserved: stock + income = final + paid + coordination + lost."""
    stock = dict.fromkeys(range(len(c["hit"])), STOCK); out = dict(dead=0, final=0, income=0, paid=0, coordination=0, lost=0)
    for hit in table:
        fee = c["coordination"] if together and len(stock) > 1 else 0
        for i in stock:
            owed = SHOCK if hit[i] else 0; stock[i] += INCOME - fee - owed
            out["income"] += INCOME; out["coordination"] += fee; out["paid"] += owed
        if together:
            for debt, i in sorted((-s, i) for i, s in stock.items() if s < 0):
                send = -(-100 * debt // (100 - c["loss"]))
                if send > sum(s for s in stock.values() if s > 0): break
                for _ in range(send): stock[max(stock, key=lambda j: (stock[j], -j))] -= 1
                stock[i] = 0; out["lost"] += send - debt
        for i in [i for i, s in stock.items() if s < 0]: out["paid"] += stock.pop(i); out["dead"] += 1   # it paid only what it had
    out["final"] = sum(stock.values()); return out

def compare(iso, coop, scale, comparisons):
    """Two lists of integers (in units of 1/scale), paired by run."""
    n = len(iso); d = [a - b for a, b in zip(iso, coop)]; total = sum(d)
    with localcontext() as ctx:
        ctx.prec = 50; put = lambda x, how=ROUND_HALF_EVEN: format(x.quantize(Decimal("0.0001"), how) + 0, "f"); unit = Decimal(n * scale)
        mean = total / unit; var = Decimal(n * sum(x * x for x in d) - total * total) / (n * (n - 1) * scale * scale); l = (80 * Decimal(comparisons)).ln()   # ln(4 m / 0.05)
        half = (2 * var * l / n).sqrt() + 14 * l / (3 * (n - 1))
        low, high = put(max(Decimal(-1), mean - half), ROUND_FLOOR), put(min(Decimal(1), mean + half), ROUND_CEILING)
        v = "COOPERATION_BETTER" if Decimal(low) > 0 else "COOPERATION_WORSE" if Decimal(high) < 0 else "NOT_DISTINGUISHED"
        return dict(isolated=put(sum(iso) / unit), cooperative=put(sum(coop) / unit), difference=put(mean), low=low, high=high, verdict=v)

def bench(cases=None, seed=SEED, runs=RUNS):
    cases = CASES if cases is None else cases; rows = []
    for c in cases: validate(c)
    if not cases or len({c["name"] for c in cases}) != len(cases) or type(runs) is not int or runs < 2: raise ValueError("need distinct cases and at least two runs")
    for c in cases:
        n, dead = len(c["hit"]), ([], [])
        for r in range(runs):
            t = shocks(seed, r, c)
            for side in (False, True): dead[side].append(play(c, t, side)["dead"])
        rows.append(dict(case=c["name"], runs=runs, runs_that_differ=sum(a != b for a, b in zip(*dead)), loss=compare(*dead, n, 2 * len(cases)),
                         collapse=compare(*([int(x == n) for x in s] for s in dead), 1, 2 * len(cases))))
    return rows

def main(a):
    if a not in ([], ["--json"]): raise SystemExit(__doc__)
    text = json.dumps(dict(seed=SEED, stock=STOCK, income=INCOME, shock=SHOCK, steps=STEPS, cases=CASES, rows=bench(), note=NOTE), indent=1) + "\n"
    if a: sys.stdout.write(text); return
    print(f"seed {SEED}, {RUNS} runs per case, agents start with {STOCK}, receive {INCOME}, owe {SHOCK} when hit, {STEPS} steps\n")
    for what in ("loss", "collapse"):
        print(f"{what:<15}{'isolated':>9}{'cooperat.':>10}{'difference':>11}  {'95% interval, all rows':<23}verdict")
        for r in json.loads(text)["rows"]: q = r[what]; print(f"{r['case']:<15}{q['isolated']:>9}{q['cooperative']:>10}{q['difference']:>11}  {'[' + q['low'] + ', ' + q['high'] + ']':<23}{q['verdict']}")
        print()
    print(NOTE + "\nsha256 of --json: " + hashlib.sha256(text.encode()).hexdigest())
if __name__ == "__main__": main(sys.argv[1:])
