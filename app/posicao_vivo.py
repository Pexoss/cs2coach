"""Posicao ao vivo: cruza onde voce esta (GSI) com a grade de zonas do mapa e com o seu historico (replays).

Tudo aqui e funcao pura (sem rede, sem banco): o Hub entrega os replays e o radar, o painel ao vivo usa o resultado."""
from __future__ import annotations

import posicionamento as pos

N = pos.N
CEDO_S = pos.CEDO_S
MIN_MORTES_RISCO = 3      # zona so e "de risco" com pelo menos isso de mortes
MIN_KILLS_FORTE = 3
MIN_INICIO = 3            # rounds comecando na mesma zona para comparar vitorias


def limites(rad: dict | None, replays: list):
    """(minx, miny, cw, ch) da grade NxN. Usa o radar do jogo se houver; senao a area por onde voce andou nos replays."""
    if rad and all(k in rad for k in ("pos_x", "pos_y", "scale")):
        try:
            vao = 1024.0 * float(rad["scale"])
            return (float(rad["pos_x"]), float(rad["pos_y"]) - vao, vao / N, vao / N)
        except (TypeError, ValueError):
            pass
    xs, ys = [], []
    for d in replays:
        eu = d.get("eu", -1)
        for rd in d.get("rounds", []):
            for _t, lin in rd.get("f", []):
                for i, x, y, _yaw, hp in lin:
                    if i == eu and hp > 0:
                        xs.append(x)
                        ys.append(y)
    if len(xs) < 30:
        return None
    minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
    return (minx, miny, max(maxx - minx, 1) / N, max(maxy - miny, 1) / N)


def _nome(x, y, b):
    return pos.nome_zona(*pos.zona(x, y, b[0], b[1], b[2], b[3]))


def nome_da_zona(x, y, b):
    return _nome(x, y, b)


def zonas_dos_sites(locais: dict, b) -> dict:
    """{'C3': 'A', ...}: em que zona da grade cai cada bombsite."""
    return {_nome(d["x"], d["y"], b): letra for letra, d in (locais or {}).items()}


def na_grade(x, y, b):
    """Posicao do jogo como fracao (0..1) da grade, com y de baixo para cima."""
    f = lambda v: max(0.0, min(1.0, v))  # noqa: E731
    return [round(f((x - b[0]) / (b[2] * N)), 4), round(f((y - b[1]) / (b[3] * N)), 4)]


def sites_na_grade(locais: dict, b) -> dict:
    return {letra: na_grade(d["x"], d["y"], b) for letra, d in (locais or {}).items()}


def bases_na_grade(bases: dict, b) -> dict:
    """{'T': [fx, fy, raio_na_grade]}: onde cada time nasce, em fracao da grade."""
    return {lado: na_grade(d["x"], d["y"], b) + [round(min(0.5, d["r"] / (b[2] * N)), 4)] for lado, d in (bases or {}).items()}


def perfil(replays: list, b):
    """{'T': {'zonas': {nome: {m, c, k}}, 'inicios': {nome: {n, v}}, 'partidas': n}, 'CT': ...}"""
    fatos = pos.coletar(replays, "ambos")
    out = {}
    for lado in ("T", "CT"):
        f = fatos[lado]
        zonas, inicios = {}, {}
        for m in f["mortes"]:
            d = zonas.setdefault(_nome(m["x"], m["y"], b), {"m": 0, "c": 0, "k": 0})
            d["m"] += 1
            if m.get("t") is not None and m["t"] <= CEDO_S:
                d["c"] += 1
        for k in f["kills"]:
            d = zonas.setdefault(_nome(k["x"], k["y"], b), {"m": 0, "c": 0, "k": 0})
            d["k"] += 1
        for i in f["inicio"]:
            d = inicios.setdefault(_nome(i["x"], i["y"], b), {"n": 0, "v": 0})
            d["n"] += 1
            d["v"] += 1 if i["venceu"] else 0
        out[lado] = {"zonas": zonas, "inicios": inicios, "partidas": len({m["partida"] for m in f["mortes"]}), "rounds": f["rounds"]}
    return out


def classificar(zonas: dict) -> dict:
    """{nome: 'risco' | 'forte'} so para as zonas que se destacam."""
    out = {}
    for nome, d in zonas.items():
        if d["m"] >= MIN_MORTES_RISCO and d["m"] > 1.5 * d["k"]:
            out[nome] = "risco"
        elif d["k"] >= MIN_KILLS_FORTE and d["k"] > 2 * d["m"]:
            out[nome] = "forte"
    return out


def aviso_de_zona(lado_perfil: dict | None, nome: str, t_round: float | None, site: str | None = None):
    """(severidade, texto) ao entrar numa zona, ou None."""
    if not lado_perfil:
        return None
    d = lado_perfil["zonas"].get(nome)
    if not d:
        return None
    reg = pos.regiao(*_idx(nome)) + (f", onde fica o Bomb {site}" if site else "")
    if t_round is not None and t_round <= CEDO_S and d["c"] >= 2:
        return ("aviso", f"Zona {nome} ({reg}): {d['c']} das suas mortes aqui foram nos primeiros {CEDO_S:.0f}s do round. "
                         "Não seja o primeiro a se expor: espere o utilitário ou o time.")
    cls = classificar({nome: d}).get(nome)
    if cls == "risco":
        return ("ruim", f"Zona {nome} ({reg}): você morreu {d['m']}x aqui e matou {d['k']}x nas últimas partidas. "
                        "Segure um ângulo com apoio em vez de fazer peek sozinho.")
    if cls == "forte":
        return ("bom", f"Zona {nome} ({reg}): aqui você matou {d['k']}x e morreu {d['m']}x. Ponto forte, vale repetir.")
    return None


def _idx(nome):
    return "ABCDEFGH".index(nome[0]), int(nome[1:]) - 1


def painel(perfil_lado: dict | None, atual: str | None, mortes: dict, kills: dict, sites: dict | None = None):
    """Dados do bloco 'Posicao' do painel ao vivo."""
    zonas = (perfil_lado or {}).get("zonas") or {}
    cls = classificar(zonas)
    def item(n):
        d = zonas[n]
        return {"zona": n, "regiao": pos.regiao(*_idx(n)), "m": d["m"], "k": d["k"], "c": d["c"]}
    risco = sorted((n for n, t in cls.items() if t == "risco"), key=lambda n: -zonas[n]["m"])[:4]
    fortes = sorted((n for n, t in cls.items() if t == "forte"), key=lambda n: -zonas[n]["k"])[:3]
    inicios = [{"zona": n, "n": d["n"], "pct": round(100.0 * d["v"] / d["n"]), "regiao": pos.regiao(*_idx(n))}
               for n, d in (perfil_lado or {}).get("inicios", {}).items() if d["n"] >= MIN_INICIO]
    inicios.sort(key=lambda i: -i["pct"])
    return {"zona": atual, "regiao": pos.regiao(*_idx(atual)) if atual else None, "classes": cls,
            "risco": [item(n) for n in risco], "fortes": [item(n) for n in fortes],
            "inicios": inicios[:3], "partidas": (perfil_lado or {}).get("partidas", 0),
            "mortes": mortes, "kills": kills, "sites": sites or {},
            "no_site": (sites or {}).get(atual) if atual else None}
