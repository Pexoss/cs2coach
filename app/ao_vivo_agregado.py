"""Aproveita as sessoes do painel ao vivo (sem demo) no resto do programa: numeros por partida, habitos de compra,
zonas onde voce morre e os problemas que mais se repetem. Funcoes puras: recebem as sessoes ja lidas do banco."""
from __future__ import annotations

import economia_util as eu

MIN_MORTES_PADRAO = 8          # abaixo disso a porcentagem nao diz nada


def _n(v, padrao=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return padrao


def por_partida(sessoes: list) -> list:
    """[{id, data, mapa, modo, kills, mortes, kd, hs, adr, rounds, resultado, mortes_cedo, mortes_sem_atirar}] em ordem cronologica."""
    out = []
    for s in sorted(sessoes, key=lambda x: (x.get("iniciado") or "", x.get("id") or 0)):
        d = s.get("dados") or {}
        k, m = _n(d.get("kills")), _n(d.get("mortes"))
        if k + m == 0:
            continue
        rs = d.get("rounds") or []
        dano = sum(_n(r.get("dano")) for r in rs)
        res = (d.get("resultados_sessao") or [None])[-1]
        out.append({"id": s["id"], "data": s.get("iniciado"), "mapa": s.get("mapa"), "modo": s.get("modo_nome") or s.get("modo"),
                    "kills": k, "mortes": m, "kd": round(k / m, 2) if m else float(k),
                    "hs": round(100.0 * _n(d.get("hs_kills")) / k, 1) if k else None,
                    "adr": round(dano / len(rs), 1) if rs and dano > 0 else None, "rounds": len(rs), "resultado": res,
                    "mortes_cedo": _n(d.get("mortes_cedo")), "mortes_sem_atirar": _n(d.get("mortes_sem_atirar"))})
    return out


def resumo(partidas: list) -> dict | None:
    if not partidas:
        return None
    k, m = sum(p["kills"] for p in partidas), sum(p["mortes"] for p in partidas)
    hs = [p["hs"] for p in partidas if p["hs"] is not None]
    adr = [p["adr"] for p in partidas if p["adr"] is not None]
    dec = [p for p in partidas if p["resultado"] in ("V", "D")]
    return {"partidas": len(partidas), "kills": k, "mortes": m, "kd": round(k / m, 2) if m else float(k),
            "hs": round(sum(hs) / len(hs), 1) if hs else None, "adr": round(sum(adr) / len(adr), 1) if adr else None,
            "vitorias": sum(1 for p in dec if p["resultado"] == "V"), "decididas": len(dec)}


def compras(sessoes: list) -> dict:
    """Habitos de compra nas sessoes: taxa de vitoria por tipo de compra e os problemas que mais aparecem."""
    rounds = []
    for s in sessoes:
        rounds += ((s.get("dados") or {}).get("dinheiro") or {}).get("rounds") or []
    por_tipo = {}
    for r in rounds:
        if r.get("resultado") in ("V", "D") and r.get("tipo"):
            d = por_tipo.setdefault(r["tipo"], {"n": 0, "v": 0})
            d["n"] += 1
            d["v"] += 1 if r["resultado"] == "V" else 0
    problemas, ganhaveis = {}, 0
    for s in sessoes:       # por sessao: os numeros dos rounds sao repetidos entre partidas
        rs = ((s.get("dados") or {}).get("dinheiro") or {}).get("rounds") or []
        din = eu.analise_dinheiro({"rounds": rs, "resumo": {}}) if rs else None
        if din and din.get("tem_dados"):
            ganhaveis += len(din["ganhaveis"])
            for i in din["ideias"]:
                problemas[i["titulo"]] = problemas.get(i["titulo"], 0) + 1
    return {"rounds": len(rounds), "por_tipo": por_tipo, "problemas": dict(sorted(problemas.items(), key=lambda kv: -kv[1])),
            "ganhaveis": ganhaveis}


def mortes_por_zona(sessoes: list) -> dict:
    """{mapa: {zona: mortes}} a partir da posicao guardada em cada sessao (so sessoes novas trazem isso)."""
    out = {}
    for s in sessoes:
        p = (s.get("dados") or {}).get("posicao") or {}
        for z, n in (p.get("mortes") or {}).items():
            d = out.setdefault(s.get("mapa") or "?", {})
            d[z] = d.get(z, 0) + _n(n)
    return out


def padroes(partidas: list, comp: dict, zonas: dict) -> list:
    """Problemas que se repetem, em frases curtas: [{'titulo', 'texto'}]."""
    out = []
    mortes = sum(p["mortes"] for p in partidas)
    if mortes >= MIN_MORTES_PADRAO:
        cedo = sum(p["mortes_cedo"] for p in partidas)
        sem = sum(p["mortes_sem_atirar"] for p in partidas)
        if cedo / mortes >= 0.3:
            out.append({"titulo": "Morre cedo no round",
                        "texto": f"{round(100 * cedo / mortes)}% das suas mortes ao vivo foram nos primeiros 20 s do round ({cedo} de {mortes}). "
                                 "Espere o utilitário e o time antes de se expor."})
        if sem / mortes >= 0.25:
            out.append({"titulo": "Morre sem atirar",
                        "texto": f"{sem} de {mortes} mortes ao vivo foram sem nenhum tiro. Pré-mire os ângulos comuns e use o som."})
    for tit, n in (comp.get("problemas") or {}).items():
        if n >= 2:
            out.append({"titulo": tit, "texto": f"Apareceu em {n} partidas ao vivo. Veja “Compras para ajustar” no painel ao vivo."})
    for mapa, zs in zonas.items():
        for z, n in sorted(zs.items(), key=lambda kv: -kv[1])[:1]:
            if n >= 3:
                out.append({"titulo": f"Zona {z} em {mapa.replace('de_', '').capitalize()}",
                            "texto": f"Você morreu {n}x na zona {z} em sessões ao vivo. Mude o ângulo ou o horário da entrada."})
    return out[:7]
