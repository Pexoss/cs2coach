"""Replay 2D de uma partida (so partidas ja jogadas): posicao de todos os jogadores a cada 0,5 s, kills, bomba e granadas.

Gerado junto com a analise da demo e guardado em <dados>/replays/<id da partida>.json.gz (so no seu computador).
"""
from __future__ import annotations

import gzip
import json
from pathlib import Path

TICKRATE = 64
PASSO = 32                  # um quadro a cada 0,5 s
PROPS = ["X", "Y", "yaw", "health", "team_num"]
GRANADAS = (("hegrenade_detonate", "he"), ("smokegrenade_detonate", "smoke"), ("inferno_startburn", "molotov"),
            ("flashbang_detonate", "flash"))


def _sid(v):
    try:
        return str(int(v))
    except (TypeError, ValueError):
        return ""


def _evento(parser, nome):
    try:
        return parser.parse_event(nome)
    except Exception:
        return None


def gerar(demo, sid_eu: str) -> dict | None:
    """Monta o replay a partir de um objeto Demo (analisar_demo.Demo). None se a demo nao trouxe posicoes."""
    if not demo.rounds:
        return None
    ticks = []
    for rn, t0, t1 in demo.rounds:
        ticks += list(range(int(t0), int(t1) + 1, PASSO))
        if (int(t1) - int(t0)) % PASSO:
            ticks.append(int(t1))
    df = demo.parser.parse_ticks(PROPS, ticks=sorted(set(ticks)))
    if df is None or not len(df):
        return None
    df = df.copy()
    df["steamid"] = df["steamid"].map(_sid)
    nomes = {}
    idx = {}
    for r in demo.jogadores.itertuples():
        idx[r.steamid] = len(idx)
        nomes[r.steamid] = r.name
    por_tick = {t: g for t, g in df.groupby("tick")}

    def pos(sid):
        return idx.get(sid, -1)

    ev_all = {}
    for nome, tipo in GRANADAS:
        e = _evento(demo.parser, nome)
        if e is not None and len(e):
            ev_all[tipo] = e
    bombas = {}
    for nome, tipo in (("bomb_planted", "plant"), ("bomb_defused", "defuse"), ("bomb_exploded", "boom")):
        e = _evento(demo.parser, nome)
        if e is not None and len(e):
            bombas[tipo] = e

    # onde cada plant aconteceu: o jogo diz o local do jogador ("BombsiteA"/"BombsiteB"), o que da a letra do site
    plantas = {}
    if "plant" in bombas:
        try:
            ticks_p = sorted({int(t) for t in bombas["plant"]["tick"]})
            dfp = demo.parser.parse_ticks(["X", "Y", "last_place_name"], ticks=ticks_p)
            for r in dfp.itertuples():
                plantas[(int(r.tick), _sid(r.steamid))] = (str(r.last_place_name or ""), _num(r.X), _num(r.Y))
        except Exception:
            plantas = {}

    rounds = []
    for rn, t0, t1 in demo.rounds:
        t0, t1 = int(t0), int(t1)
        quadros, times = [], {}
        for t in sorted(k for k in por_tick if t0 <= k <= t1):
            g = por_tick[t]
            lin = []
            for r in g.itertuples():
                i = pos(r.steamid)
                if i < 0 or r.X != r.X or r.Y != r.Y:
                    continue
                times[i] = int(r.team_num)
                lin.append([i, int(r.X), int(r.Y), int(r.yaw) if r.yaw == r.yaw else 0, int(r.health)])
            quadros.append([round((t - t0) / TICKRATE, 1), lin])
        evs = []
        mort = demo.death[demo.death["rnd"] == rn] if "rnd" in demo.death.columns else demo.death.iloc[0:0]
        for r in mort.itertuples():
            a, v = pos(_sid(getattr(r, "attacker_steamid", None))), pos(_sid(getattr(r, "user_steamid", None)))
            evs.append({"t": round((int(r.tick) - t0) / TICKRATE, 1), "k": "kill", "a": a, "v": v,
                        "arma": str(getattr(r, "weapon", "") or ""), "hs": int(bool(getattr(r, "headshot", False))),
                        "ax": _num(getattr(r, "attacker_X", None)), "ay": _num(getattr(r, "attacker_Y", None)),
                        "vx": _num(getattr(r, "user_X", None)), "vy": _num(getattr(r, "user_Y", None))})
        for tipo, e in ev_all.items():
            for r in e[(e["tick"] >= t0) & (e["tick"] <= t1)].itertuples():
                evs.append({"t": round((int(r.tick) - t0) / TICKRATE, 1), "k": tipo, "i": pos(_sid(r.user_steamid)),
                            "x": _num(r.x), "y": _num(r.y)})
        for tipo, e in bombas.items():
            for r in e[(e["tick"] >= t0) & (e["tick"] <= t1)].itertuples():
                ev = {"t": round((int(r.tick) - t0) / TICKRATE, 1), "k": tipo, "i": pos(_sid(getattr(r, "user_steamid", None))),
                      "site": str(getattr(r, "site", "") or "")}
                if tipo == "plant":
                    local, px, py = plantas.get((int(r.tick), _sid(getattr(r, "user_steamid", None))), ("", None, None))
                    if local in ("BombsiteA", "BombsiteB"):
                        ev["pl"] = local[-1]
                    if px is not None and py is not None:
                        ev["x"], ev["y"] = px, py
                evs.append(ev)
        evs.sort(key=lambda x: x["t"])
        rounds.append({"n": rn, "dur": round((t1 - t0) / TICKRATE, 1), "venc": demo.vencedores.get(rn),
                       "times": {str(i): t for i, t in times.items()}, "f": quadros, "ev": evs})
    return {"v": 1, "mapa": demo.mapa, "eu": pos(sid_eu), "jog": [{"s": s, "n": nomes[s]} for s in idx], "rounds": rounds}


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f else int(f)


def caminho(pasta: Path, pid) -> Path:
    return Path(pasta) / "replays" / f"{int(pid)}.json.gz"


def salvar(pasta: Path, pid, dados: dict):
    c = caminho(pasta, pid)
    c.parent.mkdir(parents=True, exist_ok=True)
    tmp = c.with_suffix(".tmp")
    tmp.write_bytes(gzip.compress(json.dumps(dados, separators=(",", ":")).encode("utf-8"), 6))
    tmp.replace(c)


def ler(pasta: Path, pid) -> bytes | None:
    """JSON (texto) ja pronto para mandar ao navegador, ou None."""
    c = caminho(pasta, pid)
    try:
        return gzip.decompress(c.read_bytes())
    except (OSError, EOFError):
        return None


def apagar(pasta: Path, pid):
    try:
        caminho(pasta, pid).unlink()
    except OSError:
        pass
