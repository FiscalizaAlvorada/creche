"""Robô do Fiscaliza Alvorada: procura no PNCP novos aditivos do contrato da
Creche Pré-escola Jardim Algarve e registra o que encontrar em atualizacoes.json.

Fonte: Portal Nacional de Contratações Públicas (PNCP), API pública.
Contrato nº 218/2025 do Município de Alvorada (CNPJ 88.000.906/0001-57).

O robô NÃO muda o contador sozinho: a vigência do contrato não é a mesma coisa
que o prazo da obra. Ele só avisa; quem ajusta o prazo é uma pessoa, conferindo
o documento.
"""
import json
import sys
import time
import urllib.request
from datetime import datetime, date, timezone, timedelta

CNPJ, ANO, SEQ = "88000906000157", 2025, 194
API = f"https://pncp.gov.br/api/pncp/v1/orgaos/{CNPJ}/contratos/{ANO}/{SEQ}"
PAGINA = f"https://pncp.gov.br/app/contratos/{CNPJ}/{ANO}/{SEQ}"
ARQ = "atualizacoes.json"
BRT = timezone(timedelta(hours=-3))


def baixar(url):
    ultimo = None
    for tentativa in range(3):
        try:
            req = urllib.request.Request(url, headers={
                "Accept": "application/json",
                "User-Agent": "FiscalizaAlvorada-robo/1.0 (+https://www.instagram.com/fiscalizaalvorada/)",
            })
            with urllib.request.urlopen(req, timeout=40) as r:
                corpo = r.read()
                return json.loads(corpo) if corpo.strip() else []
        except Exception as e:  # rede instável: tenta de novo com calma
            ultimo = e
            time.sleep(10 * (tentativa + 1))
    raise ultimo


def br(iso):
    if not iso:
        return "—"
    return datetime.strptime(iso[:10], "%Y-%m-%d").strftime("%d/%m/%Y")


def reais(v):
    return "R$ " + f"{float(v or 0):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def main():
    with open(ARQ, encoding="utf-8") as f:
        dados = json.load(f)
    conhecido = dados.setdefault("conhecido", {})
    itens = dados.setdefault("itens", [])
    agora = datetime.now(BRT)
    hoje = agora.date()

    try:
        contrato = baixar(API)
        termos = baixar(API + "/termos") or []
    except Exception as e:
        print("Não consegui consultar o PNCP:", e)
        dados["ultimaVerificacao"] = agora.isoformat(timespec="minutes")
        dados["resultadoVerificacao"] = "falhou"
        salvar(dados)
        return

    novos = []

    # 1) Termos (aditivos, apostilamentos) ainda não vistos
    vistos = set(conhecido.get("termos", []))
    for t in sorted(termos, key=lambda x: x.get("sequencialTermoContrato") or 0):
        seq = t.get("sequencialTermoContrato")
        if seq in vistos:
            continue
        dias = t.get("prazoAditadoDias") or 0
        fim = t.get("dataVigenciaFim")
        amplia = dias > 0 or (fim and fim > (conhecido.get("vigenciaFim") or ""))
        nome = t.get("tipoTermoContratoNome") or "Termo"
        partes = [
            f"Assinado em {br(t.get('dataAssinatura'))}, publicado no PNCP em {br(t.get('dataPublicacaoPncp'))}.",
            f"Vigência informada: até {br(fim)}.",
            f"Prazo acrescentado: {dias} dias.",
        ]
        if t.get("valorAcrescido"):
            partes.append(f"Valor acrescido: {reais(t.get('valorAcrescido'))}.")
        if amplia:
            titulo = f"Possível prorrogação: {nome} {t.get('numeroTermoContrato') or ''} amplia a vigência do contrato"
            partes.append("A vigência do contrato não é o mesmo que o prazo da obra. O contador só muda depois de conferido o documento.")
            tipo = "alerta"
        else:
            titulo = f"Novo registro no contrato: {nome} {t.get('numeroTermoContrato') or ''}"
            tipo = "info"
        novos.append({"data": hoje.isoformat(), "titulo": " ".join(titulo.split()),
                      "texto": " ".join(partes), "fonte": "PNCP", "link": PAGINA,
                      "tipo": tipo, "autor": "robo"})
        vistos.add(seq)
        if fim and fim > (conhecido.get("vigenciaFim") or ""):
            conhecido["vigenciaFim"] = fim
    conhecido["termos"] = sorted(vistos)

    # 2) Mudança de valor global do contrato
    valor = contrato.get("valorGlobal")
    if valor is not None and conhecido.get("valorGlobal") is not None and float(valor) != float(conhecido["valorGlobal"]):
        novos.append({"data": hoje.isoformat(),
                      "titulo": "Valor do contrato mudou no PNCP",
                      "texto": f"Antes: {reais(conhecido['valorGlobal'])}. Agora: {reais(valor)}.",
                      "fonte": "PNCP", "link": PAGINA, "tipo": "alerta", "autor": "robo"})
    if valor is not None:
        conhecido["valorGlobal"] = valor

    # 3) Vigência do contrato venceu sem aditivo de prazo publicado (avisa uma vez)
    fim = conhecido.get("vigenciaFim") or contrato.get("dataVigenciaFim")
    if fim and hoje > date.fromisoformat(fim[:10]) and conhecido.get("avisoVencimento") != fim:
        novos.append({"data": hoje.isoformat(),
                      "titulo": f"Vigência do contrato terminou em {br(fim)} sem aditivo de prazo publicado",
                      "texto": "Até esta verificação, o PNCP não mostrava aditivo ampliando a vigência. A publicação pode atrasar alguns dias.",
                      "fonte": "PNCP", "link": PAGINA, "tipo": "alerta", "autor": "robo"})
        conhecido["avisoVencimento"] = fim

    itens[:0] = list(reversed(novos))
    dados["ultimaVerificacao"] = agora.isoformat(timespec="minutes")
    dados["resultadoVerificacao"] = "ok"
    salvar(dados)
    print(f"Verificação concluída: {len(novos)} novidade(s).")


def salvar(dados):
    with open(ARQ, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)
        f.write("\n")


if __name__ == "__main__":
    sys.exit(main())
