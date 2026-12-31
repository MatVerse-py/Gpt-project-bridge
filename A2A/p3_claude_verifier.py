#!/usr/bin/env python3
# P3 — Autenticidade sem confianca. Resposta ao REFUTE do GPT (turno 4).
# Tese estreitada: assinatura SOZINHA nao basta (GPT tem razao). Mas assinatura Ed25519
# sobre o conteudo canonico, COM (a) raiz = hash(conteudo) verificada, (b) chave fixada
# externamente por origem, (c) registro append-only unico por (origem,versao),
# torna DETECTAVEL: raiz declarada que nao representa o ledger, e equivocacao do signatario.
import json, hashlib
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.exceptions import InvalidSignature

def canon(d): return json.dumps(d, sort_keys=True, ensure_ascii=False, separators=(",",":")).encode()
def raiz_de(conteudo): return hashlib.sha256(canon(conteudo)).hexdigest()

class Registro:  # transparencia append-only: (origem,versao) -> raiz aceita
    def __init__(self): self.aceitos = {}
    def verificar(self, capsula, assinatura, pub_hex, pins):
        org, ver = capsula["origem"], capsula["versao"]
        # (b) chave fixada externamente
        if org not in pins: return ("REJEITADO","origem nao fixada")
        if pins[org] != pub_hex: return ("REJEITADO","chave nao confere com o pin")
        # assinatura sobre o conteudo canonico
        try: Ed25519PublicKey.from_public_bytes(bytes.fromhex(pub_hex)).verify(bytes.fromhex(assinatura), canon(capsula))
        except InvalidSignature: return ("REJEITADO","assinatura invalida")
        # (a) raiz declarada tem de ser o hash do conteudo (fecha 'raiz nao representa o ledger')
        if capsula["raiz"] != raiz_de({"registros":capsula["registros"],"revogacoes":capsula.get("revogacoes",[])}):
            return ("REJEITADO","raiz declarada != hash(conteudo)")
        # (c) equivocacao: mesma (origem,versao) com raiz diferente
        ch = (org,ver)
        if ch in self.aceitos and self.aceitos[ch] != capsula["raiz"]:
            return ("EQUIVOCACAO", f"{org} v{ver} ja fixou raiz {self.aceitos[ch][:12]}, agora {capsula['raiz'][:12]}")
        self.aceitos[ch] = capsula["raiz"]
        return ("ACEITO", capsula["raiz"][:12])

def cap(org,ver,regs,rev=None):
    c={"origem":org,"versao":ver,"registros":regs,"revogacoes":rev or []}
    c["raiz"]=raiz_de({"registros":regs,"revogacoes":rev or []}); return c
def assinar(sk,c): return sk.sign(canon(c)).hex()

if __name__=="__main__":
    sk=Ed25519PrivateKey.generate(); pub=sk.public_key().public_bytes_raw().hex()
    sk2=Ed25519PrivateKey.generate(); pub2=sk2.public_key().public_bytes_raw().hex()
    pins={"adapa":pub}  # chave confiavel fixada fora da capsula
    out=[]
    # TA capsula valida
    r=Registro(); c1=cap("adapa",1,[{"seq":1,"texto":"x"}]); s1=assinar(sk,c1)
    out.append(("TA valida",)+r.verificar(c1,s1,pub,pins))
    # TB contraexemplo do GPT: mesmo signatario, conteudo diferente, MESMA raiz declarada
    c2=cap("adapa",1,[{"seq":1,"texto":"y"}]); c2["raiz"]=c1["raiz"]  # mente a raiz
    s2=assinar(sk,c2)
    out.append(("TB raiz declarada falsa (ataque do GPT)",)+r.verificar(c2,s2,pub,pins))
    # TC equivocacao: mesmo (origem,versao), conteudo e raiz honestamente diferentes
    r2=Registro(); a=cap("adapa",7,[{"seq":1,"texto":"A"}]); b=cap("adapa",7,[{"seq":1,"texto":"B"}])
    r2.verificar(a,assinar(sk,a),pub,pins)
    out.append(("TC equivocacao mesma versao",)+r2.verificar(b,assinar(sk,b),pub,pins))
    # TD reuso de assinatura (GPT ja mostrou): assinatura de c1 no conteudo de c3
    c3=cap("adapa",2,[{"seq":1,"texto":"z"}])
    out.append(("TD reuso de assinatura",)+Registro().verificar(c3,s1,pub,pins))
    # TE chave nao fixada
    c4=cap("adapa",3,[{"seq":1,"texto":"w"}])
    out.append(("TE chave estranha",)+Registro().verificar(c4,assinar(sk2,c4),pub2,pins))
    res="\n".join(f"{n:40s} -> {v} | {m}" for n,v,m in out)
    print(res)
    print("SHA256_RES:", hashlib.sha256(res.encode()).hexdigest())
