"""Onde ficam o Bomb A e o Bomb B de cada mapa, aprendido dos replays (onde a bomba foi plantada).

O replay novo traz a letra do site (a demo diz 'BombsiteA'/'BombsiteB' no local do jogador). Replays antigos so
trazem o numero interno do site; a letra dele e aprendida dos replays novos do mesmo mapa."""
from __future__ import annotations

_CACHE = {}


def _frame_antes(frames, t):
    ult = None
    for tt, lin in frames:
        if tt > t:
            break
        ult = lin
    return ult


def _mediana(v):
    v = sorted(v)
    return v[len(v) // 2]


def locais(replays: list):
    """{'A': {'x', 'y', 'n'}, 'B': ...} (so as letras encontradas)."""
    letra_do_id = {}
    for d in replays:
        for rd in d.get("rounds", []):
            for e in rd.get("ev", []):
                if e.get("k") == "plant" and e.get("pl") in ("A", "B") and e.get("site"):
                    letra_do_id[e["site"]] = e["pl"]
    pts = {"A": [], "B": []}
    for d in replays:
        for rd in d.get("rounds", []):
            for e in rd.get("ev", []):
                if e.get("k") != "plant":
                    continue
                letra = e.get("pl") if e.get("pl") in ("A", "B") else letra_do_id.get(e.get("site"))
                if letra not in pts:
                    continue
                x, y = e.get("x"), e.get("y")
                if x is None or y is None:
                    lin = _frame_antes(rd.get("f", []), e.get("t", 0))
                    meu = next(((px, py) for i, px, py, _yaw, hp in (lin or []) if i == e.get("i")), None)
                    if not meu:
                        continue
                    x, y = meu
                pts[letra].append((x, y))
    return {k: {"x": _mediana([p[0] for p in v]), "y": _mediana([p[1] for p in v]), "n": len(v)} for k, v in pts.items() if v}


def bases(replays: list):
    """{'T': {x, y, r, n}, 'CT': ...}: onde cada time nasce (quadro do inicio de cada round; r = raio da area em unidades do jogo)."""
    pts = {"T": [], "CT": []}
    for d in replays:
        for rd in d.get("rounds", []):
            f = rd.get("f") or []
            if not f or f[0][0] > 3.0:
                continue
            times = rd.get("times") or {}
            for i, x, y, _yaw, hp in f[0][1]:
                tm = times.get(str(i), times.get(i))
                lado = {2: "T", 3: "CT"}.get(tm)
                if lado and hp > 0:
                    pts[lado].append((x, y))
    out = {}
    for lado, v in pts.items():
        if len(v) < 5:
            continue
        mx, my = _mediana([p[0] for p in v]), _mediana([p[1] for p in v])
        dist = sorted(((x - mx) ** 2 + (y - my) ** 2) ** 0.5 for x, y in v)
        r = max(300.0, min(1500.0, dist[int(len(dist) * 0.8)]))
        out[lado] = {"x": mx, "y": my, "r": r, "n": len(v)}
    return out


def do_mapa(mapa, replays: list):
    """Como locais(), com cache por (mapa, quantidade de replays)."""
    chave = (mapa, tuple(sorted(d.get("_id", 0) for d in replays)))
    if chave not in _CACHE:
        if len(_CACHE) > 40:
            _CACHE.clear()
        _CACHE[chave] = locais(replays)
    return _CACHE[chave]
