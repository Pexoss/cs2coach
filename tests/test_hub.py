import re
import sqlite3
import tempfile
import unittest

from tests.ajuda import HubProcesso, http

ROTAS = ["", "partidas", "evolucao", "armas", "radar", "rever", "treino", "glossario", "meta", "inventario", "feedback",
         "configuracoes", "analisar", "ao-vivo", "ajustes", "diagnostico", "diagnostico.txt", "backup.db"]
ESTRANHAS = ["partida/999", "partida/abc", "partida/1?x=%00", "arma/zzz", "img/mapa/..%2fx.png", "img/mapa/x.png", "naoexiste",
             "partidas?pagina=-1", "partidas?q=%27%20OR%201=1", "inventario?de=%3Cscript%3E&v=zz&o=zz&min=abc",
             "inventario?de=1&tipo=%3Cb%3E", "janela/xyz"]


class TestHubComDados(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hub = HubProcesso(semear=True)

    @classmethod
    def tearDownClass(cls):
        cls.hub.parar()

    def test_rotas_principais_respondem(self):
        for r in ROTAS:
            cod, corpo = http(self.hub.porta, "/" + r)
            self.assertEqual(cod, 200, f"/{r} -> {cod}")
            self.assertNotIn(b"Traceback", corpo, f"/{r} mostrou erro na pagina")

    def test_rotas_estranhas_nao_quebram(self):
        for r in ESTRANHAS:
            cod, corpo = http(self.hub.porta, "/" + r)
            self.assertLess(cod, 500, f"/{r} -> {cod}")
            self.assertNotIn(b"Traceback", corpo)

    def test_partidas_importadas_abrem(self):
        _, html = http(self.hub.porta, "/partidas")
        ids = sorted(set(re.findall(r'href="/partida/(\d+)', html.decode())))
        self.assertGreaterEqual(len(ids), 4)
        for i in ids:
            self.assertEqual(http(self.hub.porta, f"/partida/{i}")[0], 200)

    def test_post_sem_token_e_recusado(self):
        cod, _ = http(self.hub.porta, "/acao/ajustes", "POST", {"x": "1"})
        self.assertIn(cod, (400, 403))

    def test_host_falso_e_recusado(self):
        cod, _ = http(self.hub.porta, "/ajustes", cabecalhos={"Host": "evil.com"})
        self.assertIn(cod, (400, 403, 421))

    def test_backup_e_um_banco_valido(self):
        cod, corpo = http(self.hub.porta, "/backup.db")
        self.assertEqual(cod, 200)
        self.assertTrue(corpo.startswith(b"SQLite format 3"))
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            f.write(corpo)
        con = sqlite3.connect(f.name)
        self.assertGreaterEqual(con.execute("select count(*) from partidas").fetchone()[0], 4)
        con.close()

    def test_gsi_pacotes_invalidos(self):
        p = self.hub.porta_gsi
        h = {"Content-Type": "application/json"}
        for corpo in (b"nao-json", b"null", b"[1,2]", b'{"auth":"x"}', b'{"auth":{"token":"errado"}}'):
            cod, _ = http(p, "/", "POST", cabecalhos=h, corpo=corpo)
            self.assertIn(cod, (400, 401, 403), corpo)
        self.assertNotIn("Traceback", self.hub.saida())

    def test_sem_erros_no_log(self):
        for r in ROTAS:
            http(self.hub.porta, "/" + r)
        self.assertNotIn("Traceback", self.hub.saida())


class TestHubVazio(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hub = HubProcesso(semear=False)

    @classmethod
    def tearDownClass(cls):
        cls.hub.parar()

    def test_rotas_com_banco_vazio(self):
        for r in ROTAS:
            cod, corpo = http(self.hub.porta, "/" + r)
            self.assertEqual(cod, 200, f"/{r} -> {cod}")
            self.assertNotIn(b"Traceback", corpo)


class TestBancoCorrompido(unittest.TestCase):
    def test_hub_abre_e_guarda_o_arquivo_ruim(self):
        import os
        import subprocess
        import sys
        from tests.ajuda import porta_livre
        from tests import APP
        pasta = tempfile.mkdtemp()
        with open(os.path.join(pasta, "cs2coach.db"), "wb") as f:
            f.write(os.urandom(4000))
        env = dict(os.environ, CS2COACH_DADOS=pasta)
        porta = porta_livre()
        proc = subprocess.Popen([sys.executable, os.path.join(APP, "hub.py"), "--sem-navegador", "--sem-bandeja", "--porta", str(porta),
                                 "--porta-gsi", str(porta_livre())], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            import time
            ok = False
            for _ in range(80):
                try:
                    if http(porta, "/ajustes", timeout=3)[0] == 200:
                        ok = True
                        break
                except OSError:
                    time.sleep(0.4)
            self.assertTrue(ok, "o Hub nao abriu com banco corrompido")
            self.assertTrue(any("corrompido" in n for n in os.listdir(pasta)))
        finally:
            proc.terminate()
            proc.wait(10)


if __name__ == "__main__":
    unittest.main()


class TestPaginacao(unittest.TestCase):
    def test_pagina_fora_do_limite_e_radar_n(self):
        h = HubProcesso(semear=True)
        try:
            for u in ("/partidas?pagina=9999", "/partidas?pagina=abc", "/radar?n=0", "/radar?n=30", "/radar?n=zz"):
                cod, corpo = http(h.porta, u)
                self.assertEqual(cod, 200, u)
                self.assertNotIn(b"Traceback", corpo)
        finally:
            h.parar()


class TestReplayRota(unittest.TestCase):
    def test_partida_sem_replay_responde_404_amigavel(self):
        h = HubProcesso(semear=True)
        try:
            cod, corpo = http(h.porta, "/partida/1/replay")
            self.assertEqual(cod, 404)
            self.assertNotIn(b"Traceback", corpo)
            cod, _ = http(h.porta, "/partida/1/replay.json")
            self.assertEqual(cod, 404)
        finally:
            h.parar()


class TestCalor(unittest.TestCase):
    def test_calor_sem_replays_e_com_filtros_ruins(self):
        h = HubProcesso(semear=True)
        try:
            for u in ("/calor", "/calor?o=zz&l=zz&f=zz&n=abc&m=x", "/calor?o=eu&l=T&f=ini", "/calor?m=%3Cb%3E"):
                cod, corpo = http(h.porta, u)
                self.assertEqual(cod, 200, u)
                self.assertNotIn(b"Traceback", corpo)
        finally:
            h.parar()


class TestQueda(unittest.TestCase):
    def test_sessao_anterior_sem_fechar_gera_aviso_e_log(self):
        from pathlib import Path

        def antes(pasta):
            Path(pasta, "sessao.ativa").write_text("01/01 10:00", encoding="utf-8")
        h = HubProcesso(semear=True, antes=antes)
        try:
            self.assertIn("terminou sem fechar direito", Path(h.pasta, "hub.log").read_text(encoding="utf-8"))
            self.assertTrue(Path(h.pasta, "queda.log").exists())
            _, corpo = http(h.porta, "/diagnostico")
            self.assertIn("queda.log".encode(), corpo)
        finally:
            h.parar()


class TestDiagnosticoNaJanela(unittest.TestCase):
    def test_pagina_e_texto(self):
        h = HubProcesso(semear=True)
        try:
            _, corpo = http(h.porta, "/diagnostico")
            self.assertIn(b"<textarea", corpo)
            self.assertIn("RELATÓRIO DE DIAGNÓSTICO".encode(), corpo)
            self.assertNotIn(b"_blank", http(h.porta, "/ajustes")[1].split(b"diagnostico")[1][:40])
            _, txt = http(h.porta, "/diagnostico.txt")
            self.assertIn("RELATÓRIO DE DIAGNÓSTICO".encode(), txt)
        finally:
            h.parar()


class TestInterfaceLimpa(unittest.TestCase):
    def test_menu_agrupado_abas_e_indice(self):
        h = HubProcesso(semear=True)
        try:
            _, inicio = http(h.porta, "/")
            for rot in (b"An\xc3\xa1lise", b"Melhorar", b"Jogo"):
                self.assertIn(rot, inicio)
            _, calor = http(h.porta, "/calor")
            self.assertIn(b"Onde mato e morro", calor)
            _, meta = http(h.porta, "/meta")
            self.assertIn(b"Plano de treino", meta)
            cod, aj = http(h.porta, "/ajustes")
            self.assertEqual(cod, 200)
            self.assertNotIn(b"Traceback", aj)
        finally:
            h.parar()


class TestCoresPontuacao(unittest.TestCase):
    def test_cores(self):
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
        import pontuacao as p
        self.assertEqual(p.cor_rank(18), "#f2c744")
        self.assertEqual(p.cor_rank(1), "#9fb0c0")
        self.assertEqual(p.faixa_premier(18110)[1].lower(), "#8847ff") if isinstance(p.faixa_premier(18110), tuple) else None


class TestAssistentePassos(unittest.TestCase):
    def test_tres_passos(self):
        h = HubProcesso(semear=False)
        try:
            for p in (1, 2, 3, 9, "x"):
                cod, corpo = http(h.porta, f"/bem-vindo?passo={p}")
                self.assertEqual(cod, 200, p)
                self.assertNotIn(b"Traceback", corpo)
            _, c1 = http(h.porta, "/bem-vindo?passo=1")
            self.assertIn("Quem é você".encode(), c1)
            _, c3 = http(h.porta, "/bem-vindo?passo=3")
            self.assertIn(b"Sua primeira demo", c3)
        finally:
            h.parar()


class TestMortesPorLado(unittest.TestCase):
    def test_modo_minhas_mortes(self):
        h = HubProcesso(semear=True)
        try:
            for u in ("/calor?o=minhas_mortes", "/calor?o=minhas_mortes&l=T&n=0", "/calor?o=inimigos_me_matam", "/calor?o=minhas_kills&f=ini", "/calor?o=time", "/radar"):
                cod, corpo = http(h.porta, u)
                self.assertEqual(cod, 200, u)
                self.assertNotIn(b"Traceback", corpo)
        finally:
            h.parar()
