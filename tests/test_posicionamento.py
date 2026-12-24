import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import posicionamento as pos  # noqa: E402

BOUNDS = (0, 0, 1000, 1000)          # grade 8 x 8 de 1000 unidades por zona


def round_(n, lado=2, venceu=False, morte=None, kills=(), inicio=(500, 500), aliado=None):
    """Um round seu (eu = 0). morte = (t, vx, vy, ax, ay, arma). Aliado 1 do seu time em 'aliado'."""
    times = {"0": lado, "1": lado, "2": 5 - lado}
    quadros = []
    for t in (10, 20, 30):
        lin = [[0, inicio[0], inicio[1], 0, 100], [2, 6000, 6000, 0, 100]]
        if aliado:
            lin.append([1, aliado[0], aliado[1], 0, 100])
        quadros.append([float(t), lin])
    ev = []
    if morte:
        t, vx, vy, ax, ay, arma = morte
        ev.append({"t": t, "k": "kill", "a": 2, "v": 0, "arma": arma, "vx": vx, "vy": vy, "ax": ax, "ay": ay})
    for t, ax, ay in kills:
        ev.append({"t": t, "k": "kill", "a": 0, "v": 2, "arma": "ak47", "ax": ax, "ay": ay, "vx": ax + 500, "vy": ay})
    return {"n": n, "dur": 60, "venc": lado if venceu else 5 - lado, "times": times, "f": quadros, "ev": ev}


class TestPosicionamento(unittest.TestCase):
    def test_achados_principais(self):
        # 8 rounds de T: 5 mortes cedo, longe (60 m = ~2360 u), todas na zona C3 e vindas de G6, sem aliado por perto
        rounds = [round_(i, morte=(12, 2500, 2500, 6500, 5500, "awp"), inicio=(2500, 2500)) for i in range(5)]
        rounds += [round_(10 + i, venceu=True, inicio=(5500, 1500), kills=[(20, 5500, 1500)]) for i in range(3)]
        dados = {"eu": 0, "_id": 1, "rounds": rounds}
        fatos = pos.coletar([dados], "ambos")
        self.assertEqual(fatos["T"]["rounds"], 8)
        self.assertEqual(len(fatos["T"]["mortes"]), 5)
        ach = {a["tipo"]: a for a in pos.achados(fatos, BOUNDS, "T")}
        for tipo in ("viciada", "origem", "longe", "sniper", "cedo", "comeco"):
            self.assertIn(tipo, ach, tipo)
        self.assertIn("C3", ach["viciada"]["texto"])
        self.assertIn("G6", ach["origem"]["texto"])
        self.assertEqual(fatos["CT"]["rounds"], 0)

    def test_filtro_de_lado_e_poucos_dados(self):
        dados = {"eu": 0, "_id": 1, "rounds": [round_(1, lado=3, morte=(40, 1500, 1500, 1800, 1500, "ak47")), round_(2, lado=2)]}
        so_ct = pos.coletar([dados], "CT")
        self.assertEqual(so_ct["CT"]["rounds"], 1)
        self.assertEqual(so_ct["T"]["rounds"], 0)
        self.assertEqual(pos.achados(so_ct, BOUNDS, "CT")[0]["tipo"], "poucos")

    def test_isolado_e_troca(self):
        rs = [round_(i, morte=(30, 1500, 1500, 2000, 1500, "ak47"), aliado=(7000, 7000)) for i in range(4)]
        fatos = pos.coletar([{"eu": 0, "_id": 1, "rounds": rs}], "ambos")
        self.assertTrue(all(m["aliado_m"] > 30 for m in fatos["T"]["mortes"]))
        tipos = {a["tipo"] for a in pos.achados(fatos, BOUNDS, "T")}
        self.assertIn("isolado", tipos)

    def test_regiao(self):
        self.assertEqual(pos.nome_zona(2, 2), "C3")
        self.assertIn("centro", pos.regiao(3, 3))
        self.assertEqual(pos.regiao(7, 7), "norte-leste do mapa")
