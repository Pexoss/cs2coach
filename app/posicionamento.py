# -*- coding: utf-8 -*-
"""Posicionamento a partir dos replays 2D: so VOCE e o que os inimigos fazem com voce.

Para cada lado (T e CT) separa o que aconteceu em cada round, e devolve achados em linguagem simples:
onde voce morre, de onde te matam, a que distancia, com que arma, se o time te troca, onde voce comeca o round
e em que zona voce sobrevive e ganha mais. Nao desenha nada: quem desenha e o hub.
"""
from __future__ import annotations

import json
import math

import armas as armas_mod
import armazem
import replay as replay_mod

N = 8                        # a grade do mapa tem 8 x 8 zonas (letra = coluna, numero = linha, 1 embaixo)
UNIDADE_PARA_METROS = 0.0254
JANELA_TROCA_S = 5.0
CEDO_S = 20.0                # morte "cedo" = nos primeiros 20 s do round
PERTO_M, LONGE_M = 10.0, 25.0
ISOLADO_M = 30.0
MIN_ZONA = 3                 # zona so vira "padrao" com 3 ou mais ocorrencias
LADOS = ("T", "CT")
ROTULO = {"T": "T (ataque)", "CT": "CT (defesa)"}


def zona(x, y, minx, miny, cw, ch, n=N):
    c = min(n - 1, max(0, int((x - minx) / cw)))
    r = min(n - 1, max(0, int((y - miny) / ch)))
    return c, r


def nome_zona(c, r):
    return f"{'ABCDEFGH'[c]}{r + 1}"


def regiao(c, r, n=N):
    """Onde a zona fica no mapa, em palavras (o norte e o topo da imagem do radar)."""
    v = "sul" if r < n / 3 else "norte" if r >= 2 * n / 3 else ""
    h = "oeste" if c < n / 3 else "leste" if c >= 2 * n / 3 else ""
    if not v and not h:
        return "centro do mapa"
    return f"{v}{'-' if v and h else ''}{h} do mapa"


def _zona_txt(c, r):
    return f"<b>{nome_zona(c, r)}</b> ({regiao(c, r)})"


def carregar(rs, n_max):
    """Replays (dicts) das partidas rs, com o id da partida junto."""
    ids = [r["id"] for r in rs][-n_max:] if n_max else [r["id"] for r in rs]
    out = []
    for pid in ids:
        bruto = replay_mod.ler(armazem.PASTA_DADOS, pid)
        if bruto is None:
            continue
        try:
            d = json.loads(bruto)
        except ValueError:
            continue
        d["_id"] = pid
        out.append(d)
    return out


def _dist_m(x1, y1, x2, y2):
    return math.hypot(x1 - x2, y1 - y2) * UNIDADE_PARA_METROS


def _frame_antes(frames, t):
    ult = None
    for tt, lin in frames:
        if tt > t:
            break
        ult = lin
    return ult


def coletar(replays, lado_sel="ambos"):
    """{'T': {...}, 'CT': {...}} com os fatos de cada round seu. Ver as chaves abaixo."""
    out = {l: {"rounds": 0, "vit": 0, "mortes": [], "kills": [], "inicio": [], "rounds_ruins": []} for l in LADOS}
    for dados in replays:
        eu = dados.get("eu", -1)
        for rd in dados.get("rounds", []):
            times = rd.get("times") or {}
            meu = times.get(str(eu))
            if meu not in (2, 3):
                continue
            lado = "T" if meu == 2 else "CT"
            if lado_sel != "ambos" and lado_sel != lado:
                continue
            o = out[lado]
            o["rounds"] += 1
            venceu = rd.get("venc") == meu
            o["vit"] += venceu
            evs = [e for e in rd.get("ev", []) if e.get("k") == "kill"]
            frames = rd.get("f", [])
            minha_morte = None
            for e in evs:
                if e.get("v") == eu and e.get("vx") is not None:
                    minha_morte = e
                    break
            # onde comecou o round: zona em que ficou mais tempo entre 8 e 35 s (se morreu antes, o que houver)
            amostra = []
            for t, lin in frames:
                if 8 <= t <= 35:
                    for i, x, y, _yaw, hp in lin:
                        if i == eu and hp > 0:
                            amostra.append((x, y))
            if not amostra:
                for t, lin in frames:
                    for i, x, y, _yaw, hp in lin:
                        if i == eu and hp > 0:
                            amostra.append((x, y))
                    if len(amostra) >= 6:
                        break
            if amostra:
                mx = sorted(p[0] for p in amostra)[len(amostra) // 2]
                my = sorted(p[1] for p in amostra)[len(amostra) // 2]
                o["inicio"].append({"x": mx, "y": my, "morreu": minha_morte is not None, "venceu": venceu})
            for e in evs:
                if e.get("a") == eu and e.get("v") != eu and e.get("ax") is not None:
                    o["kills"].append({"x": e["ax"], "y": e["ay"], "vx": e.get("vx"), "vy": e.get("vy"), "t": e["t"],
                                       "arma": e.get("arma") or ""})
            if minha_morte:
                e = minha_morte
                t = e["t"]
                morte = {"x": e["vx"], "y": e["vy"], "ax": e.get("ax"), "ay": e.get("ay"), "t": t, "arma": e.get("arma") or "",
                         "hs": e.get("hs"), "partida": dados["_id"], "round": rd.get("n"), "venceu": venceu}
                if e.get("ax") is not None and e.get("vx") is not None:
                    morte["dist"] = _dist_m(e["ax"], e["ay"], e["vx"], e["vy"])
                morte["trocada"] = any(o2.get("v") == e.get("a") and times.get(str(o2.get("a"))) == meu and 0 < o2["t"] - t <= JANELA_TROCA_S
                                       for o2 in evs if o2 is not e)
                lin = _frame_antes(frames, t)
                if lin:
                    mortos = {o2["v"] for o2 in evs if o2["t"] < t}
                    aliados = [(x, y) for i, x, y, _yaw, hp in lin
                               if i != eu and hp > 0 and times.get(str(i)) == meu and i not in mortos]
                    mine = next(((x, y) for i, x, y, _yaw, hp in lin if i == eu), None)
                    morte["aliados_vivos"] = len(aliados)
                    if aliados and mine:
                        morte["aliado_m"] = min(_dist_m(mine[0], mine[1], ax, ay) for ax, ay in aliados)
                o["mortes"].append(morte)
                if not venceu:
                    o["rounds_ruins"].append(morte)
    return out


def _top_zona(pontos, bounds):
    """(c, r) -> contagem, e o ponto medio da zona campea. pontos = [(x, y)]."""
    minx, miny, cw, ch = bounds
    z = {}
    for x, y in pontos:
        z[zona(x, y, minx, miny, cw, ch)] = z.get(zona(x, y, minx, miny, cw, ch), 0) + 1
    if not z:
        return None
    (c, r), q = max(z.items(), key=lambda kv: kv[1])
    xs = [x for x, y in pontos if zona(x, y, minx, miny, cw, ch) == (c, r)]
    ys = [y for x, y in pontos if zona(x, y, minx, miny, cw, ch) == (c, r)]
    return (c, r), q, sum(xs) / len(xs), sum(ys) / len(ys)


def _classe_arma(a):
    a = armas_mod.norm_arma(a)
    if a in ("awp", "ssg08", "scar20", "g3sg1"):
        return "sniper"
    if a in ("ak47", "m4a1", "m4a1_silencer", "m4a4", "galilar", "famas", "sg556", "aug"):
        return "rifle"
    if a in ("mac10", "mp9", "mp7", "mp5sd", "ump45", "p90", "bizon"):
        return "smg"
    if a in ("nova", "xm1014", "mag7", "sawedoff", "m249", "negev"):
        return "pesada"
    if a in ("hegrenade", "inferno", "molotov", "incgrenade"):
        return "granada"
    if a == "knife":
        return "faca"
    return "pistola"


def achados(fatos, bounds, lado):
    """Lista de achados do lado: {'tipo', 'titulo', 'texto', 'prio'(1 = mais importante), 'marca'(x, y, rotulo) ou None}."""
    f = fatos[lado]
    out = []
    rounds, mortes, kills = f["rounds"], f["mortes"], f["kills"]
    if not rounds:
        return out
    rot = ROTULO[lado]
    taxa = 100.0 * f["vit"] / rounds

    def add(tipo, titulo, texto, prio, marca=None):
        out.append({"tipo": tipo, "titulo": titulo, "texto": texto, "prio": prio, "marca": marca})
    if len(mortes) < 3:
        add("poucos", "Poucos dados", f"{len(mortes)} morte(s) em {rounds} rounds de {rot}. Jogue mais partidas para o padrão aparecer.", 9)
        return out
    n = len(mortes)
    # 1) zona onde voce morre
    tz = _top_zona([(m["x"], m["y"]) for m in mortes], bounds)
    if tz:
        (c, r), q, cx, cy = tz
        if q >= MIN_ZONA and q / n >= 0.25:
            add("viciada", "Você morre sempre no mesmo lugar",
                f"{q} de {n} mortes ({100 * q // n}%) foram na zona {_zona_txt(c, r)}. Se o inimigo já sabe onde você fica, ele chega "
                "preparado. Mude de ângulo, segure com uma granada (flash ou smoke) ou fique perto de um companheiro que te troque.",
                1, (cx, cy, f"morte · {q}"))
        else:
            add("espalhada", "Suas mortes estão espalhadas",
                f"Nenhuma zona concentra mais de {100 * (q or 0) // n}% das {n} mortes. O problema não é um ponto fixo: veja distância e tempo abaixo.", 5)
    # 2) de onde te matam
    origens = [(m["ax"], m["ay"]) for m in mortes if m.get("ax") is not None]
    to = _top_zona(origens, bounds) if len(origens) >= 3 else None
    if to:
        (c, r), q, cx, cy = to
        if q >= MIN_ZONA and q / len(origens) >= 0.25:
            add("origem", "De onde os inimigos te matam",
                f"{q} de {len(origens)} mortes vieram de inimigos na zona {_zona_txt(c, r)}. Quando for passar perto dali, olhe esse ângulo "
                "primeiro, jogue uma granada antes ou passe por outro caminho.", 2, (cx, cy, f"inimigo · {q}"))
    # 3) distancia
    ds = [m["dist"] for m in mortes if m.get("dist") is not None]
    if len(ds) >= 4:
        longe = sum(1 for d in ds if d >= LONGE_M)
        perto = sum(1 for d in ds if d < PERTO_M)
        mediana = sorted(ds)[len(ds) // 2]
        if longe / len(ds) >= 0.4:
            add("longe", "Você é morto de longe",
                f"{100 * longe // len(ds)}% das mortes foram a mais de {LONGE_M:.0f} m (mediana {mediana:.0f} m). Você está em linha aberta e longa: "
                "saia do ângulo depois de atirar, use fumaça para cortar a visão ou escolha uma posição com cobertura.", 2)
        elif perto / len(ds) >= 0.45:
            add("perto", "Você é morto de perto",
                f"{100 * perto // len(ds)}% das mortes foram a menos de {PERTO_M:.0f} m (mediana {mediana:.0f} m). Você é surpreendido de perto: "
                "jogue um passo para trás, de modo que o inimigo apareça na sua mira, e escute antes de avançar.", 2)
    # 4) arma do inimigo
    cls = {}
    for m in mortes:
        k = _classe_arma(m["arma"])
        cls[k] = cls.get(k, 0) + 1
    if cls.get("sniper", 0) >= 2 and cls["sniper"] / n >= 0.2:
        add("sniper", "Snipers te matam",
            f"{cls['sniper']} das {n} mortes foram de AWP/sniper. Contra AWP não fique em linha reta longa: atire e troque de lugar, "
            "use flash/smoke para cruzar ou jogue o ângulo curto.", 3)
    # 5) quando
    cedo = sum(1 for m in mortes if m["t"] <= CEDO_S)
    if cedo >= 3 and cedo / n >= 0.4:
        add("cedo", "Você morre nos primeiros 20 s",
            f"{cedo} de {n} mortes ({100 * cedo // n}%) foram logo no começo do round. Você faz o primeiro duelo e perde: "
            "deixe outro abrir, peça uma flash ou espere o inimigo vir quando está de CT.", 2)
    elif n >= 5 and sum(1 for m in mortes if m["t"] >= 60) / n >= 0.4:
        add("tarde", "Você morre no fim do round",
            f"{sum(1 for m in mortes if m['t'] >= 60)} de {n} mortes foram depois de 60 s. Nos rounds longos, não corra riscos desnecessários: "
            "jogue pelo tempo, com o time, e evite mudar de posição sozinho.", 3)
    # 6) troca e isolamento
    sem_troca = [m for m in mortes if not m["trocada"] and m.get("aliados_vivos", 0) >= 1]
    iso = [m for m in mortes if m.get("aliado_m") is not None and m["aliado_m"] > ISOLADO_M]
    if len(iso) >= 3 and len(iso) / n >= 0.3:
        add("isolado", "Você morre longe do time",
            f"{len(iso)} de {n} mortes sem nenhum companheiro vivo a menos de {ISOLADO_M:.0f} m. Sozinho, ninguém troca a sua morte: "
            "fique ao alcance de quem pode te ajudar.", 1)
    elif len(sem_troca) >= 4 and len(sem_troca) / n >= 0.5:
        add("sem_troca", "Suas mortes não são trocadas",
            f"{len(sem_troca)} de {n} mortes com o time vivo não foram vingadas em {JANELA_TROCA_S:.0f} s. "
            "Combine quem entra logo atrás de você ou jogue o mesmo ângulo de um companheiro.", 2)
    # 7) onde voce mata
    if len(kills) >= 5:
        tk = _top_zona([(k["x"], k["y"]) for k in kills], bounds)
        if tk and tk[1] >= MIN_ZONA:
            (c, r), q, cx, cy = tk
            minx, miny, cw, ch = bounds
            mz = sum(1 for m in mortes if zona(m["x"], m["y"], minx, miny, cw, ch) == (c, r))
            add("forte", "Onde você mais mata",
                f"{q} de {len(kills)} kills foram a partir da zona {_zona_txt(c, r)} (e {mz} morte(s) ali). "
                + ("É sua posição forte: volte a ela quando o round permitir." if q > mz else
                   "Mas você morre ali tanto quanto mata: varie o momento em que passa por esse lugar."), 4, (cx, cy, f"kills · {q}"))
    # 8) onde comecar o round: sobrevivencia e vitoria por zona
    minx, miny, cw, ch = bounds
    por = {}
    for p in f["inicio"]:
        z = por.setdefault(zona(p["x"], p["y"], minx, miny, cw, ch), {"n": 0, "viveu": 0, "ganhou": 0})
        z["n"] += 1
        z["viveu"] += not p["morreu"]
        z["ganhou"] += p["venceu"]
    boas = [(z, v) for z, v in por.items() if v["n"] >= MIN_ZONA]
    if len(boas) >= 2:
        boas.sort(key=lambda zv: (zv[1]["viveu"] / zv[1]["n"], zv[1]["ganhou"] / zv[1]["n"]))
        (zr, vr), (zb, vb) = boas[0], boas[-1]
        pr, pb = 100 * vr["viveu"] / vr["n"], 100 * vb["viveu"] / vb["n"]
        if pb - pr >= 25:
            add("comeco", "Onde começar o round faz diferença",
                f"Começando em {_zona_txt(*zb)} você sobreviveu {pb:.0f}% dos {vb['n']} rounds (ganhou {100 * vb['ganhou'] // vb['n']}%); "
                f"em {_zona_txt(*zr)} só {pr:.0f}% de {vr['n']} (ganhou {100 * vr['ganhou'] // vr['n']}%). "
                "Prefira a primeira posição e use a segunda só com utilitário ou apoio.", 1,
                (None, None, None))
    # 9) rounds perdidos que a posicao poderia ter salvo
    evit = [m for m in f["rounds_ruins"] if m["t"] <= 30 and (not m["trocada"])]
    if len(evit) >= 3:
        add("evitaveis", "Rounds perdidos depois de uma morte cedo e sem troca",
            f"{len(evit)} dos {rounds - f['vit']} rounds perdidos começaram com você morrendo nos primeiros 30 s sem ser trocado. "
            "São os rounds em que uma posição mais segura ou um companheiro por perto mudaria o resultado.", 2)
    add("resumo", "Resumo do lado", f"{rounds} rounds de {rot}, {f['vit']} vitórias ({taxa:.0f}%), {n} mortes e {len(kills)} kills.", 9)
    out.sort(key=lambda a: a["prio"])
    return out
