"""Economia por round e uso de granadas, a partir da demo.

Economia: a cada round, no fim do tempo de compra, o valor do equipamento de cada jogador diz se foi eco, force ou compra cheia.
Utilitarios: dano de HE e molotov (em inimigos e em aliados), quantas granadas de cada tipo e em quantos rounds voce usou algo.
"""
from __future__ import annotations

ECO_ATE = 1500          # equipamento abaixo disso = eco (so pistola/kevlar)
FORCE_ATE = 3900        # entre ECO_ATE e isso = force; acima = compra cheia
SALDO_PARADO = 4000     # chegou ao round com tanto dinheiro e comprou pouco
PROPS = ["balance", "start_balance", "current_equip_value", "cash_spent_this_round", "team_num"]


def _pct(a, b):
    return round(100.0 * a / b, 1) if b else None


def _tipo(equip, saldo_inicial):
    if saldo_inicial is not None and saldo_inicial <= 800 and equip < ECO_ATE:
        return "pistola"
    if equip < ECO_ATE:
        return "eco"
    if equip < FORCE_ATE:
        return "force"
    return "cheia"


def analise_economia(demo, sid: str):
    """Retorna dict com 'rounds' e 'resumo', ou None se a demo nao trouxe dados de dinheiro."""
    ticks = [int(r[1]) for r in demo.rounds]
    if not ticks:
        return None
    df = demo.parser.parse_ticks(PROPS, ticks=ticks)
    if df is None or not len(df) or "current_equip_value" not in df.columns:
        return None
    df = df.copy()
    df["steamid"] = df["steamid"].map(lambda x: str(int(x)))
    por_tick = {rn: t for rn, t, _ in demo.rounds}
    rounds = []
    for rn, t in por_tick.items():
        linhas = df[df["tick"] == t]
        eu = linhas[linhas["steamid"] == sid]
        if not len(eu):
            continue
        eu = eu.iloc[0]
        time_ = int(eu["team_num"])
        mates = linhas[(linhas["team_num"] == time_) & (linhas["steamid"] != sid)]
        eq_mates = [int(v) for v in mates["current_equip_value"]]
        eco_mates = sum(1 for v in eq_mates if v < ECO_ATE)
        cheia_mates = sum(1 for v in eq_mates if v >= FORCE_ATE)
        saldo0 = int(eu["start_balance"])
        equip = int(eu["current_equip_value"])
        venc = demo.vencedores.get(rn)
        rounds.append({
            "round": rn, "lado": "T" if time_ == 2 else "CT", "saldo_inicial": saldo0, "gasto": int(eu["cash_spent_this_round"]),
            "saldo_final": int(eu["balance"]), "equip": equip, "tipo": _tipo(equip, saldo0),
            "time_media": int(sum(eq_mates) / len(eq_mates)) if eq_mates else None,
            "mates_eco": eco_mates, "mates_cheia": cheia_mates,
            "resultado": None if venc is None else ("V" if venc == time_ else "D"),
        })
    if not rounds:
        return None

    def grupo(tipo):
        g = [r for r in rounds if r["tipo"] == tipo]
        dec = [r for r in g if r["resultado"]]
        return {"rounds": len(g), "vitorias": sum(1 for r in dec if r["resultado"] == "V"),
                "pct_vitoria": _pct(sum(1 for r in dec if r["resultado"] == "V"), len(dec))}
    # cheia sozinho: comprou tudo enquanto 3+ companheiros estavam de eco (o time nao consegue te apoiar)
    sozinho = [r for r in rounds if r["tipo"] == "cheia" and r["mates_eco"] >= 3]
    # fora do time: eco/force enquanto 3+ companheiros compraram cheio
    fora = [r for r in rounds if r["tipo"] in ("eco", "force") and r["mates_cheia"] >= 3 and r["saldo_inicial"] >= FORCE_ATE]
    parado = [r for r in rounds if r["saldo_inicial"] >= SALDO_PARADO and r["equip"] < FORCE_ATE]
    resumo = {"pistola": grupo("pistola"), "eco": grupo("eco"), "force": grupo("force"), "cheia": grupo("cheia"),
              "cheia_sozinho": [r["round"] for r in sozinho], "fora_do_time": [r["round"] for r in fora],
              "dinheiro_parado": [r["round"] for r in parado],
              "equip_medio": int(sum(r["equip"] for r in rounds) / len(rounds))}
    return {"rounds": rounds, "resumo": resumo}


def analise_utilitarios(demo, sid: str, meu_time: int | None = None):
    """Granadas lancadas e dano de HE/molotov. None se nada pode ser lido."""
    from analisar_demo import evento  # evita import circular no topo

    def lancadas(nome):
        try:
            e = evento(demo.parser, nome)
            return e[e["user_steamid"].astype(str) == sid] if len(e) else e
        except Exception:
            return None
    he, molo, fumaca, flash = (lancadas(n) for n in ("hegrenade_detonate", "inferno_startburn", "smokegrenade_detonate", "flashbang_detonate"))
    if all(x is None for x in (he, molo, fumaca, flash)):
        return None

    def n(x):
        return 0 if x is None else int(len(x))
    h = demo.hurt
    meu = h[h["attacker_steamid"].astype(str) == sid]
    dano = {"he": {"inimigos": 0, "aliados": 0}, "molotov": {"inimigos": 0, "aliados": 0}}
    for arma, chave in (("hegrenade", "he"), ("inferno", "molotov")):
        linhas = meu[meu["weapon"] == arma]
        for r in linhas.itertuples():
            if str(r.user_steamid) == sid:
                continue                           # dano em si mesmo nao conta
            alvo = "aliados" if int(r.user_team_num) == int(r.attacker_team_num) else "inimigos"
            dano[chave][alvo] += int(r.dmg_health)
    total_rounds = len(demo.rounds)
    rounds_com = set()
    for x in (he, molo, fumaca, flash):
        if x is not None and len(x) and "rnd" not in x.columns:
            x = demo._marcar(x)
        if x is not None and len(x):
            rounds_com |= set(int(v) for v in x["rnd"])
    return {"he": {"lancadas": n(he), **dano["he"]}, "molotov": {"lancadas": n(molo), **dano["molotov"]},
            "fumaca": {"lancadas": n(fumaca)}, "flash": {"lancadas": n(flash)},
            "rounds_com_util": len(rounds_com), "rounds": total_rounds,
            "pct_rounds_com_util": _pct(len(rounds_com), total_rounds),
            "dano_util_inimigo": dano["he"]["inimigos"] + dano["molotov"]["inimigos"],
            "dano_util_aliado": dano["he"]["aliados"] + dano["molotov"]["aliados"]}


def dicas(res: dict):
    """(dicas, fortes) a partir de res['economia'] e res['utilitarios']."""
    d, f = [], []
    eco = (res.get("economia") or {}).get("resumo")
    if eco:
        n = len(res["economia"]["rounds"])
        if len(eco["cheia_sozinho"]) >= 2:
            d.append({"prioridade": 2, "titulo": "Você compra tudo quando o time está de eco",
                      "evidencia": f"Em {len(eco['cheia_sozinho'])} rounds (ex.: {', '.join(map(str, eco['cheia_sozinho'][:4]))}) você fez compra cheia "
                                   "com 3 ou mais companheiros gastando pouco.",
                      "acao": "Combine a economia: se o time vai de eco, compre menos ou dê (dropar) arma para um companheiro. "
                              "Todos na mesma compra ganham mais rounds do que um jogador sozinho armado."})
        if len(eco["fora_do_time"]) >= 2:
            d.append({"prioridade": 3, "titulo": "Você fica de fora da compra do time",
                      "evidencia": f"Em {len(eco['fora_do_time'])} rounds você comprou pouco com 3 ou mais companheiros em compra cheia e dinheiro para acompanhar.",
                      "acao": "Quando o time compra, acompanhe. Poupar sozinho enfraquece o round de todos."})
        if len(eco["dinheiro_parado"]) >= 2:
            d.append({"prioridade": 3, "titulo": "Dinheiro parado na conta",
                      "evidencia": f"Em {len(eco['dinheiro_parado'])} rounds você tinha ${SALDO_PARADO}+ e comprou menos que uma compra cheia.",
                      "acao": "Dinheiro guardado não vence round. Compre utilitário completo (flash, smoke, molotov) ou dê arma a quem está sem."})
        e_ = eco["eco"]
        if e_["rounds"] >= 3 and e_["pct_vitoria"] is not None and e_["pct_vitoria"] >= 40:
            f.append(f"Rounds de eco bem aproveitados: {e_['vitorias']} vitórias em {e_['rounds']}.")
        c_ = eco["cheia"]
        if c_["rounds"] >= 5 and c_["pct_vitoria"] is not None and c_["pct_vitoria"] < 40:
            d.append({"prioridade": 3, "titulo": "Compras cheias que não viram vitória",
                      "evidencia": f"Com compra cheia seu time venceu só {c_['vitorias']} de {c_['rounds']} rounds ({c_['pct_vitoria']:.0f}%).",
                      "acao": "Rounds com arma completa são os que mais pesam: use utilitário junto, jogue para o time e evite duelos sozinho."})
        _ = n
    ut = res.get("utilitarios")
    if ut:
        if ut["dano_util_aliado"] >= 20:
            d.append({"prioridade": 2, "titulo": "Suas granadas machucam os próprios aliados",
                      "evidencia": f"{ut['dano_util_aliado']} de dano em companheiros com HE/molotov.",
                      "acao": "Avise o time antes de lançar e evite molotov em corredores por onde seus companheiros vão passar."})
        lanc_dano = ut["he"]["lancadas"] + ut["molotov"]["lancadas"]
        if lanc_dano >= 6 and ut["dano_util_inimigo"] / lanc_dano < 12:
            d.append({"prioridade": 3, "titulo": "Suas HEs e molotovs causam pouco dano",
                      "evidencia": f"{ut['dano_util_inimigo']} de dano em inimigos com {lanc_dano} granadas ({ut['dano_util_inimigo'] / lanc_dano:.0f} por granada).",
                      "acao": "Lance onde o inimigo fica parado (cantos, planta) ou para tirar posição. HE é boa para terminar duelos de vida baixa; "
                              "molotov para negar passagem."})
        elif lanc_dano >= 6 and ut["dano_util_inimigo"] / lanc_dano >= 30:
            f.append(f"Utilitário que machuca: {ut['dano_util_inimigo']} de dano em inimigos com HE e molotov.")
        if ut["rounds"] >= 10 and (ut["pct_rounds_com_util"] or 0) < 40:
            d.append({"prioridade": 3, "titulo": "Você usa pouco utilitário",
                      "evidencia": f"Só em {ut['rounds_com_util']} de {ut['rounds']} rounds ({ut['pct_rounds_com_util']:.0f}%) você lançou alguma granada.",
                      "acao": "Compre e use pelo menos uma flash ou smoke por round de compra cheia. É o que abre espaço para entrar sem duelo no escuro."})
        elif ut["rounds"] >= 10 and (ut["pct_rounds_com_util"] or 0) >= 70:
            f.append(f"Bom uso de utilitário: granadas em {ut['pct_rounds_com_util']:.0f}% dos rounds.")
    return d, f
