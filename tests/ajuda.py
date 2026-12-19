import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

from tests import APP, RAIZ

FIXTURE = os.path.join(RAIZ, "tests", "fixtures", "seed.json")


def porta_livre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def http(porta, caminho, metodo="GET", dados=None, cabecalhos=None, corpo=None, timeout=20):
    """Retorna (status, bytes). Nao levanta excecao para 4xx/5xx."""
    if dados is not None:
        corpo = "&".join(f"{k}={urllib.request.quote(str(v))}" for k, v in dados.items()).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{porta}{caminho}", data=corpo, method=metodo, headers=cabecalhos or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


class HubProcesso:
    """Sobe o Hub de verdade (como no uso real) numa pasta de dados temporaria."""

    def __init__(self, semear=True, env_extra=None, antes=None):
        self.pasta = tempfile.mkdtemp(prefix="cs2coach João ção ñ_")
        if antes:
            antes(self.pasta)
        self.porta, self.porta_gsi = porta_livre(), porta_livre()
        self.env = dict(os.environ, CS2COACH_DADOS=self.pasta, PYTHONIOENCODING="utf-8", **(env_extra or {}))
        if semear:
            self.semear()
        self.log = open(os.path.join(self.pasta, "saida.txt"), "wb")
        self.proc = subprocess.Popen(
            [sys.executable, os.path.join(APP, "hub.py"), "--sem-navegador", "--sem-bandeja", "--porta", str(self.porta),
             "--porta-gsi", str(self.porta_gsi)], env=self.env, stdout=self.log, stderr=subprocess.STDOUT, cwd=RAIZ)
        t0 = time.time()
        while time.time() - t0 < 60:
            if self.proc.poll() is not None:
                raise RuntimeError("o Hub fechou ao iniciar:\n" + self.saida())
            try:
                if http(self.porta, "/", timeout=3)[0] == 200:
                    return
            except OSError:
                time.sleep(0.4)
        raise RuntimeError("o Hub nao respondeu a tempo:\n" + self.saida())

    def semear(self):
        codigo = ("import sys,json;sys.path.insert(0,%r);import perfil;"
                  "r=perfil.importar(json.load(open(%r,encoding='utf-8')));print(r)" % (APP, FIXTURE))
        subprocess.run([sys.executable, "-c", codigo], env=self.env, check=True, capture_output=True)

    def saida(self) -> str:
        try:
            self.log.flush()
            return open(os.path.join(self.pasta, "saida.txt"), "rb").read().decode("utf-8", "replace")
        except OSError:
            return ""

    def token(self) -> str:
        m = re.search(r'TK="([^"]+)', http(self.porta, "/ajustes")[1].decode())
        return m.group(1) if m else ""

    def parar(self):
        self.proc.terminate()
        try:
            self.proc.wait(10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        self.log.close()
