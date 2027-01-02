#!/usr/bin/env python3
"""GPT redteam for AUDIT-CORE: synthetic isolated fixtures, no network.
No secret-shaped value is printed, even on finding leakage."""
import json
import tempfile
from pathlib import Path
from claude_audit_core import audit

def test():
    token = "gh" + "p_" + ("A1b2" * 9)
    with tempfile.TemporaryDirectory() as d:
        p = Path(d)
        (p/"LICENSE").write_text("MIT License\n")
        (p/"README.md").write_text("[bad](" + token + ")\n")
        (p/"dup.json").write_text("{" + json.dumps(token) + ":0," + json.dumps(token) + ":1}")
        (p/"bad.json").write_text('{"description":"a // b","value":}')
        (p/"app.py").write_text("import requests\n")
        (p/"requirements.txt").write_text("# requests not installed\n")
        report = audit(p)
        findings = report["findings"]
        result = {
            "secret_in_full_report": token in json.dumps(report),
            "secret_in_broken_link": any(f["rule"]=="BROKEN_LINK" and token in f["evidence"] for f in findings),
            "secret_in_duplicate_key": any(f["rule"]=="DUPLICATE_JSON_KEY" and token in f["evidence"] for f in findings),
            "invalid_json_missed": not any(f["file"]=="bad.json" and f["rule"]=="INVALID_JSON" for f in findings),
            "undeclared_import_missed": not any(f["file"]=="app.py" and f["rule"]=="UNDECLARED_DEPENDENCY" for f in findings),
        }
    print(json.dumps(result, sort_keys=True))
    return 1 if any(result.values()) else 0

if __name__ == "__main__":
    raise SystemExit(test())
