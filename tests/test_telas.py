"""Teste visual automatico: abre as telas num navegador de verdade e acusa erro de JavaScript, estouro de largura e
texto de erro na pagina. Roda so se o Playwright estiver instalado (no CI ha um trabalho proprio para isso)."""
import unittest

from tests.ajuda import HubProcesso

try:
    from playwright.sync_api import sync_playwright
except ImportError:                                  # pragma: no cover
    sync_playwright = None

ROTAS = ["/", "/partidas", "/armas", "/evolucao", "/radar", "/calor", "/calor?o=minhas_mortes", "/rever", "/treino", "/meta",
         "/ajustes", "/config", "/analisar", "/bem-vindo?passo=1", "/bem-vindo?passo=2", "/bem-vindo?passo=3", "/glossario", "/feedback"]
LARGURAS = (1280, 390)


@unittest.skipUnless(sync_playwright, "Playwright nao instalado")
class TestTelas(unittest.TestCase):
    def test_telas_sem_erro_e_sem_estouro(self):
        h = HubProcesso(semear=True)
        problemas = []
        try:
            with sync_playwright() as p:
                nav = p.chromium.launch()
                for larg in LARGURAS:
                    pg = nav.new_page(viewport={"width": larg, "height": 900})
                    erros = []
                    pg.on("pageerror", lambda e: erros.append(str(e)))
                    for rota in ROTAS:
                        erros.clear()
                        resp = pg.goto(f"http://127.0.0.1:{h.porta}{rota}")
                        pg.wait_for_timeout(150)
                        if resp is None or resp.status >= 500:
                            problemas.append(f"{rota} ({larg}px): HTTP {resp.status if resp else '?'}")
                            continue
                        if erros:
                            problemas.append(f"{rota} ({larg}px): JS {erros[0][:120]}")
                        if "Traceback" in pg.content():
                            problemas.append(f"{rota} ({larg}px): Traceback na pagina")
                        sobra = pg.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                        if sobra > 2 and larg >= 1000:
                            problemas.append(f"{rota} ({larg}px): estoura a largura em {sobra}px")
                nav.close()
        finally:
            h.parar()
        self.assertEqual(problemas, [], "\n".join(problemas))


if __name__ == "__main__":
    unittest.main()
