"""Economia por round e uso de granadas, a partir da demo.

Economia: a cada round, no fim do tempo de compra, o valor do equipamento de cada jogador diz se foi eco, force ou compra cheia.
Utilitarios: dano de HE e molotov (em inimigos e em aliados), quantas granadas de cada tipo e em quantos rounds voce usou algo.
"""
from __future__ import annotations

ECO_ATE = 1500          # equipamento abaixo disso = eco (so pistola/kevlar)
FORCE_ATE = 3900        # entre ECO_ATE e isso = force; acima = compra cheia
SALDO_PARADO = 4000     # chegou ao round com tanto dinheiro e comprou pouco
PROPS = ["balance", "start_balance", "current_equip_value", "cash_spent_this_round", "team_num",
         "inventory", "armor_value", "has_helmet", "has_defuser"]
CLASSES = {
    "rifle": {"ak-47", "m4a4", "m4a1-s", "galil ar", "famas", "sg 553", "aug"},
    "sniper": {"awp", "ssg 08", "scar-20", "g3sg1"},
    "smg": {"mac-10", "mp9", "mp7", "mp5-sd", "ump-45", "p90", "pp-bizon"},
    "pesada": {"nova", "xm1014", "mag-7", "sawed-off", "m249", "negev"},
}
UTIL_NOMES = {"flashbang": "flash", "smoke grenade": "smoke", "he grenade": "he", "molotov": "molotov", "incendiary grenade": "molotov"}


def _inventario(inv):
    """(nome da arma principal, classe, {util: qtd}) a partir da lista 'inventory' do demoparser."""
    arma, classe, util = None, "pistola", {"flash": 0, "smoke": 0, "he": 0, "molotov": 0}
    try:
        itens = list(inv)
    except TypeError:
        itens = []
    for it in itens:
        n = str(it).lower()
        if n in UTIL_NOMES:
            util[UTIL_NOMES[n]] += 1
            continue
        for cl, nomes in CLASSES.items():
            if n in nomes:
                arma, classe = str(it), cl
    return arma, classe, util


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
        inim = linhas[linhas["team_num"] != time_]
        eq_inim = [int(v) for v in inim["current_equip_value"]]
        arma, classe, util = _inventario(eu["inventory"]) if "inventory" in eu.index else (None, "pistola", {})
        t0 = int(por_tick[rn])
        morreu_em = None
        if "rnd" in demo.death.columns:
            md = demo.death[(demo.death["rnd"] == rn) & (demo.death["user_steamid"].astype(str) == sid)]
            if len(md):
                morreu_em = round((int(md.iloc[0]["tick"]) - t0) / 64.0, 1)
        kills_eu = int(((demo.death["rnd"] == rn) & (demo.death["attacker_steamid"].astype(str) == sid)
                        & (demo.death["user_steamid"].astype(str) != sid)).sum()) if "rnd" in demo.death.columns else 0
        rounds.append({
            "arma": arma, "classe": classe, "util": util, "util_total": sum(util.values()),
            "colete": int(eu["armor_value"]) if "armor_value" in eu.index else None,
            "capacete": bool(eu["has_helmet"]) if "has_helmet" in eu.index else None,
            "defuser": bool(eu["has_defuser"]) if "has_defuser" in eu.index else None,
            "inim_media": int(sum(eq_inim) / len(eq_inim)) if eq_inim else None,
            "inim_eco": sum(1 for v in eq_inim if v < ECO_ATE), "inim_cheia": sum(1 for v in eq_inim if v >= FORCE_ATE),
            "morreu_em": morreu_em, "kills": kills_eu,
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


# Precos aproximados de compra (CS2); servem so para dar ordem de grandeza nas sugestoes.
PRECO = {"kevlar": 650, "colete+capacete": 1000, "defuser": 400, "flash": 200, "smoke": 300, "he": 300, "molotov": 400}
CEDO_ARMA_S = 25      # perdeu a arma da compra cheia antes disso = round entregue cedo
VANTAGEM_EQUIP = 1500  # seu time com equipamento medio 1500+ acima do inimigo


def analise_dinheiro(eco: dict | None):
    """Ideias de compra e rounds perdidos que o equipamento ou a posicao poderiam ter virado.
    Usa so campos de analise_economia; rounds sem os campos novos (analises antigas) sao ignorados."""
    if not eco or not eco.get("rounds"):
        return None
    rs = eco["rounds"]
    novos = [r for r in rs if r.get("inim_media") is not None or r.get("colete") is not None]
    if not novos:
        return {"ideias": [], "ganhaveis": [], "tem_dados": False, "contra": {}}
    ideias, ganhaveis = [], []

    def add(r, titulo, texto, custo=None):
        ideias.append({"round": r["round"], "titulo": titulo, "texto": texto, "custo": custo})

    for r in novos:
        n, tipo, lado = r["round"], r["tipo"], r["lado"]
        if tipo == "cheia":
            if r.get("util_total") is not None and r["util_total"] <= 1 and r["saldo_inicial"] >= 4500:
                add(r, "Compra cheia quase sem granada",
                    f"Round {n}: arma completa com {r['util_total']} granada(s) e ${r['saldo_final']} sobrando. "
                    "Uma flash e uma smoke (≈$500) abrem espaço para entrar ou segurar sem duelo no escuro.", PRECO["flash"] + PRECO["smoke"])
            if r.get("colete") is not None and (r["colete"] < 50 or r.get("capacete") is False) and r["saldo_final"] >= 650:
                add(r, "Colete/capacete incompleto",
                    f"Round {n}: você entrou com colete {r['colete']}%{' e sem capacete' if r.get('capacete') is False else ''} "
                    f"e ainda tinha ${r['saldo_final']}. Colete+capacete (≈$1.000) evita morrer com um tiro na cabeça.", PRECO["colete+capacete"])
            if lado == "CT" and r.get("defuser") is False and r["saldo_final"] >= 400:
                add(r, "Sem kit de desarme",
                    f"Round {n}: sobrou ${r['saldo_final']} e você não tinha kit. Sem ele, o desarme leva 10 s em vez de 5 s.", PRECO["defuser"])
        if tipo == "force" and (r.get("inim_cheia") or 0) >= 4 and r["resultado"] == "D":
            add(r, "Force contra compra cheia",
                f"Round {n}: force (${r['equip']}) contra {r.get('inim_cheia')} inimigos com compra cheia e derrota. "
                "Guardar o dinheiro daria compra cheia completa no round seguinte, em vez de duas compras fracas seguidas.")
        if tipo == "eco" and r["saldo_inicial"] >= 2000 and (r.get("inim_cheia") or 0) >= 4 and r["resultado"] == "D" and r["saldo_final"] < 500:
            add(r, "Gastou o que daria uma compra no próximo round",
                f"Round {n}: começou com ${r['saldo_inicial']} e gastou quase tudo em equipamento fraco.")
        if r["saldo_inicial"] >= SALDO_PARADO and r["equip"] < FORCE_ATE:
            add(r, "Dinheiro parado",
                f"Round {n}: chegou com ${r['saldo_inicial']} e equipou ${r['equip']}. Compre utilitário ou dê arma a quem está sem.")

    # rounds perdidos que a compra ou a posicao poderiam ter virado
    for r in novos:
        if r["resultado"] != "D":
            continue
        n, fatores, pontos = r["round"], [], 0
        media_time = r.get("time_media")
        if (r.get("inim_eco") or 0) >= 3:
            fatores.append(f"{r['inim_eco']} inimigos de eco")
            pontos += 2
        if media_time is not None and r.get("inim_media") is not None and media_time - r["inim_media"] >= VANTAGEM_EQUIP:
            fatores.append(f"seu time tinha ${media_time - r['inim_media']} a mais de equipamento por jogador")
            pontos += 2
        if r["tipo"] == "cheia" and r.get("morreu_em") is not None and r["morreu_em"] <= CEDO_ARMA_S:
            arma = r.get("arma") or "sua arma"
            fatores.append(f"você morreu aos {r['morreu_em']:.0f} s com {arma}, sem tempo de render (posição/troca)")
            pontos += 2
        if r["tipo"] == "cheia" and r.get("util_total") is not None and r["util_total"] <= 1:
            fatores.append("quase sem granadas")
            pontos += 1
        if r.get("colete") is not None and r["tipo"] == "cheia" and (r["colete"] < 50 or r.get("capacete") is False):
            fatores.append("colete/capacete incompletos")
            pontos += 1
        if r["tipo"] == "force" and (r.get("inim_cheia") or 0) >= 4:
            fatores.append("force contra compra cheia (round difícil; guardar teria sido melhor)")
        # so conta como "ganhavel" com vantagem real de equipamento ou perda precoce da arma
        if pontos >= 2:
            ganhaveis.append({"round": n, "lado": r["lado"], "fatores": fatores, "pontos": pontos})
    ganhaveis.sort(key=lambda g: (-g["pontos"], g["round"]))

    def taxa(sel):
        dec = [r for r in novos if r["resultado"] and sel(r)]
        v = sum(1 for r in dec if r["resultado"] == "V")
        return {"rounds": len(dec), "vitorias": v, "pct": _pct(v, len(dec))}
    contra = {"cheia_vs_eco": taxa(lambda r: r["tipo"] == "cheia" and (r.get("inim_eco") or 0) >= 3),
              "cheia_vs_cheia": taxa(lambda r: r["tipo"] == "cheia" and (r.get("inim_cheia") or 0) >= 4),
              "force_vs_cheia": taxa(lambda r: r["tipo"] == "force" and (r.get("inim_cheia") or 0) >= 4),
              "eco_vs_cheia": taxa(lambda r: r["tipo"] == "eco" and (r.get("inim_cheia") or 0) >= 4)}
    return {"ideias": ideias, "ganhaveis": ganhaveis, "tem_dados": True, "contra": contra}


# ---------------------------------------------------------------- ao vivo (GSI)
GRANADAS_GSI = {"weapon_flashbang": "flash", "weapon_smokegrenade": "smoke", "weapon_hegrenade": "he",
                "weapon_molotov": "molotov", "weapon_incgrenade": "molotov"}
TIPOS_GSI = {"Rifle": "rifle", "SniperRifle": "sniper", "SubmachineGun": "smg", "Shotgun": "pesada", "Machine Gun": "pesada"}
BONUS_DERROTA = (1400, 1900, 2400, 2900, 3400)   # premio por derrota, conforme derrotas seguidas (aproximado)


def bonus_derrota(seguidas):
    try:
        i = int(seguidas or 0)
    except (TypeError, ValueError):
        i = 0
    return BONUS_DERROTA[max(0, min(i, len(BONUS_DERROTA) - 1))]


def ler_estado_gsi(jog: dict):
    """Dinheiro e equipamento do jogador a partir do pacote do GSI; None se o jogo nao enviou dinheiro."""
    est = (jog or {}).get("state") or {}
    try:
        dinheiro = int(est["money"])
    except (KeyError, TypeError, ValueError):
        return None
    def _i(v):
        try:
            return int(v)
        except (TypeError, ValueError):
            return None
    util = {"flash": 0, "smoke": 0, "he": 0, "molotov": 0}
    arma, classe = None, "pistola"
    for w in ((jog or {}).get("weapons") or {}).values():
        if not isinstance(w, dict):
            continue
        n = str(w.get("name") or "")
        if n in GRANADAS_GSI:
            util[GRANADAS_GSI[n]] += max(1, _i(w.get("ammo_reserve")) or 1)
        elif w.get("type") in TIPOS_GSI:
            arma, classe = n.replace("weapon_", ""), TIPOS_GSI[w["type"]]
    return {"saldo": dinheiro, "equip": _i(est.get("equip_value")) or 0, "colete": _i(est.get("armor")),
            "capacete": bool(est.get("helmet")) if "helmet" in est else None,
            "defuser": bool(est.get("defusekit")) if "defusekit" in est else None,
            "arma": arma, "classe": classe, "util": util, "util_total": sum(util.values())}


def conselho_de_compra(e: dict | None, lado: str | None, jogados=None, derrotas_seguidas=0):
    """Sugestoes ao vivo a partir do estado atual. Precos aproximados."""
    if not e:
        return {"tipo": None, "dicas": [], "projecao": None}
    saldo, equip = e["saldo"], e["equip"]
    total = saldo + equip
    pistola = jogados in (0, 12)      # rounds ja jogados: 0 = 1o round, 12 = 1o do segundo tempo
    dicas = []
    if pistola:
        tipo = "pistola"
        dicas.append("Round de pistola: colete ($650) ou utilitário rendem mais que gastar tudo numa arma. "
                     + ("Kit de desarme ($400) vale se o time vai defender o bomb." if lado == "CT" else "Flash e smoke ajudam a entrar no bomb."))
    elif total >= FORCE_ATE + 1000:
        tipo = "cheia"
        if e["classe"] in ("pistola", "smg", "pesada") and saldo >= 2700:
            dicas.append(f"Você tem ${saldo}: dá para um rifle (AK ≈$2.700, M4 ≈$2.900).")
        if e["colete"] is not None and (e["colete"] < 50 or e["capacete"] is False) and saldo >= 650:
            dicas.append("Falta colete e capacete: ≈$1.000 antes de granadas extras.")
        if lado == "CT" and e["defuser"] is False and saldo >= 400:
            dicas.append("Kit de desarme (≈$400): corta o desarme de 10 s para 5 s.")
        if e["util_total"] <= 1 and saldo >= 500:
            dicas.append(("Sem nenhuma granada" if not e["util_total"] else "Só 1 granada") + ": flash + smoke (≈$500) abrem espaço sem duelo no escuro.")
        if e["util"]["molotov"] == 0 and saldo >= 900:
            dicas.append("Um molotov (≈$400) nega passagem ou limpa um canto.")
        if saldo >= SALDO_PARADO and not dicas:
            dicas.append(f"${saldo} parados: dê arma a um companheiro sem equipamento.")
        if not dicas:
            dicas.append("Compra completa. Jogue junto com o time e use as granadas antes de duelar.")
    elif total >= ECO_ATE + 1500:
        tipo = "force"
        dicas.append("Compra de force: só vale se o time inteiro for junto e o inimigo estiver fraco. "
                     "Contra 4-5 inimigos com compra cheia, guardar costuma render mais (compra completa no round seguinte).")
        if e["colete"] is not None and e["colete"] < 50 and saldo >= 650:
            dicas.append("Se comprar, prefira colete + pistola boa/SMG, não só uma arma.")
    else:
        tipo = "eco"
        dicas.append("Eco: guarde para comprar completo no round seguinte. Só gaste se o time vai de eco junto.")
    if tipo != "pistola" and saldo >= SALDO_PARADO + 1000 and e["equip"] < FORCE_ATE:
        dicas.append("Você está com muito dinheiro e pouco equipamento: complete a compra antes do round começar.")
    proj = None
    if saldo is not None:
        proj = {"perdendo": saldo + bonus_derrota(derrotas_seguidas), "bonus": bonus_derrota(derrotas_seguidas)}
    return {"tipo": tipo, "dicas": dicas, "projecao": proj}


JANELA_FUMACA_S = 10          # a fumaca "ajudou" se o time fez uma kill ou plantou a bomba ate 10 s depois dela fechar


def _fumacas_uteis(demo, fumaca, sid):
    """Quantas das suas fumacas foram seguidas, em ate 10 s, de kill de alguem do seu time ou de plant da bomba.
    Criterio simples e declarado: nao prova que a fumaca causou o resultado, so que o time agiu protegido por ela."""
    if fumaca is None or not len(fumaca):
        return None
    try:
        from analisar_demo import TICKRATE, evento
        mortes = demo.death
        if "attacker_team_num" not in mortes.columns:
            return None
        janela = JANELA_FUMACA_S * TICKRATE
        try:
            plants = evento(demo.parser, "bomb_planted")
            plant_ticks = [int(t) for t in plants["tick"]] if len(plants) else []
        except Exception:
            plant_ticks = []
        uteis = 0
        meus = demo.fire[demo.fire["user_steamid"].astype(str) == sid]
        for r in fumaca.itertuples():
            t0 = int(r.tick)
            ant = meus[meus["tick"] <= t0]                       # lado de quem jogou: do ultimo tiro seu antes da fumaca
            time = int(ant.iloc[-1]["user_team_num"]) if len(ant) else (int(meus.iloc[0]["user_team_num"]) if len(meus) else None)
            ks = mortes[(mortes["tick"] >= t0) & (mortes["tick"] <= t0 + janela)]
            ok = False
            if time is not None and len(ks):
                ok = bool(((ks["attacker_team_num"].astype(int) == time) & (ks["user_team_num"].astype(int) != time)).any())
            if not ok and time == 2 and any(t0 <= t <= t0 + janela for t in plant_ticks):
                ok = True
            uteis += ok
        return int(uteis)
    except Exception:
        return None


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
    fumacas_uteis = _fumacas_uteis(demo, fumaca, sid)
    total_rounds = len(demo.rounds)
    rounds_com = set()
    for x in (he, molo, fumaca, flash):
        if x is not None and len(x) and "rnd" not in x.columns:
            x = demo._marcar(x)
        if x is not None and len(x):
            rounds_com |= set(int(v) for v in x["rnd"])
    return {"he": {"lancadas": n(he), **dano["he"]}, "molotov": {"lancadas": n(molo), **dano["molotov"]},
            "fumaca": {"lancadas": n(fumaca), "uteis": fumacas_uteis}, "flash": {"lancadas": n(flash)},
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
        din = analise_dinheiro(res["economia"])
        if din and din["tem_dados"]:
            sem_util = [i for i in din["ideias"] if i["titulo"].startswith("Compra cheia quase")]
            if len(sem_util) >= 2:
                d.append({"prioridade": 2, "titulo": "Compra cheia sem granadas",
                          "evidencia": f"Em {len(sem_util)} compras cheias (rounds {', '.join(str(i['round']) for i in sem_util[:5])}) você levou 0 ou 1 granada e ainda sobrou dinheiro.",
                          "acao": "Reserve ≈$500 para flash e smoke antes de pensar em arma melhor. Entrar sem utilitário é duelo no escuro."})
            sem_col = [i for i in din["ideias"] if i["titulo"].startswith("Colete")]
            if len(sem_col) >= 2:
                d.append({"prioridade": 2, "titulo": "Colete e capacete incompletos",
                          "evidencia": f"Em {len(sem_col)} rounds de compra cheia você entrou com proteção incompleta tendo dinheiro para completar.",
                          "acao": "Primeiro colete+capacete, depois granada, só então o extra. Um tiro na cabeça decide muitos duelos."})
            fc = din["contra"]["force_vs_cheia"]
            if fc["rounds"] >= 3 and (fc["pct"] or 0) <= 20:
                d.append({"prioridade": 3, "titulo": "Force contra compra cheia quase nunca funciona",
                          "evidencia": f"{fc['vitorias']} vitória(s) em {fc['rounds']} forces contra time com compra cheia.",
                          "acao": "Contra 4-5 inimigos armados completos, guarde (eco) e junte para uma compra cheia coordenada no round seguinte."})
            gn = [g for g in din["ganhaveis"] if g["pontos"] >= 3]
            if len(gn) >= 2:
                d.append({"prioridade": 2, "titulo": "Rounds com vantagem de equipamento que foram perdidos",
                          "evidencia": f"{len(gn)} derrotas (ex.: round {', '.join(str(g['round']) for g in gn[:4])}) tinham vantagem de dinheiro ou perda cedo da arma.",
                          "acao": "Quando o time está mais armado, jogue junto e em troca: morrer cedo com a arma cara joga a vantagem fora."})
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
