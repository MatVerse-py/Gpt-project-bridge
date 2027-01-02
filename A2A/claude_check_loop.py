"""Check LOOP: repair, succession and bounds, in a temporary folder."""
import json, tempfile
from pathlib import Path
from claude_loop import Loop, MAX_TASKS
def refuses(f, *a):
    try: f(*a)
    except SystemExit: return True
    return False
def task(i, p, after=()): return dict(id=i, parent=None, origin="seed", acceptance="x", after=list(after), check=f"claude_check_{i.lower()}.py", priority=p, attempts=0, settled=False)
with tempfile.TemporaryDirectory() as d:
    d = Path(d); good, bad = "raise SystemExit(0)", "raise SystemExit(1)"
    (d / "claude_tasks.json").write_text(json.dumps([task("AA", 1), task("BB", 2), task("CC", 3, ["BB"])]))
    l = Loop(d); s = l.status(); assert s["next"] == "AA" and s["states"]["CC"] == "WAITING"
    assert refuses(l.settle, "AA")                          # cannot declare without proof
    f = d / "claude_check_aa.py"; f.write_text(good); l.attempt("AA"); l.settle("AA")
    assert Loop(d).status()["next"] == "BB"                 # goes on, state kept on disk
    l.spawn("AA", "DD", "limit seen", "criterion"); assert refuses(l.spawn, "AA", "EE", "x", "y")
    assert refuses(l.spawn, "BB", "FF", "x", "y")           # no successor without a result
    f.write_text(bad); s = l.status(); assert s["states"]["AA"] == "REOPENED" and s["next"] == "AA"
    for _ in range(3): l.attempt("AA")
    assert refuses(l.attempt, "AA") and l.status()["states"]["AA"] == "HOLD_HUMAN"
    assert l.status()["next"] == "BB"                       # one blocked task does not stop the rest
    f.write_text(good); assert l.status()["states"]["AA"] == "DONE"
    l.tasks[1]["check"] = "../evil.py"; assert refuses(l.settle, "BB")
    l.tasks += [task(f"X{i}", 9) for i in range(MAX_TASKS)]; l.save(); assert refuses(Loop, d)
print("LOOP ok")
