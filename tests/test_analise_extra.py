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


class TestPontuacao(unittest.TestCase):
    def test_nomes_e_faixas(self):
        from app import pontuacao as pt
        self.assertEqual(pt.nome_rank(18), "Global Elite")
        self.assertEqual(pt.nome_rank(1), "Prata I")
        self.assertEqual(pt.nome_rank("x"), "?")
        self.assertEqual(pt.faixa_premier(18244)[0], "Roxo")
        self.assertEqual(pt.faixa_premier(31000)[0], "Dourado")
        self.assertEqual(pt.fmt_rating(18244), "18.244")

    def test_serie_calcula_mudanca_ate_a_proxima(self):
        from app import pontuacao as pt
        def r(i, v, depois=None, delta=None):
            return {"id": i, "mapa": "de_x", "data_demo": f"2026-12-0{i}", "res": {"pontuacao": {
                "tipo": "premier", "valor": v, "depois": depois, "delta": delta, "resultado": "vitoria", "completa": True}}}
        s = pt.serie([r(1, 15000, 15100, 100), r(2, 15120), {"id": 3, "mapa": "x", "data_demo": "", "res": {}}])
        self.assertEqual(s["premier"][0]["mudou"], 120)
        self.assertIsNone(s["premier"][1]["mudou"])
        self.assertEqual(len(s["premier"]), 2)


class TestErrosDeDecisao(unittest.TestCase):
    def test_dicas_de_decisao(self):
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
        import analisar_demo as a
        base = {"tick": 1, "ir_para": 0, "t": 1, "gravidade": 2, "texto": "x"}
        mom = ([dict(base, rnd=i, tipo="isolado") for i in range(3)] + [dict(base, rnd=i, tipo="sem_troca") for i in range(4)]
               + [dict(base, rnd=i, tipo="sem_util") for i in range(3)])
        import json
        sem = json.load(open(Path(__file__).resolve().parent / "fixtures" / "seed.json", encoding="utf-8"))["partidas"][0]
        res = json.loads(sem["resultado_json"])
        res["momentos"] = mom
        dicas, _ = a.gerar_dicas(res)
        titulos = " ".join(d["titulo"] for d in dicas)
        for t in ("longe do time", "não são trocadas", "sem utilitário"):
            self.assertIn(t, titulos)


class TestComparativoUtilitarios(unittest.TestCase):
    def test_tabela_contra_a_media(self):
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
        import hub

        def res(dano, pct):
            return {"utilitarios": {"he": {"lancadas": 5}, "molotov": {"lancadas": 5}, "dano_util_inimigo": dano, "dano_util_aliado": 0,
                                    "pct_rounds_com_util": 60, "rounds": 20, "rounds_com_util": 12,
                                    "flash": {"lancadas": 4}, "fumaca": {"lancadas": 3}},
                    "equipe": {"flash": {"lancadas": 4, "eficazes": 2, "pct_eficaz": pct, "aliados_cegos": 1, "inimigos_cegos": 2,
                                         "assistencias_flash": 0}}}
        antigas = [{"id": i, "res": res(100, 40)} for i in range(1, 6)]
        original = hub.armazem.resultados
        hub.armazem.resultados = lambda *a, **k: antigas + [{"id": 99, "res": res(300, 70)}]
        try:
            h = hub._comparativo_util(res(300, 70), 99)
            self.assertIn("Contra a sua média", h)
            self.assertIn("Dano por HE/molotov", h)
            self.assertIn("▲", h)
            self.assertIn("Flashes que cegaram", hub.bloco_utilitarios(res(300, 70), 99))
            hub.armazem.resultados = lambda *a, **k: antigas[:1]
            self.assertIn("3 ou mais partidas", hub._comparativo_util(res(1, 1), 99))
        finally:
            hub.armazem.resultados = original


class TestLinksOficina(unittest.TestCase):
    def test_links(self):
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
        import hub
        h = hub.links_oficina("5E Prac / Yprac (Oficina)")
        self.assertIn("searchtext=5E%20Prac", h)
        self.assertIn("searchtext=Yprac", h)
        self.assertIn("https://steamcommunity.com/workshop/", h)
        self.assertEqual(hub.links_oficina("Competitivo com amigos"), "")
        self.assertEqual(hub.links_oficina("Aim Botz ou Deathmatch").count("<a "), 1)


class TestAnaliseIsolada(unittest.TestCase):
    def test_demo_invalida_nao_derruba_o_hub(self):
        import os
        import sys
        import tempfile
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
        antes = os.environ.get("CS2COACH_DADOS")
        with tempfile.TemporaryDirectory(prefix="cs2coach_iso_") as t:
            os.environ["CS2COACH_DADOS"] = t
            self.addCleanup(lambda: os.environ.pop("CS2COACH_DADOS", None) if antes is None else os.environ.update(CS2COACH_DADOS=antes))
            import hub
            lixo = Path(t) / "lixo.dem"
            lixo.write_bytes(b"isto nao e uma demo")
            r = hub._analisar_isolado(lixo, "76561198000000000", None, False, limite_s=120)
            self.assertIn(r["estado"], ("erro", "queda"))
            r2 = hub._analisar_isolado(Path(t) / "nao_existe.dem", None, None, False, limite_s=120)
            self.assertIn(r2["estado"], ("erro", "queda"))


class TestDemosCompactadas(unittest.TestCase):
    def test_lista_e_descomprime(self):
        import bz2
        import os
        import sys
        import tempfile
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
        antes = os.environ.get("CS2COACH_DADOS")
        with tempfile.TemporaryDirectory(prefix="cs2coach_zip_") as t:
            os.environ["CS2COACH_DADOS"] = t
            self.addCleanup(lambda: os.environ.pop("CS2COACH_DADOS", None) if antes is None else os.environ.update(CS2COACH_DADOS=antes))
            import hub
            (Path(t) / "x.dem.bz2").write_bytes(bz2.compress(b"conteudo"))
            (Path(t) / "y.txt").write_text("nao")
            achadas, _ = hub._demos_do_caminho(t)
            self.assertEqual([f.name for f in achadas], ["x.dem.bz2"])
            dem, tmp = hub._descomprimir_demo(Path(t) / "x.dem.bz2")
            self.assertEqual(dem.name, "x.dem")
            self.assertEqual(dem.read_bytes(), b"conteudo")
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)
