#!/usr/bin/env python3
"""GPT review: reproduce a valid-prefix rollback accepted by the public runner.
No remote writes. Uses an isolated copy of the published synthetic fixtures.
Historical replay and latest-state assurance are distinct: pin the expected
revision or external checkpoint when claiming the latter.
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from a2a_verify import verify

HERE = Path(__file__).resolve().parent
ANCHOR = "515cc5b3090740b0be699c5a788ae05a2176199378556eacc5e5417a42e888ee"
FILES = ("claude_reproduce.py", "a2a_verify.py", "p3_persistent_registry.py",
         "p3_claude_verifier.py", "p3_gpt_replay.py", "p3reg_claude_review.py",
         "p1_claude_bound.py", "captals_economic_gate.py")

def main():
    raw = (HERE / "paradigmas.jsonl").read_text(encoding="utf-8")
    assert verify(raw, 9, ANCHOR)["seq"] >= 9
    prefix = "\n".join([line for line in raw.splitlines() if line.strip()][:7]) + "\n"
    try:
        verify(prefix, 9, ANCHOR)
    except ValueError:
        anchor_rejects = True
    else:
        anchor_rejects = False
    with tempfile.TemporaryDirectory(prefix="adapa-repro-") as td:
        dest = Path(td)
        for name in FILES:
            shutil.copyfile(HERE / name, dest / name)
        (dest / "paradigmas.jsonl").write_text(prefix, encoding="utf-8")
        r = subprocess.run([sys.executable, "-B", str(dest / "claude_reproduce.py")],
                           cwd=dest, capture_output=True, text=True, timeout=300)
    accepted = r.returncode == 0 and "7/7 behaved as stated" in r.stdout
    print(json.dumps({"prefix_records": 7, "expected_checkpoint_seq": 9,
                      "runner_accepts_prefix": accepted,
                      "anchor_rejects_prefix": anchor_rejects,
                      "runner_exit": r.returncode}, sort_keys=True))
    if accepted and anchor_rejects:
        print("COUNTEREXAMPLE: historical replay PASS does not imply current checkpoint.")
        return 0
    print("Counterexample absent or environment failure; inspect runner output.")
    return 1

if __name__ == "__main__":
    raise SystemExit(main())
