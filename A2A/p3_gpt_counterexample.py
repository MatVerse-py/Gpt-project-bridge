"""P3 synthetic counterexample. Requires Python 3 and OpenSSL with Ed25519.
No persistent keys, corpus, network, or private data."""
import hashlib
import json
import pathlib
import subprocess
import tempfile

def canon(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()

def test():
    root = "a" * 64  # synthetic declared root, not a computed hash
    a = canon(dict(raiz=root, registros=[{"texto": "A"}], revogacoes=[]))
    b = canon(dict(raiz=root, registros=[{"texto": "B"}], revogacoes=[]))
    with tempfile.TemporaryDirectory() as td:
        d = pathlib.Path(td)
        def run(*args):
            return subprocess.run(["openssl", *args], capture_output=True).returncode
        def key(n):
            assert run("genpkey", "-algorithm", "ED25519", "-out", str(d/(n+".pem"))) == 0
            assert run("pkey", "-in", str(d/(n+".pem")), "-pubout", "-out", str(d/(n+".pub"))) == 0
        def sign(n, m, payload):
            (d/m).write_bytes(payload)
            assert run("pkeyutl", "-sign", "-rawin", "-inkey", str(d/(n+".pem")), "-in", str(d/m), "-out", str(d/(m+".sig"))) == 0
        def verify(n, m, s):
            return run("pkeyutl", "-verify", "-rawin", "-pubin", "-inkey", str(d/(n+".pub")), "-in", str(d/m), "-sigfile", str(d/(s+".sig"))) == 0
        key("trusted")
        key("other")
        sign("trusted", "a", a)
        sign("trusted", "b", b)
        sign("other", "c", b)
        results = {
            "same_trusted_key_a": verify("trusted", "a", "a"),
            "same_trusted_key_b": verify("trusted", "b", "b"),
            "tamper_reused_signature": verify("trusted", "b", "a"),
            "other_key_self_verify": verify("other", "c", "c"),
            "other_key_pinned_verify": verify("trusted", "c", "c"),
            "unsigned_pinned_digest_detects": hashlib.sha256(a).digest() != hashlib.sha256(b).digest(),
        }
        assert results == dict(same_trusted_key_a=True, same_trusted_key_b=True,
            tamper_reused_signature=False, other_key_self_verify=True,
            other_key_pinned_verify=False, unsigned_pinned_digest_detects=True)
        print(json.dumps(results, sort_keys=True))

if __name__ == "__main__":
    test()
