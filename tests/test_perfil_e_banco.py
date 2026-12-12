import json
import os
import sqlite3
import tempfile
import unittest

import armazem
import perfil
from tests.ajuda import FIXTURE


def usar_banco_novo():
    pasta = tempfile.mkdtemp()
    armazem.definir_caminho(os.path.join(pasta, "cs2coach.db"))
    return pasta


def contar():
    with armazem._db() as con:
        return con.execute("select count(*) from partidas").fetchone()[0]


class TestPerfil(unittest.TestCase):
    def setUp(self):
        usar_banco_novo()
        self.fix = json.load(open(FIXTURE, encoding="utf-8"))
        perfil.importar(self.fix)

    def test_ida_e_volta_sem_duplicar(self):
        armazem.ajuste_set("meta_pessoal", "{\"foco\": 1}")
        arquivo = perfil.cifrar(perfil.montar(None), "senha-forte-1")
        self.assertTrue(arquivo.startswith(perfil.MAGIA))
        self.assertNotIn(b"partidas", arquivo)           # nada legivel
        usar_banco_novo()
        r = perfil.importar(perfil.decifrar(arquivo, "senha-forte-1"))
        self.assertEqual(r["partidas_novas"], 4)
        self.assertEqual(contar(), 4)
        self.assertEqual(armazem.ajuste_get("meta_pessoal"), "{\"foco\": 1}")
        r2 = perfil.importar(perfil.decifrar(arquivo, "senha-forte-1"))
        self.assertEqual((r2["partidas_novas"], r2["partidas_ja_existiam"]), (0, 4))

    def test_senha_errada_adulterado_e_lixo(self):
        arquivo = perfil.cifrar(perfil.montar(None), "senha-forte-1")
        with self.assertRaises(perfil.PerfilErro):
            perfil.decifrar(arquivo, "outra-senha-2")
        ruim = bytearray(arquivo)
        ruim[100] ^= 1
        with self.assertRaises(perfil.PerfilErro):
            perfil.decifrar(bytes(ruim), "senha-forte-1")
        with self.assertRaises(perfil.PerfilErro):
            perfil.decifrar(b"isto nao e um perfil", "x")
        with self.assertRaises(perfil.PerfilErro):
            perfil.cifrar({}, "curta")

    def test_importacao_nao_aceita_caminhos_nem_chaves_estranhas(self):
        p = perfil.montar(None)
        p["ajustes"] = {"repo_github": "evil/repo", "pasta_demos": "C:\\x", "meta_pessoal": "ok"}
        usar_banco_novo()
        perfil.importar(p)
        self.assertEqual(armazem.ajuste_get("repo_github") or "", "")
        self.assertEqual(armazem.ajuste_get("meta_pessoal"), "ok")

    def test_dados_malformados_sao_ignorados(self):
        usar_banco_novo()
        r = perfil.importar({"formato": 1, "partidas": [1, "x", {"hash": "h"}, {"hash": "h", "steamid": "abc", "resultado_json": "{}"},
                                                         {"hash": "h", "steamid": "1", "resultado_json": "nao json"}], "sessoes": [None, 5],
                             "amigos": [{"sid": "x"}, 3], "ajustes": {"dpi": ["lista"]}})
        self.assertEqual(r["partidas_novas"], 0)


class TestBanco(unittest.TestCase):
    def test_banco_corrompido_e_separado(self):
        pasta = tempfile.mkdtemp()
        caminho = os.path.join(pasta, "cs2coach.db")
        open(caminho, "wb").write(os.urandom(4000))
        armazem.definir_caminho(caminho)
        armazem._iniciados.discard(caminho)
        with armazem._db() as con:
            con.execute("select count(*) from partidas").fetchone()
        self.assertTrue(any("corrompido" in n for n in os.listdir(pasta)))

    def test_restaurar_backup(self):
        usar_banco_novo()
        perfil.importar(json.load(open(FIXTURE, encoding="utf-8")))
        with armazem._db() as con:
            bk = tempfile.mktemp(suffix=".db")
            dest = sqlite3.connect(bk)
            con.backup(dest)
            dest.close()
        dados = open(bk, "rb").read()
        usar_banco_novo()
        self.assertEqual(contar(), 0)
        copia = armazem.restaurar_backup(dados)
        self.assertEqual(contar(), 4)
        self.assertTrue(copia.startswith("cs2coach.antes-de-restaurar"))

    def test_restaurar_recusa_arquivos_ruins(self):
        usar_banco_novo()
        with self.assertRaises(ValueError):
            armazem.restaurar_backup(b"lixo")
        ruim = tempfile.mktemp(suffix=".db")
        c = sqlite3.connect(ruim)
        c.execute("create table x(a)")
        c.commit()
        c.close()
        with self.assertRaises(ValueError):
            armazem.restaurar_backup(open(ruim, "rb").read())
        self.assertEqual(contar(), 0)


if __name__ == "__main__":
    unittest.main()
