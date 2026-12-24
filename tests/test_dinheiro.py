import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import economia_util as eu


def rd(n, **k):
    b = {"round": n, "lado": "CT", "saldo_inicial": 5000, "gasto": 4000, "saldo_final": 1000, "equip": 4500, "tipo": "cheia",
         "time_media": 4500, "mates_eco": 0, "mates_cheia": 4, "resultado": "D", "arma": "M4A1-S", "util_total": 0,
         "colete": 0, "capacete": False, "defuser": False, "inim_media": 700, "inim_eco": 5, "inim_cheia": 0,
         "morreu_em": 15.0, "kills": 0}
    b.update(k)
    return b


class TestDinheiro(unittest.TestCase):
    def test_ideias_e_ganhaveis(self):
        eco = {"rounds": [rd(1), rd(2), rd(3, resultado="V", util_total=4, colete=100, capacete=True, defuser=True)], "resumo": {}}
        r = eu.analise_dinheiro(eco)
        titulos = " ".join(i["titulo"] for i in r["ideias"])
        self.assertIn("granada", titulos)
        self.assertIn("Colete", titulos)
        self.assertIn("kit", titulos)
        self.assertEqual([g["round"] for g in r["ganhaveis"]], [1, 2])
        self.assertEqual(r["contra"]["cheia_vs_eco"]["vitorias"], 1)

    def test_dados_antigos(self):
        eco = {"rounds": [{"round": 1, "tipo": "cheia", "resultado": "D"}], "resumo": {}}
        r = eu.analise_dinheiro(eco)
        self.assertFalse(r["tem_dados"])
        self.assertIsNone(eu.analise_dinheiro(None))

    def test_dicas(self):
        eco = {"rounds": [rd(i) for i in range(1, 5)],
               "resumo": {"cheia_sozinho": [], "fora_do_time": [], "dinheiro_parado": [], "eco": {"rounds": 0, "pct_vitoria": None},
                          "cheia": {"rounds": 4, "vitorias": 0, "pct_vitoria": 0}}}
        d, _ = eu.dicas({"economia": eco})
        self.assertTrue(any("granadas" in x["titulo"] for x in d))


if __name__ == "__main__":
    unittest.main()
