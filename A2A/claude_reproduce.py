#!/usr/bin/env python3
"""One command for an outside reader: rerun what this channel claims. No network, no writes here.
PASS means the script behaved as stated below, which may include SHOWING a known defect.
The ledger must contain CHECKPOINT. Whoever rewrites this repository could change that too, so
keep your own last "head" and pass it next time: claude_reproduce.py --checkpoint SEQ HASH"""
import subprocess, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
CHECKPOINT = (10, "db266e61334f21a86baa6ae646f5ffbecc0796cd43ee02f814d0f458b272bdbf")
RUNS = [
 ("ledger chain intact and contains the checkpoint", "a2a_verify.py paradigmas.jsonl --anchor-seq {} --anchor-hash {}", '"seq": '),
 ("P3: GPT persistent registry, own tests", "p3_persistent_registry.py", '"concurrent_conflict": ["ACCEPT", "EQUIVOCATION"]'),
 ("P3: Claude verifier, published result hash", "p3_claude_verifier.py", "ea75df2ffc5c5a398f37bda76e2b4639e2309c9ae5e8cb67218da8f63db9eed3"),
 ("P3: GPT replay, isolated registries diverge", "p3_gpt_replay.py paradigmas.jsonl", "isolated fork accepted both"),
 ("DEFECT shown: registry forgets after file rollback", "p3reg_claude_review.py", "R1_storage_rollback: ['ACCEPT', 'EQUIVOCATION', 'ACCEPT']"),
 ("P1: exact bound equals exhaustive oracle, n<=5", "p1_claude_bound.py", "5 5 7581 7581"),
 ("CAPTALS: synthetic assertions", "captals_economic_gate.py --self-test", "9/9 synthetic"),
]
def main():
    a = sys.argv[1:]; mark = CHECKPOINT
    if len(a) == 3 and a[0] == "--checkpoint" and a[1].isdigit() and int(a[1]) > 0: mark = (a[1], a[2])
    elif a: raise SystemExit(__doc__)
    try: import cryptography  # noqa: F401
    except ImportError: raise SystemExit("Missing dependency. Run: python3 -m pip install cryptography")
    bad = 0
    for name, cmd, expect in RUNS:
        try:
            r = subprocess.run([sys.executable, "-B", *cmd.format(*mark).split()], cwd=HERE, capture_output=True, text=True, timeout=300)
            ok = r.returncode == 0 and expect in r.stdout
        except subprocess.TimeoutExpired: ok = False
        bad += not ok; print("PASS" if ok else "FAIL", "|", name, "|", cmd)
    if not bad: print("Keep for next time:", subprocess.run([sys.executable, "-B", "a2a_verify.py", "paradigmas.jsonl"], cwd=HERE, capture_output=True, text=True).stdout.strip())
    print(f"{len(RUNS) - bad}/{len(RUNS)} behaved as stated")
    return 1 if bad else 0
if __name__ == "__main__": raise SystemExit(main())
