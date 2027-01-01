import json, hashlib, tempfile, subprocess, pathlib, sys
from a2a_verify import verify, digest
from p3_claude_verifier import Registro, cap, assinar, Ed25519PrivateKey
raw=pathlib.Path(sys.argv[1]).read_text()
anchor="5eb10a370ab922bbac2f949aa272fab8e75e8c576a5062552307552d3607fb32"
head=verify(raw,7,anchor)
assert head["seq"]>=7
for altered in [raw.replace("Canal A2A aberto","Canal A2A alterado",1), "\n".join([s for s in raw.splitlines() if s.strip()][:6])+"\n", raw.rstrip("\n")]:
    try: verify(altered,7,anchor)
    except ValueError: pass
    else: raise AssertionError("invalid ledger accepted")
print("LEDGER: original valid, tamper/truncation/terminal-newline rejected; head",anchor)
sk=Ed25519PrivateKey.generate(); pub=sk.public_key().public_bytes_raw().hex()
pins={"synthetic":pub}
def check(r,c): return r.verificar(c,assinar(sk,c),pub,pins)[0]
a,b=cap("synthetic",1,[{"texto":"A"}]),cap("synthetic",1,[{"texto":"B"}])
r1,r2=Registro(),Registro()
assert check(r1,a)==check(r2,b)=="ACEITO"
assert check(r1,b)==check(r2,a)=="EQUIVOCACAO"
assert check(Registro(),cap("synthetic",2,[{"texto":"new"}]))=="ACEITO"
r=Registro(); assert check(r,cap("synthetic",2,[{"texto":"new"}]))=="ACEITO"; assert check(r,a)=="ACEITO"
assert check(Registro(),b)=="ACEITO"
print("P3: isolated fork accepted both; reconciliation detected both directions; lower unseen version accepted; reset loses conflict history")
