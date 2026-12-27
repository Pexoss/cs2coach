"""Pontuacao do jogador lida da propria demo: CS Rating (Premier) e rank (Competitivo / Wingman).

A demo de partidas do Valve guarda, no inicio da partida, o rating/rank de cada jogador e o que ele passaria a ter se
vencer, perder ou empatar. Com o placar da demo dá para dizer se a partida subiu ou desceu a pontuação.
Demos de outros servidores (Faceit etc.) não trazem isso: nesse caso nada é mostrado.
"""
from __future__ import annotations

TIPOS = {11: "premier", 6: "competitivo", 7: "wingman", 10: "danger"}
ROTULO = {"premier": "Premier", "competitivo": "Competitivo", "wingman": "Braço Direito (Wingman)", "danger": "Zona de Perigo"}

# Competitivo/Wingman: 1..18
NOMES_RANK = ["Sem rank", "Prata I", "Prata II", "Prata III", "Prata IV", "Prata Elite", "Prata Elite Mestre",
              "Ouro Nova I", "Ouro Nova II", "Ouro Nova III", "Ouro Nova Mestre", "Mestre Guardião I", "Mestre Guardião II",
              "Mestre Guardião Elite", "Distinto Mestre Guardião", "Águia Lendária", "Águia Lendária Mestre",
              "Supremo Mestre Primeira Classe", "Global Elite"]

# Premier: faixas de CS Rating (limite inferior, nome, cor)
FAIXAS_PREMIER = [(30000, "Dourado", "#e4ae39"), (25000, "Vermelho", "#eb4b4b"), (20000, "Rosa", "#d32ce6"),
                  (15000, "Roxo", "#8847ff"), (10000, "Azul", "#4b69ff"), (5000, "Azul-claro", "#5e98d9"),
                  (0, "Cinza", "#b0c3d9")]


def nome_rank(n) -> str:
    try:
        n = int(n)
    except (TypeError, ValueError):
        return "?"
    return NOMES_RANK[n] if 0 <= n < len(NOMES_RANK) else f"Rank {n}"


def cor_rank(n) -> str:
    """Cor do grupo de rank do Competitivo/Wingman."""
    try:
        n = int(n)
    except (TypeError, ValueError):
        return "#8a94a3"
    for lim, cor in ((18, "#f2c744"), (17, "#e8b63c"), (15, "#d9a441"), (11, "#5b8fd9"), (7, "#c99a3e"), (1, "#9fb0c0")):
        if n >= lim:
            return cor
    return "#8a94a3"


def faixa_premier(rating) -> tuple:
    r = int(rating or 0)
    for lim, nome, cor in FAIXAS_PREMIER:
        if r >= lim:
            return nome, cor
    return "Cinza", "#b0c3d9"


def fmt_rating(r) -> str:
    return f"{int(r):,}".replace(",", ".")


def _int(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return 0
    return 0 if f != f else int(f)


def extrair(demo, sid: str) -> dict | None:
    """{tipo, valor, se_vitoria, se_derrota, se_empate, placar, completa, resultado, delta, depois, lobby_medio} ou None."""
    if not demo.rounds:
        return None
    tick = int(demo.rounds[0][1])
    df = demo.parser.parse_ticks(["rank", "rank_if_win", "rank_if_loss", "rank_if_tie", "comp_rank_type", "competitive_wins", "team_num"],
                                 ticks=[tick])
    if df is None or not len(df):
        return None
    df = df.copy()
    df["steamid"] = df["steamid"].map(lambda v: str(int(v)) if v == v else "")
    eu = df[df["steamid"] == str(sid)]
    if eu.empty:
        return None
    eu = eu.iloc[0]
    tipo = TIPOS.get(_int(eu.get("comp_rank_type")))
    valor = _int(eu.get("rank"))
    if not tipo and valor > 0:
        # tipo de rank desconhecido para o programa: a escala decide (patente 1-18 e do Competitivo; rating Premier passa de 1.000)
        tipo = "premier" if valor >= 1000 else "competitivo"
    if not tipo or tipo == "danger":
        return None
    meu_time = _int(eu.get("team_num"))
    ganhos = {2: 0, 3: 0}
    for t in demo.vencedores.values():
        if t in ganhos:
            ganhos[t] += 1
    meus, deles = ganhos.get(meu_time, 0), ganhos.get(5 - meu_time, 0)
    meta = 9 if tipo == "wingman" else 13
    completa = max(meus, deles) >= meta or (meus + deles) >= 2 * meta - 2
    resultado = "vitoria" if meus > deles else "derrota" if meus < deles else "empate"
    out = {"tipo": tipo, "valor": valor, "vitorias_comp": _int(eu.get("competitive_wins")),
           "placar": [meus, deles], "completa": bool(completa), "resultado": resultado}
    if tipo == "premier":
        sv, sd, se = _int(eu.get("rank_if_win")), _int(eu.get("rank_if_loss")), _int(eu.get("rank_if_tie"))
        out.update({"se_vitoria": sv, "se_derrota": sd, "se_empate": se})
        if valor > 0:
            depois = {"vitoria": sv, "derrota": sd, "empate": se}[resultado]
            if depois:
                out["depois"], out["delta"] = depois, depois - valor
    outros = df[df["steamid"] != str(sid)]
    vals = [_int(v) for v in outros["rank"] if _int(v) > 0]
    if vals:
        out["lobby_medio"] = int(sum(vals) / len(vals))
    return out


def serie(resultados) -> dict:
    """Agrupa por tipo, em ordem cronologica: {tipo: [{id, data, mapa, valor, delta, depois, resultado, completa, mudou}]}.
    'mudou' = diferenca ate a partida seguinte analisada do mesmo tipo (ou None na ultima)."""
    por = {}
    for r in resultados:
        p = (r.get("res") or {}).get("pontuacao")
        if not p or not p.get("tipo"):
            continue
        por.setdefault(p["tipo"], []).append({
            "id": r["id"], "data": r.get("data_demo"), "mapa": r.get("mapa"), "valor": p.get("valor") or 0,
            "delta": p.get("delta"), "depois": p.get("depois"), "resultado": p.get("resultado"),
            "completa": p.get("completa", True), "placar": p.get("placar"), "lobby": p.get("lobby_medio")})
    for lista in por.values():
        for i, x in enumerate(lista):
            prox = next((y for y in lista[i + 1:] if y["valor"] > 0), None)
            x["mudou"] = (prox["valor"] - x["valor"]) if prox and x["valor"] > 0 else None
    return por


def por_mapa(lista) -> dict:
    """Competitivo/Wingman: o rank e por mapa. {mapa: {atual, melhor, partidas, data}} com so partidas que tinham rank,
    mais 'atual' (a ultima partida com rank, em qualquer mapa) e 'melhor_mapa' (mapa com o maior rank atual)."""
    mapas = {}
    ultima = None
    for x in lista:
        if x["valor"] <= 0:
            continue
        m = x.get("mapa") or "?"
        d = mapas.setdefault(m, {"atual": 0, "melhor": 0, "partidas": 0, "data": None})
        d["atual"], d["data"] = x["valor"], x.get("data")
        d["melhor"] = max(d["melhor"], x["valor"])
        d["partidas"] += 1
        ultima = (m, x["valor"])
    if not mapas:
        return {}
    melhor = max(mapas.items(), key=lambda kv: (kv[1]["atual"], kv[1]["partidas"]))
    return {"mapas": mapas, "atual": {"mapa": ultima[0], "valor": ultima[1]},
            "melhor_mapa": {"mapa": melhor[0], "valor": melhor[1]["atual"]}}


# Medias por faixa de CS Rating (partidas Premier de usuarios do MetaBot, https://metabot.gg/en/cs2/stats-by-level, consultado em 21/12/2026).
# Amostra pequena e de quem usa a ferramenta: serve so como referencia, nao como regra.
# (rating minimo, rotulo, HS%, ADR, K/D, KPR)
MEDIAS_FAIXA = [
    (20000, "Rosa (20.000+)", 45.5, 82.7, 1.06, 0.76),
    (15000, "Roxo (15.000-19.999)", 44.7, 79.8, 1.03, 0.73),
    (10000, "Azul (10.000-14.999)", 42.2, 81.1, 1.02, 0.74),
    (5000, "Azul-claro (5.000-9.999)", 40.6, 80.4, 1.00, 0.74),
    (0, "Cinza (0-4.999)", 37.4, 78.1, 0.96, 0.71),
]


def media_da_faixa(rating):
    """{faixa, hs, adr, kd, kpr} da faixa do rating, ou None se nao ha rating."""
    try:
        r = int(rating)
    except (TypeError, ValueError):
        return None
    if r <= 0:
        return None
    for minimo, nome, hs, adr, kd, kpr in MEDIAS_FAIXA:
        if r >= minimo:
            return {"faixa": nome, "hs": hs, "adr": adr, "kd": kd, "kpr": kpr}
    return None
