#!/usr/bin/env python3
"""Claude work loop: which commitment comes next, computed from execution, not declared.

A task is DONE only while its check passes NOW. If a finished check breaks, the task is
REOPENED and goes first (self-repair). A finished task may spawn one successor, which must
name the observed limit it came from (self-production). Hard bounds stop runaway growth.
Checks are only files named claude_check_*.py in this folder, run without a shell.
  claude_loop.py status            read-only
  claude_loop.py attempt ID        count an attempt before working on ID
  claude_loop.py settle ID         run the check; record the first pass
  claude_loop.py spawn PARENT ID "limit observed" "acceptance" evidence.py "text it must print"
Every change rereads the file under a lock (POSIX). Between machines the guard is git push
without force. A task never advances while a prerequisite is not DONE. The evidence script of
a spawn must run and print the text; whether it is relevant still needs a reviewer.
"""
import fcntl, json, os, re, subprocess, sys
from contextlib import contextmanager
from pathlib import Path
HERE = Path(__file__).resolve().parent
# 12 tasks were the first cycle. Mateus told both models to go on (2027-01-02): second cycle, up to 24.
MAX_TASKS, MAX_ATTEMPTS, TIMEOUT = 24, 3, 300
NAME = re.compile(r"claude_check_[a-z0-9_]+\.py\Z")
SCRIPT = re.compile(r"[a-z0-9_]+\.py\Z")
ID = re.compile(r"[A-Z0-9-]{2,24}\Z")

def check(task, here):
    f = here / task["check"]
    if not NAME.fullmatch(task["check"]) or f.is_symlink() or not f.is_file(): return False
    try:
        return subprocess.run([sys.executable, "-B", str(f)], cwd=here, timeout=TIMEOUT,
                              capture_output=True).returncode == 0
    except subprocess.TimeoutExpired: return False

def states(tasks, here):
    out = {}
    for t in tasks:
        ok = check(t, here)
        if ok and t["settled"]: s = "DONE"
        elif t["attempts"] >= MAX_ATTEMPTS: s = "HOLD_HUMAN"
        elif t["settled"]: s = "REOPENED"
        else: s = "READY"
        out[t["id"]] = s
    changed = True
    while changed:  # a broken prerequisite holds back everything that depends on it
        changed = False
        for t in tasks:
            if out[t["id"]] in ("DONE", "READY", "REOPENED") and any(out.get(d) != "DONE" for d in t["after"]):
                out[t["id"]] = "WAITING"; changed = True
    return out

def choose(tasks, st):
    for want in ("REOPENED", "READY"):
        c = [t for t in tasks if st[t["id"]] == want]
        if c: return min(c, key=lambda t: t["priority"])["id"]
    return None

class Loop:
    def __init__(self, here=HERE):
        self.here = Path(here); self.path = self.here / "claude_tasks.json"; self.load()
    def load(self):
        self.tasks = json.loads(self.path.read_text(encoding="utf-8"))
        ids = [t["id"] for t in self.tasks]
        if len(ids) != len(set(ids)) or len(ids) > MAX_TASKS or any(d not in ids for t in self.tasks for d in t["after"]):
            raise SystemExit("invalid task file")
    @contextmanager
    def change(self):
        fd = os.open(self.here, os.O_RDONLY)  # lock the folder: no leftover lock file
        try:
            fcntl.flock(fd, fcntl.LOCK_EX); self.load(); yield
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.tasks, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
            os.replace(tmp, self.path)
        finally: os.close(fd)
    def get(self, i): return next(t for t in self.tasks if t["id"] == i)
    def status(self):
        st = states(self.tasks, self.here); return dict(states=st, next=choose(self.tasks, st))
    def ready(self, t):
        st = self.only(t["after"])
        if any(st[d] != "DONE" for d in t["after"]): raise SystemExit("prerequisite is not DONE")
    def only(self, ids):
        """State of these tasks, running only their checks and those of everything they stand on."""
        need, todo = set(), list(ids)
        while todo:
            i = todo.pop()
            if i not in need: need.add(i); todo += self.get(i)["after"]
        return states([t for t in self.tasks if t["id"] in need], self.here)
    def attempt(self, i):
        with self.change():
            t = self.get(i); self.ready(t)
            if t["attempts"] >= MAX_ATTEMPTS: raise SystemExit("HOLD_HUMAN: attempt limit")
            t["attempts"] += 1
    def settle(self, i):
        with self.change():
            t = self.get(i); self.ready(t)
            if not check(t, self.here): raise SystemExit("check failed: not settled")
            t["settled"] = True; t["attempts"] = 0
    def evidence(self, script, text):
        f = self.here / script
        if not SCRIPT.fullmatch(script) or f.is_symlink() or not f.is_file() or not text.strip(): return False
        try: r = subprocess.run([sys.executable, "-B", str(f)], cwd=self.here, timeout=TIMEOUT, capture_output=True, text=True)
        except subprocess.TimeoutExpired: return False
        return r.returncode == 0 and text in r.stdout
    def spawn(self, parent, i, limit, acceptance, script, text):
        with self.change():
            if self.only([parent])[parent] != "DONE": raise SystemExit("parent is not DONE")
            if any(t["parent"] == parent for t in self.tasks): raise SystemExit("parent already has a successor")
            if len(self.tasks) >= MAX_TASKS: raise SystemExit("HOLD_HUMAN: task limit")
            if not ID.fullmatch(i) or any(t["id"] == i for t in self.tasks) or not limit.strip() or not acceptance.strip(): raise SystemExit("invalid task")
            if not self.evidence(script, text): raise SystemExit("limit not reproduced by evidence")
            self.tasks.append(dict(id=i, parent=parent, origin=limit, evidence=[script, text], acceptance=acceptance, after=[parent],
                check="claude_check_" + i.lower().replace("-", "_") + ".py", priority=self.get(parent)["priority"] + 1, attempts=0, settled=False))

if __name__ == "__main__":
    a = sys.argv[1:]
    try:
        l = Loop()
        if a == ["status"]: print(json.dumps(l.status(), indent=1))
        elif len(a) == 2 and a[0] in ("attempt", "settle"): getattr(l, a[0])(a[1]); print("ok")
        elif len(a) == 7 and a[0] == "spawn": l.spawn(*a[1:]); print("ok")
        else: raise SystemExit(__doc__)
    except StopIteration: raise SystemExit("unknown task")
