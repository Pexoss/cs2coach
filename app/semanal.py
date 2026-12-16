"""Resumo da semana: compara os ultimos 7 dias com os 7 anteriores (ou com o seu historico, se nao houver semana anterior)."""
from __future__ import annotations

import statistics
from datetime import datetime, timedelta

import metricas

# metricas que entram no resumo (as de leitura mais simples)
CHAVES = ["kd", "adr", "hs_kills", "abertura", "mortes_trocadas", "flash_eficaz", "sem_atirar", "fora_visao", "cego",
          "rifle_parado", "util_dano_round", "util_rounds"]
MIN_MUDANCA = 0.06        # so conta como mudanca se passou de 6% do valor anterior


def _data(r):
    for f in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(r.get("data_demo") or "")[:16 if f.endswith("M") else 10], f)
        except ValueError:
            continue
    return None


def _media(rs, chave):
    vs = [v for v in (metricas.valor(r["res"], chave) for r in rs) if v is not None]
    return (statistics.fmean(vs), len(vs)) if vs else (None, 0)


def resumo(resultados: list, hoje: datetime | None = None) -> dict | None:
    hoje = hoje or datetime.now()
    datados = [(r, _data(r)) for r in resultados]
    datados = [(r, d) for r, d in datados if d]
    atual = [r for r, d in datados if hoje - timedelta(days=7) <= d <= hoje + timedelta(days=1)]
    if not atual:
        return None
    anterior = [r for r, d in datados if hoje - timedelta(days=14) <= d < hoje - timedelta(days=7)]
    base_nome = "na semana anterior"
    if not anterior:
        anterior = [r for r, d in datados if d < hoje - timedelta(days=7)]
        base_nome = "no seu histórico antes disso"
    melhorou, piorou = [], []
    if anterior:
        for ch in CHAVES:
            rotulo, suf, melhor, _ = metricas.METRICAS[ch]
            a, na = _media(atual, ch)
            b, nb = _media(anterior, ch)
            if a is None or b is None or na < 1 or nb < 2 or abs(b) < 1e-9:
                continue
            delta = (a - b) / abs(b)
            if abs(delta) < MIN_MUDANCA:
                continue
            bom = (delta > 0) == (melhor == "alto")
            item = {"chave": ch, "rotulo": rotulo, "sufixo": suf, "agora": round(a, 2), "antes": round(b, 2), "delta": round(delta * 100)}
            (melhorou if bom else piorou).append(item)
    melhorou.sort(key=lambda x: -abs(x["delta"]))
    piorou.sort(key=lambda x: -abs(x["delta"]))
    # foco da semana: o que mais piorou; sem piora, o ponto fraco de sempre
    foco = piorou[0]["rotulo"] if piorou else None
    return {"partidas": len(atual), "base": base_nome, "tem_base": bool(anterior),
            "kd": _media(atual, "kd")[0], "adr": _media(atual, "adr")[0],
            "melhorou": melhorou[:3], "piorou": piorou[:3], "foco": foco}
