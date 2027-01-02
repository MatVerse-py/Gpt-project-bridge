"""Check LOOP: repair, succession, bounds, and the three defects GPT found (turn 9)."""
import json, tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from claude_loop import Loop, MAX_TASKS
def refuses(f, *a):
    try: f(*a)
    except SystemExit: return True
    return False
def task(i, p, after=()): return dict(id=i, parent=None, origin="seed", acceptance="x", after=list(after), check=f"claude_check_{i.lower()}.py", priority=p, attempts=0, settled=False)
def put(d, *t): (d / "claude_tasks.json").write_text(json.dumps(t))
def one_attempt(d): return refuses(Loop(d).attempt, "AA")
def main():
  good, bad = "raise SystemExit(0)", "raise SystemExit(1)"
  with tempfile.TemporaryDirectory() as d:
    d = Path(d); put(d, task("AA", 1), task("BB", 2), task("CC", 3, ["BB"]))
    l = Loop(d); s = l.status(); assert s["next"] == "AA" and s["states"]["CC"] == "WAITING"
    assert refuses(l.settle, "AA")                          # cannot declare without proof
    f = d / "claude_check_aa.py"; f.write_text(good); l.attempt("AA"); l.settle("AA")
    assert Loop(d).status()["next"] == "BB"
    (d / "show.py").write_text("print('limit seen')")
    assert refuses(l.spawn, "AA", "DD", "claimed", "c", "show.py", "never printed")   # GPT: unproved limit
    assert refuses(l.spawn, "AA", "DD", "claimed", "c", "../show.py", "limit seen") and refuses(l.spawn, "AA", "DD", "claimed", "c", "none.py", "x")
    l.spawn("AA", "DD", "limit", "criterion", "show.py", "limit seen")
    assert refuses(l.spawn, "AA", "EE", "x", "y", "show.py", "limit seen") and refuses(l.spawn, "BB", "FF", "x", "y", "show.py", "limit seen")
    f.write_text(bad); s = l.status(); assert s["states"]["AA"] == "REOPENED" and s["next"] == "AA" and s["states"]["DD"] == "WAITING"
    for _ in range(3): l.attempt("AA")
    assert refuses(l.attempt, "AA") and l.status()["states"]["AA"] == "HOLD_HUMAN" and l.status()["next"] == "BB"
    f.write_text(good); assert l.status()["states"]["AA"] == "DONE"
  with tempfile.TemporaryDirectory() as d:                  # GPT: dependency bypass
    d = Path(d); put(d, task("AA", 1), task("BB", 2, ["AA"]), task("CC", 3, ["BB"]))
    for x in "bc": (d / f"claude_check_{x*2}.py").write_text(good)
    l = Loop(d); assert refuses(l.settle, "BB") and refuses(l.attempt, "BB") and not l.get("BB")["settled"]
    a = d / "claude_check_aa.py"; a.write_text(good)
    for x in ("AA", "BB", "CC"): l.settle(x)
    a.write_text(bad); assert l.status()["states"] == {"AA": "REOPENED", "BB": "WAITING", "CC": "WAITING"}
  with tempfile.TemporaryDirectory() as d:                  # a change runs only the checks it stands on
    d = Path(d); put(d, task("AA", 1), task("BB", 2, ["AA"]), task("CC", 3, ["BB"]), task("ZZ", 4))
    for x in "abcz": (d / f"claude_check_{x*2}.py").write_text(f"open('ran','a').write('{x}')")
    l = Loop(d); l.settle("AA"); l.settle("BB"); (d / "ran").write_text(""); l.attempt("CC")
    assert sorted((d / "ran").read_text()) == ["a", "b"]
    (d / "claude_check_aa.py").write_text(bad); assert refuses(l.attempt, "CC") and refuses(l.settle, "CC")   # a distant ancestor broke
  with tempfile.TemporaryDirectory() as d:                  # GPT: stale instances lose writes
    d = Path(d); put(d, task("AA", 1)); a, b = Loop(d), Loop(d); a.attempt("AA"); b.attempt("AA")
    assert Loop(d).get("AA")["attempts"] == 2
    put(d, task("AA", 1))
    with ProcessPoolExecutor(8) as p: r = list(p.map(one_attempt, [d] * 16))
    assert r.count(False) == 3 and Loop(d).get("AA")["attempts"] == 3
    put(d, dict(task("AA", 1), check="../evil.py")); assert refuses(Loop(d).settle, "AA")
    put(d, task("AA", 1, ["ZZ"])); assert refuses(Loop, d)
    put(d, *[task(f"X{i}", 9) for i in range(MAX_TASKS + 1)]); assert refuses(Loop, d)
  print("LOOP ok")
if __name__ == "__main__": main()
