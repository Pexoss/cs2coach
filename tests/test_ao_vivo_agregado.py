import json
import os
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "app"))
import ao_vivo_agregado as agr  # noqa: E402
from tests.ajuda import HubProcesso, http  # noqa: E402


def rd(n, resultado="D", **k):
    b = {"round": n, "lado": "CT", "saldo_inicial": 5000, "gasto": 4000, "saldo_final": 1000, "equip": 4500, "tipo": "cheia",
         "time_media": None, "mates_eco": 0, "mates_cheia": 0, "resultado": resultado, "arma": "ak47", "util_total": 0,
         "colete": 0, "capacete": False, "defuser": False, "inim_media": None, "morreu_em": 12.0, "kills": 0}
    b.update(k)
    return b


def sessao(i, mapa="de_mirage", kills=12, mortes=10, **extra):
    d = {"mapa": mapa, "modo": "competitivo", "modo_nome": "Competitivo", "kills": kills, "mortes": mortes, "hs_kills": 6,
         "mortes_cedo": 5, "mortes_sem_atirar": 3, "resultados_sessao": ["V"],
         "rounds": [{"round": n, "dano": 80} for n in range(1, 21)],
         "dinheiro": {"rounds": [rd(1), rd(2), rd(3, "V", util_total=4, colete=100, capacete=True, defuser=True)]},
         "posicao": {"mortes": {"C3": 4}, "kills": {}}}
    d.update(extra)
    return {"id": i, "mapa": mapa, "modo": "competitivo", "modo_nome": "Competitivo", "iniciado": f"2026-12-2{i} 20:00:00", "dados": d}


class TestAgregado(unittest.TestCase):
    def test_numeros_e_padroes(self):
        ss = [sessao(1), sessao(2), sessao(3, kills=0, mortes=0)]
        ps = agr.por_partida(ss)
        self.assertEqual(len(ps), 2)
        self.assertEqual(ps[0]["hs"], 50.0)
        self.assertEqual(ps[0]["adr"], 80.0)
        r = agr.resumo(ps)
        self.assertEqual((r["kills"], r["mortes"], r["vitorias"]), (24, 20, 2))
        c = agr.compras(ss)
        self.assertEqual(c["por_tipo"]["cheia"], {"n": 9, "v": 3})
        self.assertGreaterEqual(max(c["problemas"].values()), 2)
        z = agr.mortes_por_zona(ss)
        self.assertEqual(z["de_mirage"]["C3"], 12)
        titulos = " ".join(p["titulo"] for p in agr.padroes(ps, c, z))
        self.assertIn("Morre cedo", titulos)
        self.assertIn("Zona C3", titulos)

    def test_sessao_antiga_sem_campos_novos(self):
        antiga = {"id": 9, "mapa": "de_nuke", "modo": "competitivo", "iniciado": "2026-12-01 10:00:00",
                  "dados": {"kills": 5, "mortes": 5, "hs_kills": 1, "rounds": []}}
        self.assertEqual(len(agr.por_partida([antiga])), 1)
        self.assertEqual(agr.compras([antiga])["rounds"], 0)
        self.assertEqual(agr.mortes_por_zona([antiga]), {})


class TestHubAoVivo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        def antes(pasta):
            os.makedirs(os.path.join(pasta, "sessoes"))
            for i in (1, 2):
                s = sessao(i)["dados"]
                pathlib.Path(pasta, "sessoes", f"sessao_2026122{i}_200000_de_mirage.json").write_text(json.dumps(s), encoding="utf-8")
        cls.hub = HubProcesso(semear=False, antes=antes)

    @classmethod
    def tearDownClass(cls):
        cls.hub.parar()

    def test_paginas_mostram_ao_vivo(self):
        for rota, trecho in (("/evolucao", "Partidas só ao vivo"), ("/treino", "se repete nas suas partidas ao vivo")):
            cod, corpo = http(self.hub.porta, rota)
            self.assertEqual(cod, 200)
            txt = corpo.decode()
            self.assertNotIn("Traceback", txt, rota)
            self.assertIn(trecho, txt, rota)

    def test_ajustes_tem_apagar_demo(self):
        cod, corpo = http(self.hub.porta, "/ajustes")
        self.assertIn("Apagar a demo depois de analisar", corpo.decode())


class TestApagarDemo(unittest.TestCase):
    def test_so_apaga_com_replay_guardado(self):
        import importlib
        pasta = tempfile.mkdtemp()
        os.environ["CS2COACH_DADOS"] = pasta
        self.addCleanup(os.environ.pop, "CS2COACH_DADOS", None)
        guardados = {m: sys.modules.pop(m) for m in ("caminhos", "armazem", "hub") if m in sys.modules}
        self.addCleanup(lambda: (sys.modules.pop("hub", None), sys.modules.pop("armazem", None), sys.modules.pop("caminhos", None),
                                 sys.modules.update(guardados)))
        hub = importlib.import_module("hub")
        demo = pathlib.Path(pasta, "x.dem")
        demo.write_bytes(b"0" * 1000)
        self.assertEqual(hub.apagar_demo_analisada(demo, 7), 0)          # sem replay: mantem
        self.assertTrue(demo.exists())
        rep = pathlib.Path(pasta, "replays")
        rep.mkdir()
        (rep / "7.json.gz").write_bytes(b"x")
        outro = pathlib.Path(pasta, "notas.txt")
        outro.write_text("a")
        self.assertEqual(hub.apagar_demo_analisada(outro, 7), 0)         # nunca apaga o que nao e demo
        self.assertEqual(hub.apagar_demo_analisada(demo, 7), 1000)
        self.assertFalse(demo.exists())


if __name__ == "__main__":
    unittest.main()
