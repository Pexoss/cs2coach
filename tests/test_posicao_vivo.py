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
