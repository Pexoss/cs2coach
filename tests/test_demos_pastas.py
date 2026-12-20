import os
import re
import tempfile
import unittest
from pathlib import Path

from tests.ajuda import HubProcesso, http


@unittest.skipIf(os.name == "nt", "o Steam falso usa a estrutura de pastas do Linux/macOS")
class TestDescobertaDeDemos(unittest.TestCase):
    def test_acha_replays_subpastas_e_cria_pasta_replays(self):
        casa = Path(tempfile.mkdtemp(prefix="casa falsa ç_"))
        csgo = casa / ".steam" / "steam" / "steamapps" / "common" / "Counter-Strike Global Offensive" / "game" / "csgo"
        for sub in ("cfg", "maps", "fundo/a/b"):
            (csgo / sub).mkdir(parents=True)
        (csgo / "match_raiz.dem").write_bytes(b"x")                     # gravada com "record"
        (csgo / "fundo" / "a" / "b" / "escondida.dem").write_bytes(b"x")   # em subpasta qualquer do jogo
        (csgo / "maps" / "nao_conta.dem").write_bytes(b"x")             # pasta de arquivos do jogo: ignorada
        (casa / "Downloads").mkdir()
        (casa / "Downloads" / "faceit.dem").write_bytes(b"x")
        h = HubProcesso(semear=True, env_extra={"HOME": str(casa), "USERPROFILE": str(casa)})
        try:
            _, pg = http(h.porta, "/ajustes")
            tk = re.search(rb'name="t" value="([^"]+)"', pg).group(1).decode()
            cod, _ = http(h.porta, "/acao/buscar-demos", metodo="POST", dados={"t": tk, "volta": "/ajustes"})
            self.assertIn(cod, (200, 302, 303))
            _, pg = http(h.porta, "/ajustes")
            texto = pg.decode("utf-8", "replace")
            self.assertIn("3 demo(s) encontrada(s)", texto)       # raiz + escondida + Downloads (maps ignorada)
            self.assertTrue((csgo / "replays").is_dir(), "a pasta replays deveria ter sido criada")
            (csgo / "replays" / "match730_x.dem").write_bytes(b"x")  # o jogo baixou um replay depois
            http(h.porta, "/acao/buscar-demos", metodo="POST", dados={"t": tk, "volta": "/ajustes"})
            self.assertIn("4 demo(s) encontrada(s)", http(h.porta, "/ajustes")[1].decode("utf-8", "replace"))
        finally:
            h.parar()


if __name__ == "__main__":
    unittest.main()
