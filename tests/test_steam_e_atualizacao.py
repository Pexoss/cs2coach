import hashlib
import json
import os
import re
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import armazem
import inventario as inv


class SteamFalsa(BaseHTTPRequestHandler):
    ME, PRIV = "76561198000000001", "76561198000000003"

    def log_message(self, *a):
        pass

    def _r(self, cod, corpo, tipo="application/json"):
        b = corpo if isinstance(corpo, bytes) else corpo.encode()
        self.send_response(cod)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        p = self.path
        m = re.match(r"/inventory/(\d+)/730/2", p)
        if m:
            if m.group(1) == self.PRIV:
                return self._r(403, "null")
            desc = [{"classid": str(i), "instanceid": "0", "market_hash_name": f"Item {i}", "name": f"Item {i}", "icon_url": "x",
                     "type": "Rifle", "name_color": "eb4b4b", "tradable": 1, "marketable": int(i != 5),
                     "tags": [{"category": "Type", "localized_tag_name": "Rifle"}]} for i in range(6)]
            assets = [{"assetid": str(1000 + k), "classid": str(k % 6), "instanceid": "0", "amount": "1"} for k in range(14)]
            st = re.search(r"start_assetid=(\d+)", p)
            i = int(st.group(1)) - 1000 + 1 if st else 0
            pg = assets[i:i + 8]
            d = {"success": 1, "assets": pg, "descriptions": desc}
            if i + 8 < len(assets):
                d["more_items"], d["last_assetid"] = 1, pg[-1]["assetid"]
            return self._r(200, json.dumps(d))
        if p.startswith("/market/priceoverview"):
            return self._r(200, json.dumps({"success": True, "lowest_price": "R$ 1.234,56"}))
        if p.startswith("/id/"):
            return self._r(200, "<profile><steamID64>76561198000000002</steamID64></profile>", "text/xml")
        self._r(404, "")


class TestInventario(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), SteamFalsa)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        os.environ["CS2COACH_STEAM"] = f"http://127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        os.environ.pop("CS2COACH_STEAM", None)

    def test_paginas_agrupam_e_somam(self):
        r = inv.consultar(SteamFalsa.ME, forcar=True)
        self.assertIsNone(r["erro"])
        self.assertEqual(sum(i["qtd"] for i in r["itens"]), 14)
        self.assertEqual(len(r["itens"]), 6)

    def test_inventario_privado_avisa(self):
        r = inv.consultar(SteamFalsa.PRIV, forcar=True)
        self.assertIn("privado", r["erro"])
        self.assertEqual(r["itens"], [])

    def test_precos_em_reais(self):
        self.assertEqual(inv._numero_brl("R$ 1.234,56"), 1234.56)
        self.assertEqual(inv._numero_brl("R$ 12,30"), 12.30)
        self.assertEqual(inv._numero_brl("$1,234.56"), 1234.56)
        self.assertIsNone(inv._numero_brl("sem preco"))

    def test_steamid_e_link_de_troca(self):
        self.assertEqual(inv.achar_steamid("https://steamcommunity.com/profiles/76561198000000009/"), "76561198000000009")
        self.assertEqual(inv.achar_steamid("https://steamcommunity.com/id/zeca"), "76561198000000002")
        self.assertIsNone(inv.achar_steamid("???"))
        ok = "https://steamcommunity.com/tradeoffer/new/?partner=123&token=abcD_1"
        self.assertEqual(inv.link_de_troca_valido(ok), ok)
        for ruim in ("http://evil.com", "https://steamcommunity.com.evil.com/tradeoffer/new/?partner=1&token=a",
                     "javascript:alert(1)", ok + "<script>"):
            self.assertEqual(inv.link_de_troca_valido(ruim), "")


class TestAtualizacao(unittest.TestCase):
    """O instalador baixado so e aceito se o SHA-256 bater com o publicado."""

    def _rodar(self, hash_publicado):
        import hub
        exe = b"MZ" + os.urandom(700000)
        certo = hashlib.sha256(exe).hexdigest()
        publicar = certo if hash_publicado == "certo" else "0" * 64

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(s):
                if s.path.startswith("/repos"):
                    b = json.dumps({"tag_name": "v99.9.9", "html_url": "https://github.com/x/y/releases/1", "body": "n", "assets": [
                        {"name": "CS2Coach-Setup.exe", "browser_download_url": f"http://127.0.0.1:{srv.server_address[1]}/setup.exe",
                         "digest": "sha256:" + publicar}]}).encode()
                else:
                    b = exe
                s.send_response(200)
                s.send_header("Content-Length", str(len(b)))
                s.end_headers()
                s.wfile.write(b)

        srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            hub.REPO = ""
            armazem.ajuste_set("repo_github", "x/y")
            hub.E.dl = None
            hub.verificar_atualizacao(f"http://127.0.0.1:{srv.server_address[1]}")
            hub.baixar_atualizacao()
            for _ in range(80):
                time.sleep(0.25)
                if hub.E.dl and hub.E.dl["estado"] != "baixando":
                    break
            return hub.E.dl
        finally:
            srv.shutdown()

    def test_hash_certo_aceita(self):
        self.assertEqual(self._rodar("certo")["estado"], "pronto")

    def test_hash_errado_recusa(self):
        dl = self._rodar("errado")
        self.assertNotEqual(dl["estado"], "pronto")
        self.assertIn("integridade", dl["erro"])


if __name__ == "__main__":
    unittest.main()


class TestLatestJson(unittest.TestCase):
    def test_interpreta_latest_json(self):
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
        import hub
        ok = hub._atualizacao_de_json({"versao": "5.0.49", "sha256": "a" * 64}, "Pexoss/cs2coach")
        self.assertEqual(ok["versao"], "5.0.49")
        self.assertEqual(ok["download"], "https://github.com/Pexoss/cs2coach/releases/download/v5.0.49/CS2Coach-Setup.exe")
        self.assertEqual(ok["sha256"], "a" * 64)
        self.assertEqual(hub._atualizacao_de_json({"versao": "5.0.49", "sha256": "xyz"}, "a/b")["sha256"], "")
        self.assertIsNone(hub._atualizacao_de_json({"versao": "../../evil"}, "a/b"))
        self.assertIsNone(hub._atualizacao_de_json({}, "a/b"))
