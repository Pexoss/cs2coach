"""Testes automaticos do CS2 Coach (so biblioteca padrao: python -m unittest discover -s tests -t .).

Tudo roda numa pasta temporaria: nunca toca nos dados reais de quem executa.
"""
import os
import sys
import tempfile

PASTA_TESTES = tempfile.mkdtemp(prefix="cs2coach_testes_")
os.environ["CS2COACH_DADOS"] = PASTA_TESTES          # antes de qualquer import do programa
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(RAIZ, "app")
if APP not in sys.path:
    sys.path.insert(0, APP)
