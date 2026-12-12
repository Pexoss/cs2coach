import contextlib
import io
import pathlib
import random
import tempfile
import unittest

import ao_vivo as a


def pacote(mapa="de_dust2", rnd=1, fase="live", vida=100, rfase="live", gameover=False):
    return {"provider": {"steamid": "1"},
            "map": {"name": mapa, "mode": "competitive", "phase": "gameover" if gameover else fase, "round": rnd,
                    "team_ct": {"score": 0}, "team_t": {"score": 0}},
            "round": {"phase": rfase},
            "player": {"steamid": "1", "team": "CT", "name": "n", "state": {"health": vida},
                       "match_stats": {"kills": 0, "deaths": 0, "assists": 0}}}


def aleatorio(r):
    p = {}
    if r.random() < .9:
        p["provider"] = {"steamid": r.choice(["1", "2", None]), "name": "x"}
    if r.random() < .85:
        m = {}
        for k, v in [("name", r.choice(["de_mirage", "workshop/1/aim_botz", "", "de_dust2", None, "cs_office"])),
                     ("mode", r.choice(["competitive", "casual", "deathmatch", "scrimcomp2v2", None, "", "weird", 5])),
                     ("phase", r.choice(["warmup", "live", "intermission", "gameover", None])),
                     ("round", r.choice([0, 1, 5, 12, None, "x"]))]:
            if r.random() < .85:
                m[k] = v
        if r.random() < .7:
            m["team_ct"] = {"score": r.choice([0, 5, 13, None, "3"])}
            m["team_t"] = {"score": r.choice([0, 7, 12, None])}
        p["map"] = m
    if r.random() < .8:
        p["round"] = {"phase": r.choice(["freezetime", "live", "over", None]), "win_team": r.choice(["CT", "T", None])}
    if r.random() < .9:
        j = {"steamid": r.choice(["1", "2", None]), "team": r.choice(["CT", "T", None, "X"]), "name": "n"}
        if r.random() < .8:
            j["state"] = {"health": r.choice([0, 100, 50, None, "a"]), "flashed": r.choice([0, 255, None]),
                          "round_killhs": r.choice([0, 1, 2, None])}
        if r.random() < .8:
            j["match_stats"] = {"kills": r.choice([0, 1, 2, 5, None]), "deaths": r.choice([0, 1, 2, None]), "assists": r.choice([0, 1, None])}
        if r.random() < .7:
            j["weapons"] = {"weapon_0": {"name": r.choice(["weapon_ak47", "weapon_awp", None, "weapon_knife"]),
                                         "state": r.choice(["active", "holstered"]), "ammo_clip": r.choice([30, 29, 28, 0, None, "x"])}}
        if r.random() < .5:
            j["position"] = r.choice(["1.0, 2.0, 3.0", "bad", None, "1,2"])
        p["player"] = j
    return p


class TestAoVivo(unittest.TestCase):
    def setUp(self):
        a.PASTA_SESSOES = pathlib.Path(tempfile.mkdtemp())

    def test_pacotes_aleatorios_nao_quebram(self):
        for semente in (7, 11, 23):
            r = random.Random(semente)
            c = a.Coach("t")
            with contextlib.redirect_stdout(io.StringIO()):
                for _ in range(4000):
                    c.processar(aleatorio(r))        # qualquer excecao reprova o teste

    def test_avisos_somem_na_partida_nova_mas_descanso_fica(self):
        c = a.Coach("t")
        with contextlib.redirect_stdout(io.StringIO()):
            for rnd in (1, 2, 3):
                c.processar(pacote(rnd=rnd))
                c.processar(pacote(rnd=rnd, vida=0))
                c.processar(pacote(rnd=rnd, rfase="over", vida=0))
            c.alerta("pausa", "descanse", "aviso", 0)
            antes = {x["tipo"] for x in c.alertas}
            self.assertTrue({"cedo", "pausa"} <= antes)
            c.processar(pacote(gameover=True, rnd=15))
            c.processar(pacote(rnd=0, fase="warmup", rfase="freezetime"))
        self.assertEqual({x["tipo"] for x in c.alertas}, {"pausa"})

    def test_mapa_novo_tambem_limpa(self):
        c = a.Coach("t")
        with contextlib.redirect_stdout(io.StringIO()):
            for rnd in (1, 2, 3):
                c.processar(pacote(rnd=rnd))
                c.processar(pacote(rnd=rnd, vida=0))
                c.processar(pacote(rnd=rnd, rfase="over", vida=0))
            self.assertTrue(any(x["tipo"] == "cedo" for x in c.alertas))
            c.processar(pacote(mapa="de_mirage", rnd=1))
        self.assertFalse(any(x["tipo"] in ("cedo", "sem_atirar") for x in c.alertas))


if __name__ == "__main__":
    unittest.main()
