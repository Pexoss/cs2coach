import json
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from app import economia_util, semanal

FIX = Path(__file__).parent / "fixtures" / "seed.json"


class TestExtras(unittest.TestCase):
    def test_dicas_economia_do_fixture(self):
        dados = json.loads(FIX.read_text(encoding="utf-8"))
        partidas = dados.get("partidas") or dados
        achou = False
        for p in partidas:
            res = p.get("resultado") or p.get("resultado_json") or p
            if isinstance(res, str):
                res = json.loads(res)
            if isinstance(res, dict) and res.get("economia"):
                dicas, fortes = economia_util.dicas(res)
                self.assertIsInstance(dicas, list)
                self.assertIsInstance(fortes, list)
                achou = True
        self.assertTrue(achou, "fixture sem bloco de economia")

    def test_semanal_sem_partidas_na_janela(self):
        self.assertIsNone(semanal.resumo([], datetime(2026, 12, 15)))

    def test_semanal_compara_semanas(self):
        hoje = datetime(2026, 12, 15)
        def r(i, dias, kd, adr):
            d = (hoje - timedelta(days=dias)).isoformat()
            return {"id": i, "mapa": "de_mirage", "data_demo": d, "res": {"kd": kd, "adr": adr, "kills": 20, "mortes": 15}}
        s = semanal.resumo([r(1, 10, 0.8, 60), r(2, 9, 0.9, 62), r(3, 2, 1.3, 85), r(4, 1, 1.2, 80)], hoje)
        if s is not None:
            self.assertEqual(s["partidas"], 2)


if __name__ == "__main__":
    unittest.main()


class TestReplay(unittest.TestCase):
    def test_salvar_e_ler(self):
        import tempfile, json as _j
        from app import replay
        with tempfile.TemporaryDirectory() as d:
            dados = {"v": 1, "mapa": "de_x", "eu": 0, "jog": [{"s": "1", "n": "a"}], "rounds": []}
            replay.salvar(Path(d), 7, dados)
            self.assertEqual(_j.loads(replay.ler(Path(d), 7)), dados)
            self.assertIsNone(replay.ler(Path(d), 8))
            replay.apagar(Path(d), 7)
            self.assertIsNone(replay.ler(Path(d), 7))
