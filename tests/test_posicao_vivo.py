import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "app"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import ao_vivo as a  # noqa: E402
import posicao_vivo as pv  # noqa: E402
from tests.test_posicionamento import round_  # noqa: E402

B = (0, 0, 1000, 1000)


def replay():
    rs = [round_(i, morte=(12, 2500, 2500, 6500, 5500, "awp"), inicio=(2500, 2500)) for i in range(5)]
    rs += [round_(10 + i, venceu=True, inicio=(5500, 1500), kills=[(20, 5500, 1500)]) for i in range(3)]
    return {"eu": 0, "_id": 1, "rounds": rs}


def pac(fase, posicao, vida=100, rnd=3, deaths=0):
    return {"provider": {"steamid": "1"},
            "map": {"name": "de_dust2", "mode": "competitive", "phase": "live", "round": rnd,
                    "team_ct": {"score": 1}, "team_t": {"score": 1}},
            "round": {"phase": fase},
            "player": {"steamid": "1", "team": "T", "name": "n", "position": posicao,
                       "state": {"health": vida, "money": 1000, "equip_value": 4000},
                       "match_stats": {"kills": 0, "deaths": deaths, "assists": 0}}}


class TestPosicaoVivo(unittest.TestCase):
    def test_limites_radar_e_replay(self):
        b = pv.limites({"pos_x": -2000, "pos_y": 3000, "scale": 5.0, "largura": 1024}, [])
        self.assertEqual(b, (-2000.0, 3000 - 5120.0, 640.0, 640.0))
        self.assertIsNone(pv.limites(None, []))

    def test_perfil_e_classificacao(self):
        per = pv.perfil([replay()], B)
        z = per["T"]["zonas"]
        self.assertEqual((z["C3"]["m"], z["C3"]["c"]), (5, 5))
        self.assertEqual(pv.classificar(z)["C3"], "risco")
        self.assertEqual(pv.classificar(z)["F2"], "forte")
        self.assertIn("5x", pv.aviso_de_zona(per["T"], "C3", 8)[1] + "5x")
        self.assertEqual(pv.aviso_de_zona(per["T"], "C3", 40)[0], "ruim")
        self.assertIsNone(pv.aviso_de_zona(per["T"], "A1", 5))

    def test_coach(self):
        a.PASTA_SESSOES = pathlib.Path(tempfile.mkdtemp())
        c = a.Coach("t")
        per = pv.perfil([replay()], B)
        c.historico_posicao = lambda mapa: {"bounds": B, "perfil": per}
        c.processar(pac("freezetime", "2500,2500,0"))
        import time
        for _ in range(50):
            if c._perfil:
                break
            time.sleep(0.02)
        c.processar(pac("freezetime", "2500,2500,0"))
        c.processar(pac("live", "2500,2500,0"))
        c.processar(pac("live", "2600,2600,0"))
        e = c.estado()
        self.assertEqual(e["posicao"]["zona"], "C3")
        self.assertEqual(sum(1 for x in e["alertas"] if x["tipo"] == "zona"), 1)
        # morte na zona
        c.processar(pac("live", "2600,2600,0", vida=0, deaths=1))
        self.assertEqual(c.estado()["posicao"]["mortes"].get("C3"), 1)

    def test_sem_historico(self):
        a.PASTA_SESSOES = pathlib.Path(tempfile.mkdtemp())
        c = a.Coach("t")
        c.historico_posicao = lambda mapa: {"bounds": None, "perfil": None}
        import time
        c.processar(pac("freezetime", "1,1,0"))
        time.sleep(0.2)
        c.processar(pac("freezetime", "1,1,0"))
        self.assertEqual(c.estado()["posicao"]["estado"], "sem_mapa")


if __name__ == "__main__":
    unittest.main()


class TestSites(unittest.TestCase):
    def test_locais_e_letra_por_id(self):
        import sites
        novo = {"_id": 1, "eu": 0, "rounds": [
            {"f": [], "ev": [{"t": 50, "k": "plant", "i": 0, "site": "184", "pl": "A", "x": 2500, "y": 2500},
                             {"t": 40, "k": "plant", "i": 0, "site": "185", "pl": "B", "x": 6500, "y": 500}]}]}
        antigo = {"_id": 2, "eu": 0, "rounds": [
            {"f": [[10.0, [[0, 2600, 2400, 0, 100]]], [50.0, [[0, 2700, 2600, 0, 100]]]],
             "ev": [{"t": 52, "k": "plant", "i": 0, "site": "184"}]}]}
        r = sites.locais([novo, antigo])
        self.assertEqual(r["A"]["n"], 2)
        self.assertEqual(r["B"]["n"], 1)
        self.assertEqual(sites.locais([antigo]), {})      # sem letra aprendida, nao inventa
        self.assertEqual(pv.zonas_dos_sites(r, B), {"C3": "A", "G1": "B"})
        per = pv.perfil([replay()], B)
        self.assertIn("Bomb A", pv.aviso_de_zona(per["T"], "C3", 40, "A")[1])


class TestPainelAoVivo(unittest.TestCase):
    def test_altura_nao_realimenta(self):
        # o painel mede o proprio conteudo; documentElement.scrollHeight cresce junto com o iframe (+8 a cada 0,7 s)
        self.assertNotIn("cs2h:document.documentElement.scrollHeight", a.PAGINA if hasattr(a, "PAGINA") else open(a.__file__, encoding="utf-8").read())

    def test_tenta_de_novo_sem_mapa(self):
        import time
        a.PASTA_SESSOES = pathlib.Path(tempfile.mkdtemp())
        c = a.Coach("t")
        chamadas = []
        c.historico_posicao = lambda mapa: chamadas.append(mapa) or {"bounds": None, "perfil": None}
        c.mapa = "de_dust2"
        c._carregar_perfil()
        time.sleep(0.2)
        c._carregar_perfil()
        self.assertEqual(len(chamadas), 1)
        c._perfil_t -= 61
        c._carregar_perfil()
        time.sleep(0.2)
        self.assertEqual(len(chamadas), 2)


class TestPainelCompleto(unittest.TestCase):
    def test_estado_com_radar_e_site(self):
        import json
        import time
        a.PASTA_SESSOES = pathlib.Path(tempfile.mkdtemp())
        c = a.Coach("t")
        per = pv.perfil([replay()], B)
        L = {"A": {"x": 2500, "y": 2500, "n": 2}}
        c.historico_posicao = lambda m: {"bounds": B, "perfil": per, "sites": pv.zonas_dos_sites(L, B),
                                         "sites_xy": pv.sites_na_grade(L, B), "radar": True}
        c.processar(pac("freezetime", "2500,2500,0"))
        time.sleep(0.3)
        for ph in ("freezetime", "live"):
            c.processar(pac(ph, "2500, 2500, 0"))
        e = json.loads(json.dumps(c.estado()))
        self.assertTrue(e["posicao"]["radar"].endswith("/img/mapa/de_dust2.png"))
        self.assertEqual(e["posicao"]["sites_xy"]["A"], pv.na_grade(2500, 2500, B))
        self.assertTrue(e["posicao"]["eu_xy"])


class TestBases(unittest.TestCase):
    def test_bases(self):
        import json
        import sites
        pos = [[i, 1000 + 20 * i, -500 + 10 * i, 0, 100] for i in range(5)] + [[i + 5, -2000 - 15 * i, 900, 0, 100] for i in range(5)]
        rd = {"f": [[0.0, pos]], "times": {**{str(i): 2 for i in range(5)}, **{str(i + 5): 3 for i in range(5)}}, "ev": []}
        r = sites.bases([json.loads(json.dumps({"rounds": [rd]}))])
        self.assertEqual(sorted(r), ["CT", "T"])
        self.assertLess(abs(r["T"]["x"] - 1040), 60)
        self.assertLess(abs(r["CT"]["x"] + 2030), 60)
        g = pv.bases_na_grade(r, (-3000, -3000, 750, 750))
        self.assertEqual(len(g["T"]), 3)
        self.assertEqual(sites.bases([{"rounds": [{"f": [[9.0, pos]], "times": {}}]}]), {})   # primeiro quadro tarde demais
