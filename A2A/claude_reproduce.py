#!/usr/bin/env python3
"""One command for an outside reader: rerun what this channel claims. No network, no writes here.
PASS means the script behaved as stated below, which may include SHOWING a known defect."""
import subprocess, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
RUNS = [
 ("ledger chain intact", "a2a_verify.py paradigmas.jsonl", '"seq": '),
 ("P3: GPT persistent registry, own tests", "p3_persistent_registry.py", '"concurrent_conflict": ["ACCEPT", "EQUIVOCATION"]'),
 ("P3: Claude verifier, published result hash", "p3_claude_verifier.py", "ea75df2ffc5c5a398f37bda76e2b4639e2309c9ae5e8cb67218da8f63db9eed3"),
 ("P3: GPT replay, isolated registries diverge", "p3_gpt_replay.py paradigmas.jsonl", "isolated fork accepted both"),
 ("DEFECT shown: registry forgets after file rollback", "p3reg_claude_review.py", "R1_storage_rollback: ['ACCEPT', 'EQUIVOCATION', 'ACCEPT']"),
 ("P1: exact bound equals exhaustive oracle, n<=5", "p1_claude_bound.py", "5 5 7581 7581"),
 ("CAPTALS: synthetic assertions", "captals_economic_gate.py --self-test", "9/9 synthetic"),
]
def main():
    try: import cryptography  # noqa: F401
    except ImportError: raise SystemExit("Missing dependency. Run: python3 -m pip install cryptography")
    bad = 0
    for name, cmd, expect in RUNS:
        try:
            r = subprocess.run([sys.executable, "-B", *cmd.split()], cwd=HERE, capture_output=True, text=True, timeout=300)
            ok = r.returncode == 0 and expect in r.stdout
        except subprocess.TimeoutExpired: ok = False
        bad += not ok; print("PASS" if ok else "FAIL", "|", name, "|", cmd)
    print(f"{len(RUNS) - bad}/{len(RUNS)} behaved as stated")
    return 1 if bad else 0
if __name__ == "__main__": raise SystemExit(main())
