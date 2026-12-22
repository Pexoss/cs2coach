#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
CS2 Coach - HUB (a central)

Um site que roda SO no seu computador (127.0.0.1) e junta tudo:
  - Visão geral e evolução das suas partidas
  - Todas as partidas já analisadas (com o relatório completo de cada uma)
  - Dano por arma e ranking das suas melhores armas
  - Suas configurações do CS2 (lidas dos arquivos do jogo) com sugestões de alteração
  - Análise de novas demos (.dem) sem usar o terminal
  - Painel ao vivo (recebe os dados do jogo) e as sessões ao vivo já salvas

Tudo fica guardado em  dados/cs2coach.db  (no seu PC). Nada é enviado para a internet.

Uso:   python hub.py          (abre o navegador em http://127.0.0.1:3100)
"""
from __future__ import annotations

import argparse
import contextlib
import html
import io
import base64
import hashlib
import json
import os
import re
import secrets
import sys
import threading
import time
import traceback
import webbrowser
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import armas as armas_mod  # noqa: E402
import armazem  # noqa: E402
import config_cs
import radar_mapas  # noqa: E402
import icones  # noqa: E402
import radar as radar_mod  # noqa: E402
import janela as janela_mod  # noqa: E402
import metricas as metricas_mod  # noqa: E402
import inventario as inv_mod  # noqa: E402
import perfil as perfil_mod
import replay as replay_mod
import pontuacao as pont_mod  # noqa: E402
import semanal as semanal_mod  # noqa: E402
from versao import REPO, VERSAO  # noqa: E402

BASE = Path(__file__).resolve().parent
esc = html.escape

# --------------------------------------------------------------------------
# Estado do programa
# --------------------------------------------------------------------------


class Estado:
    def __init__(self):
        self.token = secrets.token_urlsafe(16)    # protege os botoes contra sites maliciosos
        self.porta = 3100
        self.porta_gsi = 3000
        self.gsi_token = "cs2coach"
        self.coach = None                          # painel ao vivo embutido (ou None)
        self.gsi_erro = None
        self.lock = threading.RLock()
        self.tarefa = None                         # analise de demos em andamento / ultima
        self.mensagem = None                       # aviso de uma acao (mostrado uma vez)
        self.queda = None                          # quando a sessao anterior terminou sem fechar direito
        self.update = None                         # {'versao','url','download','notas'} se houver versao nova
        self.update_erro = None
        self.update_checado_em = None              # quando o Hub consultou o GitHub pela ultima vez
        self.moldura = False                       # True: a janela do programa nao tem moldura do Windows (barra propria)
        self.janela_obj = None
        self.mostrar_janela = None                 # funcao que traz a janela do programa para frente
        self.parar = threading.Event()             # 'Sair' no icone da bandeja
        self.dl = None                             # download da versao nova: {'estado','bytes','total','arquivo','erro'}
        self.auto = {"vistos": {}, "ultima": None, "profundo": []}   # importacao automatica de demos


E = Estado()

# --------------------------------------------------------------------------
# Utilitarios de formatacao
# --------------------------------------------------------------------------


def fmt(v, suf="%", casas=0):
    if v is None:
        return "—"
    try:
        return f"{float(v):.{casas}f}{suf}"
    except (TypeError, ValueError):
        return "—"


def data_br(s):
    try:
        return datetime.strptime(str(s)[:16], "%Y-%m-%d %H:%M").strftime("%d/%m/%Y %H:%M")
    except (TypeError, ValueError):
        return str(s) if s else "—"


def barra(v, cor=None):
    v = 0 if v is None else max(0, min(100, v))
    estilo = f' style="width:{v:.0f}%' + (f";background:{cor}" if cor else "") + '"'
    return f'<div class="bar"><i{estilo}></i></div>'


def grafico_linha(pontos, titulo, sufixo="", cor="#4cc2ff", casas=0):
    """pontos: lista de (rotulo, valor|None). Devolve um SVG com tooltip em cada ponto."""
    validos = [(i, r, v) for i, (r, v) in enumerate(pontos) if isinstance(v, (int, float))]
    if len(validos) < 2:
        return (f'<div class="graf"><h4>{esc(titulo)}</h4><div class="vazio">Precisa de pelo menos 2 partidas '
                f'para mostrar a evolução.</div></div>')
    w, h, px, py = 480, 150, 38, 22
    vs = [v for _, _, v in validos]
    lo, hi = min(vs), max(vs)
    if hi == lo:
        hi, lo = hi + 1, lo - 1
    margem = (hi - lo) * 0.12
    lo, hi = lo - margem, hi + margem
    n = len(pontos) - 1 or 1

    def X(i):
        return px + (w - px - 10) * i / n

    def Y(v):
        return h - py - (h - 2 * py) * (v - lo) / (hi - lo)

    pts = " ".join(f"{X(i):.1f},{Y(v):.1f}" for i, _, v in validos)
    partes = [f'<div class="graf"><h4>{esc(titulo)}</h4><svg viewBox="0 0 {w} {h}" role="img" aria-label="{esc(titulo)}">']
    for frac in (0, 0.5, 1):
        v = lo + (hi - lo) * frac
        y = Y(v)
        partes.append(f'<line x1="{px}" x2="{w - 10}" y1="{y:.1f}" y2="{y:.1f}" stroke="#2a3346"/>'
                      f'<text x="4" y="{y + 4:.1f}" fill="#93a0b5" font-size="11">{v:.{casas}f}</text>')
    partes.append(f'<polyline fill="none" stroke="{cor}" stroke-width="2" points="{pts}"/>')
    for i, r, v in validos:
        partes.append(f'<circle cx="{X(i):.1f}" cy="{Y(v):.1f}" r="3.5" fill="{cor}"><title>{esc(str(r))}: '
                      f'{v:.{casas}f}{sufixo}</title></circle>')
    partes.append(f'<text x="{px}" y="{h - 5}" fill="#93a0b5" font-size="10">{esc(str(pontos[0][0]))}</text>'
                  f'<text x="{w - 10}" y="{h - 5}" fill="#93a0b5" font-size="10" text-anchor="end">{esc(str(pontos[-1][0]))}</text>')
    partes.append("</svg></div>")
    return "".join(partes)


# --------------------------------------------------------------------------
# Layout
# --------------------------------------------------------------------------
CSS = """
:root{--ico:#c4c7cc;--bg:#262626;--side:#181818;--card:#2f2f2f;--card2:#353535;--stroke:#3b3b3b;--tx:#ffffff;--mut:#b4b4b4;--ac:#60cdff;--onac:#00253a;
--ok:#6ccb5f;--ruim:#ff99a4;--warn:#fcc84a;--hover:rgba(255,255,255,.06);--sel:rgba(255,255,255,.09);--sombra:0 2px 8px rgba(0,0,0,.25);
--p-dados-bg:#2f2a4d;--p-dados-tx:#cdbdff;--p-live-bg:#143a47;--p-live-tx:#8fdcf0;--p-ruim-bg:#4a2329;--p-ruim-tx:#ffb3ba;--p-ok-bg:#1f3b2a;--p-ok-tx:#9be6bd;--perigo-bg:#5a2b32;--perigo-tx:#ffd5d9}
@media (prefers-color-scheme:light){:root:not([data-theme="dark"]){--ico:#7b8088;--bg:#f8f9fb;--side:#e4e9f1;--card:#ffffff;--card2:#eef1f6;--stroke:#dde2ea;--tx:#1a1a1a;--mut:#5f5f5f;--ac:#005fb8;--onac:#ffffff;
--ok:#0f7b0f;--ruim:#c42b1c;--warn:#9d5d00;--hover:rgba(0,0,0,.05);--sel:rgba(0,0,0,.07);--sombra:0 2px 8px rgba(0,0,0,.08);
--p-dados-bg:#ece6ff;--p-dados-tx:#4b2ca3;--p-live-bg:#dff3fb;--p-live-tx:#005a80;--p-ruim-bg:#fde7e9;--p-ruim-tx:#a4262c;--p-ok-bg:#dff6dd;--p-ok-tx:#0e700e;--perigo-bg:#fde7e9;--perigo-tx:#a4262c}}
:root[data-theme="light"]{--ico:#7b8088;--bg:#f8f9fb;--side:#e4e9f1;--card:#ffffff;--card2:#eef1f6;--stroke:#dde2ea;--tx:#1a1a1a;--mut:#5f5f5f;--ac:#005fb8;--onac:#ffffff;
--ok:#0f7b0f;--ruim:#c42b1c;--warn:#9d5d00;--hover:rgba(0,0,0,.05);--sel:rgba(0,0,0,.07);--sombra:0 2px 8px rgba(0,0,0,.08);
--p-dados-bg:#ece6ff;--p-dados-tx:#4b2ca3;--p-live-bg:#dff3fb;--p-live-tx:#005a80;--p-ruim-bg:#fde7e9;--p-ruim-tx:#a4262c;--p-ok-bg:#dff6dd;--p-ok-tx:#0e700e;--perigo-bg:#fde7e9;--perigo-tx:#a4262c}
*{box-sizing:border-box}html{color-scheme:dark light}:root[data-theme="light"]{color-scheme:light}:root[data-theme="dark"]{color-scheme:dark}
body{margin:0;background:var(--bg);color:var(--tx);font:14px/1.5 "Segoe UI Variable Text","Segoe UI",system-ui,Roboto,sans-serif;display:flex;height:100vh;overflow:hidden;background:var(--side)}
a{color:var(--ac);text-decoration:none}a:hover{text-decoration:underline}
.side{width:268px;flex:none;background:transparent;padding:14px 10px;height:100vh;display:flex;flex-direction:column;gap:2px;overflow:auto}
.marca{display:flex;align-items:center;gap:10px;padding:6px 10px 14px;font:600 15px "Segoe UI Variable Display","Segoe UI",sans-serif}
.marca svg{width:26px;height:26px;flex:none}.marca small{display:block;font-weight:400;color:var(--mut);font-size:11px;line-height:1.1}
.side a.item{display:flex;align-items:center;gap:12px;height:40px;padding:0 12px;border-radius:6px;color:var(--tx);position:relative;white-space:nowrap}
.side a.item svg{width:20px;height:20px;flex:none;stroke:currentColor;fill:none;stroke-width:1.6;stroke-linecap:round;stroke-linejoin:round;opacity:.9}
.side a.item:hover{background:var(--hover);text-decoration:none}
.side a.item.on{background:var(--sel);font-weight:600}.side a.item.on::before{content:"";position:absolute;left:0;top:11px;bottom:11px;width:3px;border-radius:3px;background:var(--ac)}
.side a.item.on svg{stroke:var(--ac)}
.side .esp{flex:1}.side .ver{color:var(--mut);font-size:11px;padding:8px 12px}
.temab{all:unset;display:flex;align-items:center;gap:10px;height:34px;padding:0 12px;border-radius:6px;color:var(--mut);font-size:12.5px;cursor:pointer;box-sizing:border-box}.temab:hover{background:var(--hover);color:var(--tx)}.temab .ti{width:20px;text-align:center;font-size:15px}body.compacto .temab{padding:0;justify-content:center}
.tsel{display:flex;gap:8px;flex-wrap:wrap;margin:8px 0}.tsel button{background:var(--card);color:var(--tx);border:1px solid var(--stroke);border-radius:8px;padding:8px 16px;font:inherit;cursor:pointer}.tsel button.on{border-color:var(--ac);box-shadow:0 0 0 1px var(--ac) inset}
.side .ver.novo{color:var(--ac);font-weight:600;text-decoration:none;display:block}
.side a.item{position:relative}.bol{position:absolute;top:8px;left:26px;width:9px;height:9px;border-radius:50%;background:var(--ac);box-shadow:0 0 0 2px var(--bg)}
.upd{background:var(--card);border:1px solid var(--stroke);border-left:5px solid var(--ac);border-radius:14px;padding:16px 20px;margin:14px 0;box-shadow:var(--sombra)}
.upd.ok{border-left-color:var(--ok)}.upd h3{margin:0 0 6px;font-size:17px}.upd p{margin:6px 0}
.sec-h{margin:30px 0 4px}.sec-d{color:var(--mut);margin:0 0 10px}
details.av{background:var(--card);border-radius:12px;padding:10px 16px;margin:12px 0}details.av summary{cursor:pointer;font-weight:600}
.side .sep{height:1px;background:var(--stroke);margin:6px 8px}
.menu{display:flex;align-items:center;justify-content:center;width:40px;height:36px;border-radius:6px;border:0;background:transparent;color:var(--tx);cursor:pointer;margin:0 0 6px 6px;padding:0}
.menu:hover{background:var(--hover)}.menu svg{width:18px;height:18px;stroke:currentColor;fill:none;stroke-width:1.8;stroke-linecap:round}
body.compacto .side{width:60px}body.compacto .side .txt,body.compacto .marca b,body.compacto .marca small,body.compacto .side .ver{display:none}
body.compacto .side a.item{padding:0;justify-content:center}body.compacto .marca{justify-content:center;padding:6px 0 10px}body.compacto .menu{margin:0 0 6px}
@media (max-width:900px){.side{width:60px}.side .txt,.marca b,.marca small,.side .ver{display:none}.side a.item{padding:0;justify-content:center}.marca{justify-content:center;padding:6px 0 10px}.menu{margin:0 0 6px}}
main{flex:1;min-width:0;margin:8px 8px 8px 0;height:calc(100vh - 16px);overflow:auto;background:var(--bg);border:1px solid var(--stroke);border-radius:14px;box-shadow:0 4px 18px rgba(0,0,0,.18)}
html.fx .side{padding-top:6px}
html.fx main{margin-top:40px;height:calc(100vh - 48px)}
html.fx.max main{margin:40px 0 0 0;height:calc(100vh - 40px);border-radius:14px 0 0 0}
#tb{position:fixed;top:0;right:0;height:40px;display:flex;z-index:55;user-select:none;-webkit-user-select:none}
.dragr{position:fixed;top:0;left:60px;right:140px;height:40px;z-index:50}
#tb button{all:unset;width:46px;height:40px;display:flex;align-items:center;justify-content:center;color:var(--tx);cursor:default;opacity:.85}
#tb button svg{width:11px;height:11px;stroke:currentColor;fill:none;stroke-width:1.2}
#tb button:hover{background:var(--hover);opacity:1}#tb button.x:hover{background:#c42b1c;color:#fff}
html.fx:not(.max) #tb button.x{border-top-right-radius:var(--rj)}
.gr{position:fixed;z-index:60}.gr.l{left:0;top:10px;bottom:10px;width:5px;cursor:ew-resize}.gr.r{right:0;top:10px;bottom:10px;width:5px;cursor:ew-resize}
.gr.t{top:0;left:10px;right:10px;height:4px;cursor:ns-resize}.gr.b{bottom:0;left:10px;right:10px;height:5px;cursor:ns-resize}
.gr.tl{left:0;top:0;width:10px;height:10px;cursor:nwse-resize}.gr.br{right:0;bottom:0;width:10px;height:10px;cursor:nwse-resize}
.gr.tr{right:0;top:0;width:10px;height:10px;cursor:nesw-resize}.gr.bl{left:0;bottom:0;width:10px;height:10px;cursor:nesw-resize}
html.fx.max .gr{display:none}
html.fx{--rj:8px}html.fx.rgn{--rj:0px}
html.fx:not(.max)::after{content:"";position:fixed;inset:0;border:1px solid rgba(128,128,128,.45);border-radius:var(--rj);pointer-events:none;z-index:70}
html.max main{margin:0;height:100vh;border-radius:0;border-width:0 0 0 1px;box-shadow:none}
main,.side,pre,.tw,body{scrollbar-width:none;-ms-overflow-style:none}
main::-webkit-scrollbar,.side::-webkit-scrollbar,pre::-webkit-scrollbar,body::-webkit-scrollbar{display:none;width:0;height:0}
main{overflow-x:hidden}
/* ---- visual mais limpo (v5.0.50) ---- */
.gl{padding:14px 12px 4px;font-size:11px;letter-spacing:.06em;text-transform:uppercase;color:var(--mut);opacity:.8}
body.compacto .gl{display:none}
@media (max-width:900px){.gl{display:none}}
.selo{display:inline-block;padding:2px 10px;border-radius:6px;font-weight:700;font-size:.95em;line-height:1.5;letter-spacing:.01em;white-space:nowrap}
.cards .card .selo{font-size:1.15rem}
.abas{display:flex;gap:4px;flex-wrap:wrap;margin:2px 0 14px;padding:3px;background:var(--card2);border-radius:10px;width:max-content;max-width:100%}
.abas a{padding:6px 14px;border-radius:8px;color:var(--mut);font-weight:500;text-decoration:none}
.abas a:hover{color:var(--tx);background:var(--hover);text-decoration:none}
.abas a.on{background:var(--card);color:var(--tx);box-shadow:0 1px 3px rgba(0,0,0,.18);font-weight:600}
.abas.chips{position:sticky;top:0;z-index:5;background:var(--card2);width:auto;margin:0 0 12px}
.abas.chips a{font-size:12.5px;padding:5px 11px}
html{scroll-behavior:smooth}h2[id]{scroll-margin-top:56px}
.acoes{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:10px 0 16px}
.acoes .btn,.acoes button{margin:0}
.card,.resumo,.upd,details.av{box-shadow:none}
.cards .card{border:1px solid var(--stroke)}
h2{font-size:18px;margin:28px 0 8px}h3{font-size:15px}
table{border-collapse:separate;border-spacing:0}th{font-weight:600;color:var(--mut);font-size:12px;text-transform:uppercase;letter-spacing:.03em}
td form.inline{display:inline}td .btn,td button{padding:5px 12px;font-size:13px;margin:2px 2px 2px 0}
td button.perigo{background:transparent;color:var(--ruim);border:1px solid transparent}td button.perigo:hover{background:var(--perigo-bg);border-color:var(--stroke)}
.pont-home{display:flex;align-items:center;gap:14px;flex-wrap:wrap;background:var(--card);border:1px solid var(--stroke);border-radius:14px;padding:14px 18px;margin:12px 0}
.pont-home .grande{font-size:26px;font-weight:700}.pont-home .selo{font-size:22px;padding:4px 14px}
.wrap{background:transparent;max-width:1180px;margin:0 auto;padding:14px 28px 60px}
h1{font:600 28px/1.2 "Segoe UI Variable Display","Segoe UI",sans-serif;margin:6px 0 4px}
h2{font:600 17px/1.3 "Segoe UI Variable Display","Segoe UI",sans-serif;margin:28px 0 10px}
h4{margin:0 0 6px;font-size:13px;color:var(--mut);font-weight:600}
.sub,.nota{color:var(--mut)}.nota{font-size:12.5px}.vazio{color:var(--mut);padding:8px 0}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:14px 0}
.card,.graf,table,.dica,.ok,.aviso,details,pre{border:1px solid var(--stroke);box-shadow:var(--sombra)}
.card{background:var(--card);border-radius:12px;padding:12px 14px}.card b{display:block;font:600 26px "Segoe UI Variable Display","Segoe UI",sans-serif}.card span{color:var(--mut);font-size:12px}
.up{color:var(--ok)}.down{color:var(--ruim)}
.grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(340px,1fr));gap:12px}
.graf{background:var(--card);border-radius:12px;padding:10px 12px}.graf svg{width:100%;height:auto}
table{width:100%;border-collapse:separate;border-spacing:0;background:var(--card);border-radius:12px;overflow:hidden;margin:8px 0}
th,td{padding:9px 8px;text-align:left;border-bottom:1px solid var(--stroke);vertical-align:top}
th{color:var(--mut);font-weight:600;font-size:12.5px;background:var(--card2)}tr:last-child td{border-bottom:0}tbody tr:hover td,table tr:hover td{background:var(--hover)}
.bar{background:var(--card2);border-radius:4px;height:8px;min-width:36px}
@media (max-width:1180px){th,td{padding:7px 5px;font-size:12.5px}th{font-size:11.5px}.icmask{margin-right:5px}.pill{padding:0 6px;font-size:11px}main{padding-left:2px}}
@media (max-width:1000px){td,th{padding:6px 4px;font-size:12px}}.bar i{display:block;height:8px;border-radius:4px;background:var(--ac)}
.resumo{background:var(--card);border:1px solid var(--stroke);border-radius:14px;padding:16px 20px;margin:14px 0;box-shadow:var(--sombra)}
.resumo h3{margin:0 0 8px;font-size:17px}.resumo ul{list-style:none;padding:0;margin:6px 0}.resumo li{padding:5px 0;display:flex;gap:10px;align-items:baseline}
.resumo li i{font-style:normal;flex:none;width:22px;text-align:center}.resumo .passo{margin-top:10px;padding-top:10px;border-top:1px solid var(--stroke)}
.sem{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:6px;background:var(--mut)}.sem.bom{background:var(--ok)}.sem.ok{background:var(--warn)}.sem.ruim{background:var(--ruim)}
.card em{display:block;font-style:normal;color:var(--mut);font-size:11.5px;margin-top:2px}
dl.glos dt{font-weight:600;margin-top:16px}dl.glos dd{margin:3px 0 0;color:var(--mut)}
.dica{background:var(--card);border-radius:12px;padding:12px 16px;margin:10px 0;border-left:4px solid var(--warn)}
.dica.p1{border-left-color:var(--ruim)}.dica.p3{border-left-color:var(--ac)}.dica h3{margin:0 0 6px;font-size:15px}.dica p{margin:4px 0}
.ok{background:var(--card);border-left:4px solid var(--ok);border-radius:12px;padding:8px 14px;margin:8px 0}
.aviso{background:var(--card);border-left:4px solid var(--warn);border-radius:12px;padding:10px 14px;margin:10px 0}
.tabs{display:flex;gap:4px;flex-wrap:wrap;margin:8px 0 14px;border-bottom:1px solid var(--stroke)}
.tabs a{padding:7px 14px;color:var(--mut);border-bottom:3px solid transparent;margin-bottom:-1px;border-radius:6px 6px 0 0}
.tabs a.on{color:var(--tx);font-weight:600;border-bottom-color:var(--ac)}.tabs a:hover{text-decoration:none;background:var(--hover)}
form.inline{display:inline}
input[type=text],input[type=number],select{background:var(--card);color:var(--tx);border:1px solid var(--stroke);border-bottom:2px solid var(--stroke);border-radius:4px;padding:7px 10px;font:inherit;width:100%}
input[type=text]:focus,input[type=number]:focus,select:focus{outline:0;border-bottom-color:var(--ac)}
button,.btn{background:var(--ac);color:var(--onac);border:1px solid transparent;border-radius:4px;padding:6px 16px;min-height:32px;font:inherit;font-weight:600;cursor:pointer;display:inline-block}
button:hover,.btn:hover{filter:brightness(1.08);text-decoration:none}button:active,.btn:active{filter:brightness(.92)}
button.sec,.btn.sec{background:var(--card);color:var(--tx);border-color:var(--stroke);font-weight:400}
button.sec:hover,.btn.sec:hover{background:var(--card2)}button.perigo{background:var(--perigo-bg);color:var(--perigo-tx)}
label{display:block;margin:12px 0 4px;color:var(--mut);font-size:12.5px}.campo small{color:var(--mut)}
button.cp{padding:2px 10px;min-height:26px;font-size:12px;margin:2px 4px 2px 0}
code,.cmd{background:var(--card2);padding:1px 6px;border-radius:4px;font-family:ui-monospace,Consolas,"Cascadia Mono",monospace;font-size:12.5px}
pre{background:var(--card);border-radius:8px;padding:12px;overflow:auto;font-size:12.5px;max-height:340px}
iframe{width:100%;height:calc(100vh - 150px);min-height:560px;overflow:hidden;border:0;border-radius:12px;background:transparent;color-scheme:normal}
.pill{display:inline-block;background:var(--card2);color:var(--mut);border-radius:999px;padding:1px 9px;font-size:12px}
.icarma{color:var(--ac);vertical-align:middle;margin-right:8px;width:auto}.icimg{height:30px;vertical-align:middle;margin-right:8px}
.icmask{display:inline-block;vertical-align:middle;margin-right:8px;background:var(--ico);-webkit-mask:var(--m) center/contain no-repeat;mask:var(--m) center/contain no-repeat}
.expl{color:var(--mut);font-size:12.5px;margin:2px 0 0}.pill.dados{background:var(--p-dados-bg);color:var(--p-dados-tx)}.pill.live{background:var(--p-live-bg);color:var(--p-live-tx)}
details{background:var(--card);border-radius:12px;padding:8px 14px;margin:10px 0}summary{cursor:pointer;font-weight:600}
.pill.ruim{background:var(--p-ruim-bg);color:var(--p-ruim-tx)}.pill.ok{background:var(--p-ok-bg);color:var(--p-ok-tx)}
::-webkit-scrollbar{display:none;width:0;height:0}*{scrollbar-width:none}
.filtros{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:10px 0}.filtros input,.filtros select{width:auto;max-width:100%}.filtros input[type=search]{min-width:200px;padding:7px 10px}
.chk{display:inline-flex;gap:5px;align-items:center;color:var(--mut);font-size:13px}.chk input{width:auto}
.seg{display:inline-flex;border:1px solid var(--stroke);border-radius:8px;overflow:hidden}.seg button{border:0;border-radius:0;background:var(--card2);color:var(--mut);padding:6px 12px}.seg button.on{background:var(--ac);color:#fff}
.skgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:10px;margin:8px 0}
.sk{position:relative;background:var(--card);border:1px solid var(--stroke);border-top:3px solid var(--stroke);border-radius:10px;padding:10px;text-align:center}
.sk img{display:block;margin:0 auto 4px}.skn{font-weight:600;font-size:13px;line-height:1.25;min-height:2.5em}.skp{margin:4px 0}
.qtd{position:absolute;top:6px;right:8px;background:var(--card2);border-radius:999px;padding:0 7px;font-size:12px;font-weight:600}
.grp{margin:10px 0}.grp summary{cursor:pointer;padding:6px 0}
.bar{display:grid;grid-template-columns:110px 1fr 100px;gap:8px;align-items:center;font-size:13px;margin:8px 0;line-height:1.3}.bar>div{background:var(--card2);border-radius:6px;height:10px;overflow:hidden}.bar span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.bar i{display:block;height:10px;border-radius:6px;background:var(--ac)}.bar em{font-style:normal;text-align:right;color:var(--mut)}
.top5{margin:6px 0 0;padding-left:20px}.top5 li{margin:4px 0}.top5 span{color:var(--mut);float:right}
.abas{margin:8px 0}
.lp{list-style:none;margin:6px 0;padding:0}.lp li{display:flex;gap:10px;align-items:flex-start;margin:10px 0}.lp .chk-p{width:22px;text-align:center;color:var(--mut)}.lp li.feito .chk-p{color:var(--ok)}.lp li.feito b{color:var(--mut);text-decoration:line-through}
:focus-visible{outline:2px solid var(--ac);outline-offset:2px;border-radius:6px}
.pular{position:absolute;left:-999px;top:6px;background:var(--ac);color:#fff;padding:6px 12px;border-radius:8px;z-index:99}.pular:focus{left:8px}
@media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important;scroll-behavior:auto!important}}
#pal{position:fixed;inset:0;background:rgba(0,0,0,.45);display:none;align-items:flex-start;justify-content:center;padding-top:12vh;z-index:90}#pal.on{display:flex}
#pal .cx{background:var(--card);border:1px solid var(--stroke);border-radius:12px;width:min(560px,92vw);box-shadow:0 20px 60px rgba(0,0,0,.4);overflow:hidden}
#pal input{width:100%;border:0;border-bottom:1px solid var(--stroke);border-radius:0;padding:14px 16px;font-size:15px;background:transparent;color:var(--tx)}
#pal ul{list-style:none;margin:0;padding:6px;max-height:50vh;overflow:auto}#pal li a{display:block;padding:9px 12px;border-radius:8px;color:var(--tx);text-decoration:none}#pal li a small{display:block;color:var(--mut)}#pal li.sel a,#pal li a:hover{background:var(--card2)}
.bar2{background:var(--card2);border-radius:6px;height:8px;width:120px}.bar2 i{display:block;height:8px;border-radius:6px;background:var(--ac)}
.alerta-lista{margin:6px 0;padding-left:20px}.alerta-lista li{margin:4px 0}.rv{color:var(--ok);font-weight:600}.rd{color:var(--ruim);font-weight:600}
"""

_I = lambda d: f'<svg viewBox="0 0 24 24" aria-hidden="true">{d}</svg>'
# icones de linha (estilo Fluent): inicio, lista, mira, grafico, alvo, ao vivo, engrenagem, pasta, sliders
ICONES = {
    "/": _I('<path d="M4 11.5 12 4l8 7.5"/><path d="M6 10v9h4v-5h4v5h4v-9"/>'),
    "/partidas": _I('<rect x="5" y="4" width="14" height="16" rx="2"/><path d="M9 9h6M9 13h6M9 17h3"/>'),
    "/armas": _I('<circle cx="12" cy="12" r="7"/><path d="M12 3v4M12 17v4M3 12h4M17 12h4"/><circle cx="12" cy="12" r="1" />'),
    "/evolucao": _I('<path d="M4 19V5"/><path d="M4 19h16"/><path d="m7 15 4-5 3 3 5-7"/>'),
    "/treino": _I('<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="4"/><circle cx="12" cy="12" r=".8"/>'),
    "/ao-vivo": _I('<circle cx="12" cy="12" r="2.4"/><path d="M7.5 7.5a6.4 6.4 0 0 0 0 9M16.5 7.5a6.4 6.4 0 0 1 0 9M4.7 4.7a10.4 10.4 0 0 0 0 14.6M19.3 4.7a10.4 10.4 0 0 1 0 14.6"/>'),
    "/configuracoes": _I('<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>'),
    "/calor": _I('<path d="M12 3c1 3 4 4.5 4 8.5a4 4 0 0 1-8 0c0-1.7.8-2.6 1.6-3.6C10.3 6.7 11.6 5.4 12 3z"/><path d="M12 20a2.5 2.5 0 0 0 2.5-2.5c0-1.4-1.3-1.9-2.5-3.5-1.2 1.6-2.5 2.1-2.5 3.5A2.5 2.5 0 0 0 12 20z"/>'),
    "/radar": _I('<path d="M12 21s-6.5-5.6-6.5-11a6.5 6.5 0 0 1 13 0c0 5.4-6.5 11-6.5 11z"/><circle cx="12" cy="10" r="2.3"/>'),
    "/feedback": _I('<path d="M5 5h14v10H9l-4 4z"/>'),
    "/inventario": _I('<path d="M12 3 4 7v10l8 4 8-4V7z"/><path d="M4 7l8 4 8-4M12 11v10"/>'),
    "/meta": _I('<path d="M6 21V4"/><path d="M6 5h11l-2 4 2 4H6"/>'),
    "/rever": _I('<circle cx="12" cy="12" r="8"/><path d="m10 8.8 5 3.2-5 3.2z"/>'),
    "/analisar": _I('<path d="M3.5 7.5a1.5 1.5 0 0 1 1.5-1.5h4l2 2h8a1.5 1.5 0 0 1 1.5 1.5V17a1.5 1.5 0 0 1-1.5 1.5H5A1.5 1.5 0 0 1 3.5 17z"/>'),
    "/ajustes": _I('<circle cx="12" cy="12" r="3"/><path d="M12 3v2.2M12 18.8V21M3 12h2.2M18.8 12H21M5.6 5.6l1.6 1.6M16.8 16.8l1.6 1.6M18.4 5.6l-1.6 1.6M7.2 16.8l-1.6 1.6"/>'),
}
LOGO = ('<svg viewBox="0 0 64 64" aria-hidden="true"><defs><linearGradient id="lg" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" stop-color="#146eeb"/><stop offset="1" stop-color="#5acdff"/></linearGradient></defs>'
        '<rect width="64" height="64" rx="14" fill="url(#lg)"/>'
        '<circle cx="32" cy="32" r="15" fill="none" stroke="#fff" stroke-width="3.8"/>'
        '<path d="M32 9.5v9M32 45.5v9M9.5 32h9M45.5 32h9" stroke="#fff" stroke-width="3.8" stroke-linecap="round"/>'
        '<circle cx="32" cy="32" r="2.6" fill="#fff"/></svg>')

NAV = [("/", "Início"), ("/partidas", "Partidas"), ("/armas", "Armas"), ("/evolucao", "Evolução"), ("/radar", "Mapa de mortes"), ("/calor", "Mapa de calor"), ("/rever", "Momentos"), ("/treino", "Treino"), ("/meta", "Meta"), ("/inventario", "Skins"),
       ("/ao-vivo", "Ao vivo"), ("/configuracoes", "Config. do jogo"), ("/analisar", "Analisar demos")]
NAV_RODAPE = [("/feedback", "Feedback"), ("/ajustes", "Ajustes")]

# Menu lateral agrupado (a lista NAV acima continua sendo a de todas as telas, usada na busca Ctrl+K)
NAV_GRUPOS = [
    (None, [("/", "Início"), ("/partidas", "Partidas"), ("/ao-vivo", "Ao vivo")]),
    ("Análise", [("/evolucao", "Evolução"), ("/armas", "Armas"), ("/radar", "Mapas"), ("/rever", "Momentos")]),
    ("Melhorar", [("/treino", "Treino e meta")]),
    ("Jogo", [("/analisar", "Analisar demos"), ("/configuracoes", "Config. do jogo"), ("/inventario", "Skins")]),
]
GRUPO_DA_TELA = {"/calor": "/radar", "/meta": "/treino"}      # telas que ficam dentro de outra entrada do menu
ABAS_DA_TELA = {"/radar": [("/radar", "Onde mato e morro"), ("/calor", "Mapa de calor")],
                "/calor": [("/radar", "Onde mato e morro"), ("/calor", "Mapa de calor")],
                "/treino": [("/treino", "Plano de treino"), ("/meta", "Meta")],
                "/meta": [("/treino", "Plano de treino"), ("/meta", "Meta")]}


def _abas_da_tela(ativo):
    itens = ABAS_DA_TELA.get(ativo)
    if not itens:
        return ""
    return "<nav class='abas' aria-label='Seções'>" + "".join(
        f"<a href='{h}' class='{'on' if h == ativo else ''}'{' aria-current=page' if h == ativo else ''}>{esc(n)}</a>" for h, n in itens) + "</nav>"


def _indice_de_secoes(corpo):
    """Ajustes tem muitas secoes: poe um indice de atalhos no topo e ids nos titulos."""
    nomes = []

    def marca(m):
        txt = re.sub(r"<[^>]+>", "", m.group(1)).strip()
        slug = "s-" + re.sub(r"[^a-z0-9]+", "-", txt.lower().encode("ascii", "ignore").decode() or "x").strip("-")
        nomes.append((slug, txt))
        return f"<h2 id='{slug}'>{m.group(1)}</h2>"
    novo = re.sub(r"<h2>(.*?)</h2>", marca, corpo)
    if len(nomes) < 4:
        return corpo
    chips = "<nav class='abas chips' aria-label='Ir para'>" + "".join(f"<a href='#{sl}'>{esc(t)}</a>" for sl, t in nomes) + "</nav>"
    return chips + novo


JS = """
try{if(localStorage.getItem('menu')==='c')document.documentElement.classList.add('c')}catch(e){}
function temaGet(){try{return localStorage.getItem('tema')||'auto'}catch(e){return'auto'}}
function temaAplica(t){var r=document.documentElement;if(t==='light'||t==='dark')r.setAttribute('data-theme',t);else r.removeAttribute('data-theme');
var f=document.querySelector('iframe');try{if(f&&f.contentWindow)f.contentWindow.postMessage({cs2tema:t},'*')}catch(e){}
var I=function(d){return '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">'+d+'</svg>'};
var g={auto:[I('<circle cx="12" cy="12" r="8"/><path d="M12 4v16" /><path d="M12 4a8 8 0 0 1 0 16z" fill="currentColor"/>'),'Tema: automático'],light:[I('<circle cx="12" cy="12" r="4"/><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6l1.4 1.4M17 17l1.4 1.4M5.6 18.4 7 17M17 7l1.4-1.4"/>'),'Tema: claro'],dark:[I('<path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z"/>'),'Tema: escuro']}[t]||['','Tema'];
var b=document.getElementById('tema');if(b){b.querySelector('.ti').innerHTML=g[0];b.querySelector('.txt').textContent=g[1];b.title=g[1]+' (clique para trocar)'}
document.querySelectorAll('.tsel button').forEach(function(x){x.classList.toggle('on',x.dataset.t===t)})}
function tema(n){if(!n){var o=['auto','light','dark'];n=o[(o.indexOf(temaGet())+1)%3]}try{localStorage.setItem('tema',n)}catch(e){}temaAplica(n)}
temaAplica(temaGet());document.addEventListener('DOMContentLoaded',function(){temaAplica(temaGet())});
function ajustaMax(){var m=(window.outerWidth>=screen.availWidth-2&&window.outerHeight>=screen.availHeight-2)||!!document.fullscreenElement;document.documentElement.classList.toggle('max',m)}
window.addEventListener('resize',ajustaMax);document.addEventListener('DOMContentLoaded',ajustaMax);
function menuAuto(){var c=innerWidth<1120;try{c=c||localStorage.getItem('menu')==='c'}catch(e){}document.body.classList.toggle('compacto',c)}
window.addEventListener('resize',menuAuto);
function alterna(){var c=!document.body.classList.contains('compacto');try{localStorage.setItem('menu',c?'c':'e')}catch(e){}document.body.classList.toggle('compacto',c||innerWidth<1120)}
function copia(b){var t=b.dataset.c,o=b.textContent;function ok(){b.textContent='Copiado ✔';setTimeout(function(){b.textContent=o},1500)}try{navigator.clipboard.writeText(t).then(ok,function(){fb()})}catch(e){fb()}function fb(){var x=document.createElement('textarea');x.value=t;document.body.appendChild(x);x.select();try{document.execCommand('copy');ok()}catch(e){}document.body.removeChild(x)}}
function api(f,a){try{var p=window.pywebview&&window.pywebview.api;if(p&&p[f])return a===undefined?p[f]():p[f](a)}catch(e){}}
function tbMax(){api('alternar')}
window.addEventListener('message',function(e){var f=document.querySelector('iframe');if(f&&e.source===f.contentWindow&&e.data&&e.data.cs2h){f.style.height=Math.max(300,e.data.cs2h+8)+'px'}});
function grip(b){return function(e){if(e.button===0){e.preventDefault();api('redimensionar',b)}}}
document.addEventListener('DOMContentLoaded',function(){document.querySelectorAll('.gr').forEach(function(g){g.addEventListener('mousedown',grip(g.dataset.b))});
var t=document.querySelector('.dragr');if(t){t.addEventListener('dblclick',tbMax);t.addEventListener('mousedown',function(e){if(e.button===0){e.preventDefault();api('arrastar')}})}});
document.addEventListener('keydown',function(e){if(e.key==='F11'){e.preventDefault();api('tela_cheia')}else if(e.key==='Escape'&&document.documentElement.classList.contains('fx')&&window.outerHeight>=screen.height-2){api('tela_cheia')}});
document.addEventListener('click',function(e){var a=e.target.closest&&e.target.closest('a[target=_blank]');if(a){e.preventDefault();fetch('/abrir?u='+encodeURIComponent(a.href))}});
var PAL=[];
function palAbre(){var p=document.getElementById('pal');if(!p)return;p.classList.add('on');var i=p.querySelector('input');i.value='';palLista('');i.focus()}
function palFecha(){var p=document.getElementById('pal');if(p)p.classList.remove('on')}
function palLista(t){t=t.toLowerCase();var ul=document.querySelector('#pal ul');ul.innerHTML='';var n=0;PAL.forEach(function(x){if(t&&(x[1]+' '+x[2]).toLowerCase().indexOf(t)<0)return;if(n++>9)return;var li=document.createElement('li');if(n===1)li.className='sel';li.innerHTML='<a href="'+x[0]+'"></a>';var a=li.firstChild;a.textContent=x[1];var s=document.createElement('small');s.textContent=x[2];a.appendChild(s);ul.appendChild(li)});if(!n){ul.innerHTML='<li class="vazio" style="padding:10px 14px">Nada encontrado.</li>'}}
document.addEventListener('keydown',function(e){var t=e.target.tagName,dig=(t==='INPUT'||t==='TEXTAREA'||t==='SELECT');if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){e.preventDefault();palAbre();return}
if(e.key==='/'&&!dig){e.preventDefault();palAbre();return}if(e.key==='Escape')palFecha();
var p=document.getElementById('pal');if(!p||!p.classList.contains('on'))return;var li=[].slice.call(p.querySelectorAll('li:not(.vazio)')),s=p.querySelector('li.sel'),k=li.indexOf(s);
if(e.key==='ArrowDown'||e.key==='ArrowUp'){e.preventDefault();if(s)s.classList.remove('sel');k=Math.max(0,Math.min(li.length-1,k+(e.key==='ArrowDown'?1:-1)));if(li[k])li[k].classList.add('sel')}
if(e.key==='Enter'){var a=(s||li[0]);if(a){e.preventDefault();location.href=a.firstChild.getAttribute('href')}}});
document.addEventListener('input',function(e){if(e.target.closest&&e.target.closest('#pal'))palLista(e.target.value)});
document.addEventListener('click',function(e){if(e.target.id==='pal')palFecha()});
document.addEventListener('DOMContentLoaded',menuAuto);
"""


def _paleta_html():
    itens = [[h, n, AJUDA_PAGINAS.get(h, "")] for h, n in NAV + NAV_RODAPE]
    itens.append(["/glossario", "Glossário", "O que significa cada termo e número"])
    dados = json.dumps(itens, ensure_ascii=False).replace("</", "<\\/")
    return (f"<div id='pal' role='dialog' aria-modal='true' aria-label='Ir para...'><div class='cx'>"
            "<input type='text' placeholder='Ir para… (digite o nome de uma página)' aria-label='Buscar página'><ul></ul></div></div>"
            f"<script>PAL={dados}</script>")


def pagina(titulo, corpo, ativo="/", refresh=None):
    if not refresh and E.dl and E.dl.get("estado") == "baixando":
        refresh = 2
    meta = f'<meta http-equiv="refresh" content="{refresh}">' if refresh else ""
    def item(h, n, ativo=ativo):
        cls = "item on" if (h == ativo or (h != "/" and ativo.startswith(h))) else "item"
        dica_nav = esc(n + ": " + AJUDA_PAGINAS.get(h, ""))
        bol = '<i class="bol"></i>' if (h == "/ajustes" and E.update) else ""
        return f'<a href="{h}" class="{cls}" title="{dica_nav}"{" aria-current=page" if "on" in cls.split() else ""}>{ICONES.get(h, "")}{bol}<span class="txt">{esc(n)}</span></a>'
    ativo_menu = GRUPO_DA_TELA.get(ativo, ativo)
    links = ""
    for rotulo, itens in NAV_GRUPOS:
        links += f"<div class='gl'><span class='txt'>{esc(rotulo)}</span></div>" if rotulo else ""
        links += "".join(item(h, n, ativo_menu) for h, n in itens)
    rodape = "".join(item(h, n, ativo) for h, n in NAV_RODAPE)
    msg = ""
    if E.update and ativo != "/ajustes":     # nos Ajustes a caixa de atualizacao ja aparece completa
        u = E.update
        notas = f"<div class='expl'>{esc(u['notas'])}</div>" if u.get("notas") else ""
        msg += (f"<div class='aviso'>🔔 <b>Nova versão {esc(u['versao'])} disponível</b> (você está na {esc(VERSAO)}). "
                f"{_bloco_baixar()} "
                f"<a href='{esc(u['url'])}' target='_blank' rel='noopener'>ver novidades</a>{notas}"
                "<div class='expl'>A atualização fecha o CS2 Coach, instala a versão nova e abre de novo. Seus dados são mantidos.</div></div>")
    with E.lock:
        if E.queda and not E.mensagem:
            E.mensagem = (f"O programa tinha fechado sem avisar na última vez (sessão de {esc(E.queda)}). "
                          "Se isso se repetir, abra <a href='/diagnostico'>o relatório de diagnóstico</a> e envie para o desenvolvedor.")
            E.queda = None
        if E.mensagem:
            msg = f'<div class="aviso">{E.mensagem}</div>'
            E.mensagem = None
    ver_html = (f'<a class="ver novo" href="/ajustes" title="Atualizar em Ajustes">⬆ Nova versão {esc(E.update["versao"])}</a>'
                if E.update else f'<div class="ver">Versão {esc(VERSAO)}</div>')
    fx = bool(E.moldura)
    barra = ""
    if fx:
        barra = ('<div class="dragr"></div><div id="tb">'
                 '<button onclick="api(\'minimizar\')" title="Minimizar"><svg viewBox="0 0 10 10"><path d="M0 5h10"/></svg></button>'
                 '<button onclick="tbMax()" title="Maximizar"><svg viewBox="0 0 10 10"><rect x="0.6" y="0.6" width="8.8" height="8.8" rx="1"/></svg></button>'
                 '<button class="x" onclick="api(\'fechar\')" title="Fechar"><svg viewBox="0 0 10 10"><path d="M0.5 0.5l9 9M9.5 0.5l-9 9"/></svg></button></div>'
                 + "".join(f'<div class="gr {b}" data-b="{b}"></div>' for b in ("l", "r", "t", "b", "tl", "tr", "bl", "br")))
    return (f'<!doctype html><html lang="pt-BR"{" class=fx" if fx else ""}><head><meta charset="utf-8">{meta}'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(titulo)} · CS2 Coach</title>'
            f'<style>{CSS}</style><script>var TK="{E.token}";{JS}</script></head><body><a class="pular" href="#conteudo">Pular para o conteúdo</a>{barra}'
            f'<aside class="side"><button class="menu" onclick="alterna()" title="Recolher/expandir menu" aria-label="Menu">'
            f'<svg viewBox="0 0 24 24"><path d="M4 7h16M4 12h16M4 17h16"/></svg></button>'
            f'<div class="marca">{LOGO}<div><b>CS2 Coach</b><small>Hub</small></div></div>{links}<div class="esp"></div>'
            f'<div class="sep"></div><button class="temab" id="tema" onclick="tema()" title="Trocar tema"><span class="ti"></span><span class="txt">Tema</span></button>{rodape}{ver_html}</aside>'
            f'<main id="conteudo"><div class="wrap">{msg}{_abas_da_tela(ativo)}{_indice_de_secoes(corpo) if ativo == "/ajustes" else corpo}</div></main>{_paleta_html()}</body></html>')


def form_post(acao, campos="", botao="Enviar", classe="", confirmar=None):
    c = f' onsubmit="return confirm(\'{esc(confirmar)}\')"' if confirmar else ""
    return (f'<form method="post" action="/acao/{acao}" class="inline"{c}><input type="hidden" name="t" value="{E.token}">'
            f'{campos}<button class="{classe}">{esc(botao)}</button></form>')


# --------------------------------------------------------------------------
# Dados do usuario
# --------------------------------------------------------------------------
def steam_do_usuario():
    return armazem.ajuste_get("meu_steamid") or config_cs.detectar_steamid()


def escopo():
    """SteamID usado nos filtros (cai para 'todos' se o ID salvo nao tem partidas)."""
    sid = steam_do_usuario()
    if sid and armazem.listar_partidas(steamid=sid, limite=1):
        return sid
    return None


def ajustes_config():
    a = armazem.ajustes_todos()
    return {"dpi": a.get("dpi"), "hz": a.get("hz"), "sens": a.get("sens")}


# --------------------------------------------------------------------------
# Tabelas reutilizaveis
# --------------------------------------------------------------------------
# armas parecidas que reaproveitam o desenho de outra
ICONE_ALIAS = {"molotov": "inferno", "usp": "usp_silencer", "p2000": "hkp2000"}


def icone_arma(arma, altura=26):
    a = armas_mod.norm_arma(arma)
    if icones.nome_png_valido(a) and (armazem.PASTA_DADOS / "armas_img" / f"{a}.png").exists():
        return f'<img class="icimg" src="/img/arma/{a}.png" alt="{esc(a)}">'      # imagem que o usuario colocou
    inc = icones.arquivo_incluido(ICONE_ALIAS.get(a, a))
    if inc:
        larg, alt = icones.tamanho_png(inc)
        nome = inc.stem
        return (f'<span class="icmask" role="img" aria-label="{esc(a)}" style="height:{altura}px;aspect-ratio:{larg}/{alt};'
                f'--m:url(/img/arma/{nome}.png)"></span>')
    return icones.svg_arma(a, altura)


def tabela_armas(itens, com_partidas=False, links=False):
    visiveis = [a for a in itens if a.get("tiros") or a.get("dano") or a.get("kills")]
    if not visiveis:
        return '<div class="vazio">Nenhuma arma registrada.</div>'
    mx = max((a.get("dano") or 0) for a in visiveis) or 1
    cab = ("<tr><th>Arma</th>" + ("<th>Partidas</th>" if com_partidas else "")
           + "<th>Dano</th><th></th><th>Tiros</th><th>Tiros que acertam</th><th>Dano/tiro</th><th>Kills</th>"
             "<th>HS dos acertos</th><th>Dist. média</th><th>Nota</th></tr>")
    linhas = ""
    for a in visiveis:
        fogo = a.get("tipo") == "arma"
        nome = esc(a["nome"] or a["arma"])
        ic = icone_arma(a["arma"])
        if links and fogo:
            nome = f'<a href="/arma/{quote(a["arma"])}">{nome}</a>'
        peq = ""
        if a.get("amostra_pequena"):
            if (a.get("tiros_demo") or 0) == 0 and (a.get("tiros_ao_vivo") or 0) > 0:
                peq = ' <span class="pill live" title="só veio do painel ao vivo: sem acertos nem dano. Analise a demo para completar.">só ao vivo</span>'
            else:
                peq = ' <span class="pill" title="menos de 40 tiros em demos: sem nota">poucos tiros</span>'
        vivo_t = f' <small class="sub" title="tiros vindos do painel ao vivo">(+{a["tiros_ao_vivo"]} ao vivo)</small>' if a.get("tiros_ao_vivo") else ""
        vivo_k = f' <small class="sub" title="kills vindas do painel ao vivo">(+{a["kills_ao_vivo"]})</small>' if a.get("kills_ao_vivo") else ""
        nota = "—" if a.get("nota") is None else f'{a["nota"]:.0f}{barra(a["nota"], "#4cd68a")}'
        linhas += (f"<tr><td style='white-space:nowrap'>{ic}{nome}{peq}</td>" + (f"<td>{a.get('partidas', '')}</td>" if com_partidas else "")
                   + f"<td>{a.get('dano') or 0}</td><td>{barra(100.0 * (a.get('dano') or 0) / mx)}</td>"
                   f"<td>{((a.get('tiros') or 0) if a.get('tipo') != 'utilidade' else '—')}{vivo_t if a.get('tipo') != 'utilidade' else ''}</td>"
                   f"<td>{fmt(a.get('precisao')) if fogo else '—'}</td>"
                   f"<td>{fmt(a.get('dano_por_tiro'), '', 1) if fogo else '—'}</td><td>{a.get('kills') or 0}{vivo_k}</td>"
                   f"<td>{fmt(a.get('hs_pct')) if fogo else '—'}</td><td>{fmt(a.get('dist_media_m'), ' m')}</td>"
                   f"<td>{nota}</td></tr>")
    return "<table>" + cab + linhas + "</table>"


def _celula_pontuacao(p):
    if not p or not p.get("valor"):
        return "<span class='nota'>—</span>"
    if p["tipo"] == "premier":
        return _selo_rating(p["valor"], False) + (" " + _sinal(p.get("delta")) if p.get("delta") is not None else "")
    return _selo_rank(p["valor"])


def _pont_por_partida(sid):
    return {r["id"]: (r.get("res") or {}).get("pontuacao") for r in armazem.resultados(sid)}


def tabela_partidas(partidas, acoes=True, pont=None):
    pont = pont or {}
    if not partidas:
        return '<div class="vazio">Nenhuma partida analisada ainda. Baixe a demo de uma partida no CS2 (Seu perfil → Partidas) e use <a href="/analisar">Analisar demos</a>: o Hub também analisa sozinho as demos novas da sua pasta.</div>'
    cron, mm = armazem.configs_cronologicas(), armazem.momentos_partidas()
    cfg_de = {p["id"]: armazem.escolher_config(cron, (mm.get(p["id"]) or {}).get("momento")) for p in partidas}
    ordem = sorted(partidas, key=lambda p: ((mm.get(p["id"]) or {}).get("momento") or "", p["id"]))
    mudou = {}
    for a, b in zip(ordem, ordem[1:]):
        ca, cb = cfg_de[a["id"]], cfg_de[b["id"]]
        mudou[b["id"]] = bool(ca and cb and ca["id"] != cb["id"] and config_cs.diferencas(ca, cb))
    cab = ("<tr><th>Data</th><th>Mapa</th><th>Demo</th><th>K/D</th><th>ADR</th><th>HS%</th><th>Rounds</th><th>Pontuação</th><th>Configuração</th>"
           + ("<th></th>" if acoes else "") + "</tr>")
    linhas = ""
    for p in partidas:
        extra = ""
        if acoes:
            extra = (f'<td><a class="btn sec" href="/partida/{p["id"]}">Abrir</a> '
                     + form_post("excluir-partida", f'<input type="hidden" name="id" value="{p["id"]}">', "Excluir",
                                 "perigo", "Excluir esta partida do Hub? A demo original não é apagada.") + "</td>")
        linhas += (f'<tr><td>{data_br(p["data_demo"])}</td><td>{esc(p["mapa"] or "—")}</td>'
                   f'<td><a href="/partida/{p["id"]}">{esc(p["demo"] or "")}</a></td>'
                   f'<td>{p["kills"]}/{p["mortes"]} ({p["kd"]})</td><td>{fmt(p["adr"], "", 0)}</td>'
                   f'<td>{fmt(p["hs"])}</td><td>{p["rounds"]}</td>'
                   f'<td>{_celula_pontuacao(pont.get(p["id"]))}</td>'
                   f'<td class="sub">{cfg_curta(cfg_de[p["id"]])}'
                   + (' <span class="pill dados" title="a configuração mudou em relação à partida anterior">mudou</span>' if mudou.get(p["id"]) else "")
                   + f'</td>{extra}</tr>')
    return "<table>" + cab + linhas + "</table>"


def lista_dicas(dicas):
    out = ""
    for d in dicas:
        out += (f"<div class='dica p{d.get('prioridade', 3)}'><h3>{esc(d['titulo'])}</h3>"
                f"<p class='sub'>{esc(d['evidencia'])}</p><p><b>O que treinar:</b> {esc(d['acao'])}</p></div>")
    return out


# --------------------------------------------------------------------------
# Paginas
# --------------------------------------------------------------------------
def sincronizar_sessoes():
    """Traz para o banco as sessões ao vivo salvas em dados/sessoes (e liga as que têm demo)."""
    with contextlib.suppress(Exception):
        armazem.importar_sessoes(armazem.PASTA_DADOS / "sessoes")


GLOSSARIO = [
    ("K/D", "Kills divididas por mortes. 1,00 = matou tanto quanto morreu (a média no Premier é cerca de 1,0). Acima de 1,1 é bom; abaixo de 0,9, você morre bem mais do que mata."),
    ("ADR", "Dano médio por round (Average Damage per Round). É o dano que você causa por round, mesmo sem matar. A média dos jogadores de Premier é cerca de 80; acima de 85 é bom e acima de 100 é muito forte."),
    ("Headshot (HS)", "Tiro na cabeça. A % de headshot nas kills mostra quantas das suas kills terminaram com tiro na cabeça."),
    ("Duelo de abertura", "O primeiro duelo do round (quem mata primeiro). Ganhar a abertura dá vantagem numérica ao seu time."),
    ("Nota de impacto", "Nota de 0 a 100 de cada round, criada por este programa: soma dano, kills, abertura, ajuda do utilitário, vantagem numérica e se o round foi ganho."),
    ("Momentos para rever", "Lances em que algo deu errado (morrer sem atirar, rajada longa sem kill, morrer cego). Cada um traz o comando para abrir a demo no ponto exato."),
    ("Spray / rajada longa", "Segurar o botão de tiro por muitas balas seguidas. Em distância, o rifle perde precisão: o melhor é tap (1 tiro) ou rajadas curtas."),
    ("Counter-strafe", "Parar de verdade antes de atirar (tocar a tecla contrária ao movimento) para o tiro sair preciso."),
    ("Tempo para matar (TTK)", "Tempo entre o primeiro acerto e a kill. Quanto menor, melhor."),
    ("Morte sem atirar", "Você morreu sem dar nenhum tiro. Costuma indicar mira fora da altura da cabeça, entrada sem informação ou peek mal feito."),
    ("Tilt", "Perder o controle emocional depois de erros ou derrotas, jogando pior. O programa avisa quando percebe uma sequência ruim."),
    ("Meta pessoal", "Um único foco (por exemplo, acertar mais o rifle parado) que o Hub acompanha a partir do dia em que você o escolhe."),
    ("Mapa de mortes", "Radar do mapa com os pontos onde você matou e morreu, para ver os lugares que mais te custam rounds."),
]
AJUDA_PAGINAS = {
    "/": "Resumo de como você está jogando",
    "/partidas": "Lista das partidas analisadas; abra uma para ver o detalhe",
    "/armas": "Dano, precisão e nota de cada arma",
    "/evolucao": "Como suas médias mudam ao longo do tempo",
    "/radar": "Onde você mais mata e morre, no mapa",
    "/calor": "Por onde você e seu time andam e morrem (replays)",
    "/rever": "Lances com erro, com o comando para ver a demo",
    "/treino": "O que treinar hoje, em tarefas curtas",
    "/meta": "Escolha um foco e acompanhe só ele",
    "/inventario": "Seu inventário de skins e quanto vale",
    "/feedback": "Reportar um problema ou sugerir uma melhoria",
    "/ao-vivo": "Painel com avisos durante a partida",
    "/configuracoes": "O que está configurado no CS2 e dicas de ajuste",
    "/analisar": "Importar e analisar demos",
    "/ajustes": "Pastas, conta, DPI e outras opções",
}


def pg_glossario():
    itens = "".join(f"<dt>{esc(t)}</dt><dd>{esc(d)}</dd>" for t, d in GLOSSARIO)
    return pagina("Glossário", "<h1>O que significam esses termos?</h1><div class='sub'>Explicações curtas, sem jargão.</div>"
                  f"<dl class='glos'>{itens}</dl><p><a href='/'>← Voltar ao início</a></p>", "/")


def _semaforo(chave, v):
    """(classe, texto curto) para K/D, ADR e HS. Limites aproximados, so para orientar."""
    if v is None:
        return "", ""
    lim = {"kd": (1.1, 0.9, ""), "adr": (85, 70, ""), "hs": (45, 35, "")}[chave]
    cls = "bom" if v >= lim[0] else "ok" if v >= lim[1] else "ruim"
    return cls, {"bom": "bom", "ok": "na média", "ruim": "abaixo do ideal"}[cls]


def resumo_simples(hist, todos):
    """Painel 'Em resumo' da pagina inicial: como esta indo, o que vai bem, o que melhorar e o proximo passo."""
    rec = hist[-5:]

    def m(ch):
        v = [h[ch] for h in rec if isinstance(h.get(ch), (int, float))]
        return sum(v) / len(v) if v else None
    kd, adr = m("kd"), m("adr")
    linhas = []
    ck, tk = _semaforo("kd", kd)
    ca, ta = _semaforo("adr", adr)
    ic = {"bom": "🟢", "ok": "🟡", "ruim": "🔴"}
    if kd is not None:
        linhas.append(f"<li><i>{ic.get(ck, '•')}</i><span>Nas últimas {len(rec)} partidas você matou <b>{kd:.2f}</b> vez(es) para cada morte "
                      f"(K/D) — {tk}.</span></li>")
    if adr is not None:
        linhas.append(f"<li><i>{ic.get(ca, '•')}</i><span>Você causa <b>{adr:.0f}</b> de dano por round (ADR) — {ta}.</span></li>")
    forte = fraco = None
    try:
        recentes = todos[-10:]
        pts = []
        for ch, cfg in metricas_mod.FRACOS.items():
            vs = [x for x in (metricas_mod.valor(r["res"], ch) for r in recentes) if x is not None]
            if len(vs) >= 3:
                v = sum(vs) / len(vs)
                pts.append((metricas_mod._gravidade(ch, v), ch, v))
        pts.sort()
        if pts and pts[0][0] < 0.85:
            ch = pts[0][1]
            forte = f"{metricas_mod.METRICAS[ch][0]}"
        if pts and pts[-1][0] > 1.0:
            ch = pts[-1][1]
            fraco = (ch, metricas_mod.FRACOS[ch])
    except Exception:
        pass
    if forte:
        linhas.append(f"<li><i>💪</i><span>Ponto forte: <b>{esc(forte)}</b> está dentro do que se espera (bom sinal).</span></li>")
    passo = ""
    if fraco:
        ch, cfg = fraco
        v = [x for x in (metricas_mod.valor(r["res"], ch) for r in todos[-10:]) if x is not None]
        vv = sum(v) / len(v)
        linhas.append(f"<li><i>🎯</i><span>Para melhorar: <b>{esc(cfg['titulo'])}</b>. {esc(cfg['motivo'].format(v=vv, lim=cfg['limite']))}</span></li>")
        passo = (f"<div class='passo'><b>Próximo passo:</b> treine {cfg['minutos']} min em {esc(cfg['mapa'])} (<a href='/treino'>ver plano de hoje</a>) "
                 "ou <a href='/meta'>transforme isso numa meta</a>.</div>")
    else:
        passo = "<div class='passo'><b>Próximo passo:</b> veja os <a href='/rever'>momentos para rever</a> da sua última partida.</div>"
    if not linhas:
        return ""
    return (f"<div class='resumo'><h3>Em resumo</h3><ul>{''.join(linhas)}</ul>{passo}"
            "<div class='nota' style='margin-top:8px'>Não entendeu algum termo? <a href='/glossario'>Veja o glossário</a>.</div></div>")


def primeiros_passos():
    """Lista de passos com marca de feito; so aparece enquanto falta algo."""
    sid = steam_do_usuario()
    pastas = pastas_de_demos()
    try:
        tem_demo = bool(armazem.historico(sid)) if sid else False
    except Exception:
        tem_demo = False
    passos = [
        (bool(sid), "Informar o seu SteamID", "O Hub tenta achar sozinho. Se não achou, digite em <a href='/ajustes'>Ajustes</a> (aparece no seu perfil da Steam)."),
        (bool(pastas), "Apontar a pasta das demos", "Em <a href='/analisar'>Analisar demos</a>. No CS2: Seu perfil → Partidas → Baixar a demo da partida."),
        (tem_demo, "Analisar a primeira demo", "O Hub analisa sozinho as demos novas; ou clique em Analisar em <a href='/analisar'>Analisar demos</a>."),
        (False, "Deixar o painel ao vivo pronto (opcional)", "Em <a href='/ao-vivo'>Ao vivo</a>, instale a conexão com o jogo uma vez e reinicie o CS2."),
    ]
    lis = "".join(f"<li class='{'feito' if f else ''}'><span class='chk-p' aria-hidden='true'>{'✔' if f else '○'}</span>"
                  f"<div><b>{t}</b><div class='sub'>{d}</div></div></li>" for f, t, d in passos)
    return f"<div class='dica p3 passos'><h3>Primeiros passos</h3><ol class='lp'>{lis}</ol></div>"


def resumo_semanal_html(sid):
    try:
        r = semanal_mod.resumo(armazem.resultados(sid))
    except Exception:
        return ""
    if not r:
        return ""

    def li(it, bom):
        sinal = "+" if it["delta"] > 0 else ""
        return (f"<li><b>{esc(it['rotulo'])}</b>: {it['antes']:g}{esc(it['sufixo'])} → {it['agora']:g}{esc(it['sufixo'])} "
                f"<span class='{'rv' if bom else 'rd'}'>({sinal}{it['delta']}%)</span></li>")
    col_m = "".join(li(i, True) for i in r["melhorou"]) or "<li class='nota'>Nada mudou para melhor de forma clara.</li>"
    col_p = "".join(li(i, False) for i in r["piorou"]) or "<li class='nota'>Nada piorou de forma clara.</li>"
    base = (f"Comparado com {r['base']}." if r["tem_base"] else "Ainda não há semana anterior para comparar: jogue mais para ver a evolução.")
    cab = (f"{r['partidas']} partida(s) nos últimos 7 dias"
           + (f" · K/D médio {r['kd']:.2f}" if r["kd"] is not None else "") + (f" · ADR {r['adr']:.0f}" if r["adr"] is not None else ""))
    foco = (f"<p><b>Foco para a próxima semana:</b> {esc(r['foco'])}. Veja em <a href='/meta'>Meta</a> para acompanhar só isso.</p>" if r["foco"] else "")
    return (f"<div class='resumo'><h3>Sua semana</h3><p class='sub'>{esc(cab)}. {esc(base)}</p>"
            + (f"<div class='grid2'><div><b>Melhorou</b><ul class='alerta-lista'>{col_m}</ul></div>"
               f"<div><b>Piorou</b><ul class='alerta-lista'>{col_p}</ul></div></div>" if r["tem_base"] else "") + foco + "</div>")


def pg_inicio():
    sincronizar_sessoes()
    sid = escopo()
    hist = armazem.historico(sid)
    if not hist and not armazem.contar_sessoes_sem_demo():
        corpo = ("<h1>Bem-vindo ao Hub</h1><p class='sub'>Aqui fica tudo que o CS2 Coach analisa, guardado só no seu computador.</p>"
                 + primeiros_passos() + banner_auto())
        return pagina("Visão geral", corpo, "/")

    def media(chave):
        v = [h[chave] for h in hist if isinstance(h.get(chave), (int, float))]
        return sum(v) / len(v) if v else None

    def tendencia(chave, casas=1):
        v = [h[chave] for h in hist if isinstance(h.get(chave), (int, float))]
        if len(v) < 6:
            return ""
        a, b = sum(v[-5:]) / 5, sum(v[-10:-5]) / len(v[-10:-5])
        dif = a - b
        cls = "up" if dif > 0 else "down" if dif < 0 else ""
        return f' <small class="{cls}">{"▲" if dif > 0 else "▼" if dif < 0 else "•"} {abs(dif):.{casas}f} vs 5 anteriores</small>'

    def pontos(chave):
        return [(f"{data_br(h.get('data_demo'))[:5]} {h.get('mapa', '')}", h.get(chave)) for h in hist]

    cards = ("<div class='cards'>"
             f"<div class='card'><b>{len(hist)}</b><span>Partidas com demo</span></div>"
             + (f"<div class='card'><b>{armazem.contar_sessoes_sem_demo()}</b><span>Sessões ao vivo sem demo (<a href='/ao-vivo'>ver</a>)</span></div>"
                if armazem.contar_sessoes_sem_demo() else "") +
             f"<div class='card'><b><i class='sem {_semaforo('kd', media('kd'))[0]}'></i>{fmt(media('kd'), '', 2)}</b><span>K/D médio{tendencia('kd', 2)}</span><em>kills ÷ mortes · acima de 1 é bom</em></div>"
             f"<div class='card'><b><i class='sem {_semaforo('adr', media('adr'))[0]}'></i>{fmt(media('adr'), '', 0)}</b><span>Dano por round (ADR){tendencia('adr', 0)}</span><em>média do Premier ≈ 80 · acima de 85 é bom</em></div>"
             f"<div class='card'><b><i class='sem {_semaforo('hs', media('hs'))[0]}'></i>{fmt(media('hs'))}</b><span>Headshot nas kills{tendencia('hs', 0)}</span><em>média do Premier ≈ 40% · acima de 45% é bom</em></div></div>")
    meta_h = ""
    _m = _meta_carregar()
    if _m:
        _a = metricas_mod.avaliar_meta(_m, armazem.resultados(sid))
        _t = ("sem partidas novas ainda" if _a["atual"] is None else
              f"agora {_a['atual']:g}{_a['sufixo']} → meta {_a['alvo']:g}{_a['sufixo']}" + (" 🎯" if _a["bateu"] else ""))
        meta_h = (f"<div class='card'><b style='font-size:15px'>{esc(_a['rotulo'])}</b><span>Meta: {esc(_t)} · "
                  "<a href='/meta'>ver</a></span></div>")
    else:
        meta_h = "<div class='card'><b style='font-size:15px'>Sem meta</b><span><a href='/meta'>Escolher um foco</a></span></div>"
    cards = cards.replace("</div></div>", "</div>" + meta_h + "</div>", 1) if cards.endswith("</div></div>") else cards
    graficos = ("<div class='grid2'>" + grafico_linha(pontos("adr"), "Dano por round (ADR)", "", "#4cc2ff")
                + grafico_linha(pontos("kd"), "K/D (kills ÷ mortes)", "", "#4cd68a", 2)
                + grafico_linha(pontos("hs"), "% de kills com headshot", "%", "#ffc857")
                + grafico_linha(pontos("rifle_acerto_parado"), "Rifle: % de rajadas que acertam quando você está parado", "%", "#c792ea")
                + "</div>")

    rk = armas_mod.ranking(armazem.armas_agregadas(sid))
    fogo = [a for a in rk if a.get("tipo") == "arma" and (a.get("tiros") or 0) > 0]
    com_nota = [a for a in fogo if a["nota"] is not None]
    top = armas_mod.ordenar(com_nota, "nota")[:3] if com_nota else armas_mod.ordenar(fogo, "dano")[:3]
    topo = ""
    if top:
        itens = "".join(
            f"<div class='card'><b>{esc(a['nome'])}</b><span>"
            + (f"nota {a['nota']:.0f}" if a["nota"] is not None else "mais dano")
            + f" · {a['dano']} de dano · {a['kills']} kills</span></div>" for a in top)
        topo = (f"<h2>Suas melhores armas</h2><div class='cards'>{itens}</div>"
                "<p class='nota'><a href='/armas'>Ver o ranking completo e o dano por arma →</a></p>")

    rec = armazem.dicas_recorrentes(sid)[:5]
    recorrentes = ""
    if rec:
        recorrentes = "<h2>O que mais se repete nas suas partidas</h2>"
        for r in rec:
            recorrentes += (f"<div class='dica p{r['prioridade']}'><h3>{esc(r['titulo'])} "
                            f"<span class='pill'>{r['vezes']} de {r['total_partidas']} partidas</span></h3>"
                            f"<p class='sub'>{esc(r['evidencia'])}</p><p><b>O que treinar:</b> {esc(r['acao'])}</p></div>")

    cfg = ""
    ult = armazem.ultimas_configs(1)
    if ult:
        tips, _, _ = config_cs.sugestoes(ult[0], ajustes_config(), hist, rk)
        n1 = sum(1 for t in tips if t["prioridade"] == 1)
        cfg = (f"<h2>Configurações</h2><p>Última leitura: {data_br(ult[0]['lido_em'])}. "
               f"{len(tips)} sugestões" + (f" (<b>{n1}</b> prioritárias)" if n1 else "") +
               " · <a href='/configuracoes'>ver detalhes →</a></p>")

    ultimas = "<h2>Últimas partidas</h2>" + tabela_partidas(armazem.listar_partidas(sid, limite=5), acoes=False)
    return pagina("Visão geral", "<h1>Visão geral</h1><div class='sub'>Tudo guardado no seu computador. Esta tela resume como você está jogando.</div>" + banner_auto() + pontuacao_home_html(sid) + resumo_simples(hist, armazem.resultados(sid)) + card_treino_hoje()
                  + resumo_semanal_html(sid) + cards + "<h2>Como você evoluiu</h2><p class='sub'>Cada ponto é uma partida. Linha subindo = você está melhorando. Passe o mouse nos pontos para ver o valor.</p>" + graficos + topo + recorrentes + cfg + ultimas, "/")


def pontuacao_home_html(sid):
    por = pont_mod.serie(armazem.resultados(sid))
    blocos = ""
    for tipo in ("premier", "competitivo", "wingman"):
        lista = [x for x in por.get(tipo, []) if x["valor"] > 0]
        if not lista:
            continue
        ult = lista[-1]
        if tipo == "premier":
            atual = ult.get("depois") or ult["valor"]
            blocos += (f"<div><div class='nota'>Premier · CS Rating</div>{_selo_rating(atual)}</div>"
                       f"<div><div class='nota'>Última partida</div><span class='grande'>{_sinal(ult.get('delta'))}</span></div>")
        else:
            blocos += (f"<div><div class='nota'>{pont_mod.ROTULO[tipo]} · rank</div>{_selo_rank(ult['valor'])}</div>")
    if not blocos:
        return ""
    return f"<div class='pont-home'>{blocos}<a class='btn sec' href='/evolucao' style='margin-left:auto'>Ver histórico</a></div>"


def _trilha_wizard(passo):
    nomes = ["Seu PC", "Equipamento", "Primeira demo"]
    itens = ""
    for i, n in enumerate(nomes, 1):
        cls = "feito" if i < passo else ("atual" if i == passo else "")
        itens += f"<li class='{cls}'><span>{'✔' if i < passo else i}</span>{esc(n)}</li>"
    return f"<ol class='trilha' aria-label='Passos'>{itens}</ol>"


_CSS_TRILHA = ("<style>.trilha{display:flex;gap:8px;list-style:none;padding:0;margin:0 0 18px;flex-wrap:wrap}"
               ".trilha li{display:flex;align-items:center;gap:8px;padding:6px 14px 6px 6px;border-radius:999px;background:var(--card,#fff);"
               "border:1px solid var(--stroke,#ddd);color:var(--mut)}.trilha li span{width:24px;height:24px;border-radius:50%;display:grid;"
               "place-items:center;background:var(--stroke,#ddd);font-size:13px;color:inherit}.trilha li.atual{color:inherit;font-weight:600;"
               "border-color:var(--ac,#0b66c3)}.trilha li.atual span{background:var(--ac,#0b66c3);color:#fff}"
               ".trilha li.feito span{background:var(--ok,#2e9e5b);color:#fff}</style>")


def pg_bem_vindo(passo=1):
    passo = passo if passo in (1, 2, 3) else 1
    aj = armazem.ajustes_todos()
    topo = _CSS_TRILHA + _trilha_wizard(passo)
    if passo == 1:
        libs = config_cs.bibliotecas_steam()
        jogo = config_cs.achar_pasta_jogo_cfg()
        contas = config_cs.achar_userdata()

        def item(ok, titulo, ajuda=""):
            return (f"<div class='{'ok' if ok else 'aviso'}'>{'✔' if ok else '✖'} <b>{esc(titulo)}</b>"
                    + (f"<div class='expl'>{ajuda}</div>" if ajuda else "") + "</div>")
        checks = (item(bool(libs), "Steam encontrado", "" if libs else "Não achei o Steam. Se ele está em outra pasta, o Hub ainda funciona com demos; "
                       "para o ao vivo e a leitura de configurações, informe as pastas em <a href='/ajustes'>Ajustes</a>.")
                  + item(bool(jogo), "CS2 encontrado", "" if jogo else "Não achei a pasta do CS2. Abra o Steam, clique com o botão direito no CS2 &gt; "
                         "Gerenciar &gt; Explorar arquivos locais, e informe a pasta cfg em Ajustes.")
                  + item(bool(contas), "Conta do Steam detectada", "" if contas else "Informe seu SteamID64 abaixo (veja em steamid.io)."))
        if len(contas) > 1:
            conta_html = ("<label>Qual é a sua conta? (este PC tem mais de uma)</label><select name='meu_steamid'>"
                          + "".join(f"<option value='{esc(u['steamid64'])}'" + (" selected" if u["steamid64"] == aj.get("meu_steamid") else "")
                                    + f">Conta {esc(u['conta'])} (SteamID {esc(u['steamid64'])})</option>" for u in contas) + "</select>")
        else:
            atual = aj.get("meu_steamid") or (contas[0]["steamid64"] if contas else "")
            conta_html = (f"<label>Seu SteamID64</label><input type='text' name='meu_steamid' value='{esc(atual)}'>"
                          "<small>É assim que o Hub sabe qual jogador é você dentro das demos.</small>")
        form = (f"<form method='post' action='/acao/wizard'><input type='hidden' name='t' value='{E.token}'>"
                "<input type='hidden' name='passo' value='1'>" + conta_html
                + "<p><button>Continuar</button> " + form_post("pular-wizard", "", "Pular por enquanto", "sec") + "</p></form>")
        corpo = ("<h1>Vamos deixar tudo pronto (1 minuto)</h1><p class='sub'>O CS2 Coach lê as demos das suas partidas e o que o jogo informa, "
                 "e mostra no que melhorar. Tudo fica só no seu computador. Ele <b>não mexe no CS2 nem na memória do jogo</b>: usa apenas "
                 "arquivos de demo e a integração oficial do jogo, então não há risco de VAC.</p>"
                 "<h2>O que eu encontrei</h2>" + checks + "<h2>Quem é você</h2>" + form)
    elif passo == 2:
        try:
            conf = config_cs.ler_configuracoes(aj.get("pasta_cfg_usuario") or None, aj.get("pasta_cfg_jogo") or None)
            r = config_cs.resumo(conf, {})
        except Exception:
            r = {}
        dpi = aj.get("dpi") or "800"
        hz = aj.get("hz") or (str(r["taxa_jogo_hz"]) if r.get("taxa_jogo_hz") else "144")
        sens = aj.get("sens") or (f"{r['sensibilidade']:g}" if r.get("sensibilidade") is not None else "")
        form = (f"<form method='post' action='/acao/wizard'><input type='hidden' name='t' value='{E.token}'>"
                "<input type='hidden' name='passo' value='2'>"
                + f"<label>DPI do mouse</label><input type='text' name='dpi' value='{esc(dpi)}'>"
                  "<small>Aparece no programa do seu mouse. Se não souber, deixe 800 (dá para mudar depois em Ajustes).</small>"
                + f"<label>Taxa de atualização do monitor (Hz)</label><input type='text' name='hz' value='{esc(hz)}'>"
                  "<small>Ex.: 60, 144, 165, 240. No Windows: Configurações &gt; Tela &gt; Opções avançadas.</small>"
                + f"<label>Sensibilidade do jogo</label><input type='text' name='sens' value='{esc(sens)}'>"
                  "<small>Só preencha se o Hub não conseguir ler do jogo.</small>"
                + "<label><input type='checkbox' name='instalar_gsi' value='1' checked style='width:auto'> "
                  "Preparar o painel ao vivo (cria um arquivo de configuração na pasta do CS2; reinicie o CS2 depois)</label>"
                + "<label><input type='checkbox' name='auto_demos' value='1' checked style='width:auto'> "
                  "Analisar sozinho as demos novas que aparecerem na pasta do jogo</label>"
                + "<p><button>Continuar</button> <a class='btn sec' href='/bem-vindo?passo=1'>Voltar</a></p></form>")
        corpo = "<h1>Seu equipamento</h1><p class='sub'>Usado para calcular a sua sensibilidade real e comparar suas mudanças.</p>" + form
    else:
        demos = todas_as_demos()
        with E.lock:
            t = dict(E.tarefa) if E.tarefa else None
        ativa = bool(t and t.get("ativa"))
        try:
            sid = steam_do_usuario()
            tem = bool(armazem.historico(sid)) if sid else False
        except Exception:
            tem = False
        if ativa:
            pct = int(100 * (t["ok"] + t["ja"] + t["erros"]) / max(1, t["total"]))
            estado = (f"<div class='aviso'>Analisando suas demos... {t['ok'] + t['ja'] + t['erros']} de {t['total']} "
                      f"<div class='bar2' style='width:100%;margin-top:6px'><i style='width:{pct}%'></i></div></div>")
        elif tem:
            estado = ("<div class='ok'>✔ <b>Pronto!</b> Já analisei partidas suas. Veja o resultado no Início.</div>")
        elif demos:
            estado = (f"<div class='aviso'>Achei <b>{len(demos)}</b> demo(s) nas pastas do jogo, mas ainda nenhuma foi analisada.</div>"
                      + form_post("analisar-todas", "<input type='hidden' name='volta' value='/bem-vindo?passo=3'>", "Analisar agora"))
        else:
            estado = ("<div class='aviso'>Ainda não encontrei nenhuma demo. É normal na primeira vez: o CS2 só cria o arquivo quando você baixa a partida.</div>"
                      "<ol><li>No CS2, abra <b>Seu perfil &gt; Partidas</b>.</li><li>Escolha a partida e clique em <b>Baixar</b> (seta).</li>"
                      "<li>O Hub percebe o arquivo novo e analisa sozinho (demos de matchmaking ficam disponíveis por pouco tempo).</li></ol>"
                      + form_post("buscar-demos", "<input type='hidden' name='volta' value='/bem-vindo?passo=3'>", "Procurar demos agora", "sec"))
        if t and t.get("erros") and not ativa:
            estado += "<div class='aviso'>Algumas demos deram erro. Detalhes em <a href='/analisar'>Analisar demos</a>.</div>"
        corpo = ("<h1>Sua primeira demo</h1><p class='sub'>Último passo: com uma demo analisada, as telas de evolução, armas e treino já têm o que mostrar.</p>"
                 + estado + "<p style='margin-top:16px'>" + form_post("pular-wizard", "", "Ir para o Início", "" if (tem and not ativa) else "sec")
                 + " <a class='btn sec' href='/bem-vindo?passo=2'>Voltar</a></p>"
                 + "<p class='nota'>Pode concluir agora: o Hub continua vigiando as pastas e analisa as demos novas sozinho.</p>")
        return pagina("Primeiros passos", topo + corpo, "/", refresh=2 if ativa else None)
    return pagina("Primeiros passos", topo + corpo, "/")


def pg_partidas(q):
    mapa = (q.get("mapa") or [""])[0]
    sid = escopo()
    mapas = armazem.mapas_disponiveis(sid)
    opcoes = '<option value="">Todos os mapas</option>' + "".join(
        f'<option value="{esc(m)}"{" selected" if m == mapa else ""}>{esc(m)}</option>' for m in mapas)
    filtro = (f'<form method="get" style="max-width:260px;margin:10px 0"><select name="mapa" onchange="this.form.submit()">'
              f'{opcoes}</select></form>')
    ps = armazem.listar_partidas(sid, mapa or None)
    por_pagina = 30
    try:
        pag = max(1, int((q.get("pagina") or ["1"])[0]))
    except ValueError:
        pag = 1
    total_pag = max(1, -(-len(ps) // por_pagina))
    pag = min(pag, total_pag)
    base = f"/partidas?mapa={quote(mapa)}&pagina=" if mapa else "/partidas?pagina="
    nav = ""
    if total_pag > 1:
        nav = ("<p class='paginacao'>" + (f"<a class='btn sec' href='{base}{pag - 1}'>← Mais novas</a> " if pag > 1 else "")
               + f"<span class='nota'>Página {pag} de {total_pag}</span> "
               + (f"<a class='btn sec' href='{base}{pag + 1}'>Mais antigas →</a>" if pag < total_pag else "") + "</p>")
    visiveis = ps[(pag - 1) * por_pagina: pag * por_pagina]
    return pagina("Partidas", f"<h1>Partidas</h1><div class='sub'>{len(ps)} partida(s) analisada(s)</div>{filtro}"
                  + nav + tabela_partidas(visiveis, pont=_pont_por_partida(sid)) + nav, "/partidas")


def bloco_equipe(res):
    """Jogo em equipe e flashes da partida, em linguagem simples."""
    eq = res.get("equipe")
    if not eq:
        return ("<h2>Jogo em equipe e flashes</h2><div class='vazio'>Esta partida foi analisada antes deste recurso. "
                "Use “Reanalisar” (em Analisar demos) para ver trocas de kill e uso de flash.</div>")
    tr, fl = eq.get("trocas") or {}, eq.get("flash") or {}
    cards = "<div class='cards'>"
    if tr.get("mortes"):
        cards += (f"<div class='card'><b>{fmt(tr.get('pct_trocadas'))}</b><span>Mortes trocadas ({tr['trocadas']} de {tr['mortes']})</span>"
                  "<em>um companheiro matou quem te matou em até 5 s</em></div>")
    cards += (f"<div class='card'><b>{tr.get('kills_de_troca', 0)}</b><span>Kills de troca</span>"
              "<em>você vingou um companheiro</em></div>")
    if fl.get("lancadas"):
        cards += (f"<div class='card'><b>{fmt(fl.get('pct_eficaz'))}</b><span>Flashes que cegaram ({fl['eficazes']} de {fl['lancadas']})</span>"
                  "<em>cegar o inimigo por mais de 1,5 s</em></div>")
        cards += (f"<div class='card'><b>{fl.get('aliados_cegos', 0)}</b><span>Aliados cegados por você</span>"
                  "<em>quanto menos, melhor</em></div>")
    cards += "</div>"
    txt = ("<p class='nota'>Trocar é matar o inimigo que acabou de matar um companheiro. Quando suas mortes são trocadas, o time perde menos rounds. "
           "Uma boa flash cega o inimigo e você entra junto com ela.</p>")
    return "<h2>Jogo em equipe e flashes</h2>" + cards + txt


def _res_cel(v):
    return {"V": "<span class='rv'>Vitória</span>", "D": "<span class='rd'>Derrota</span>"}.get(v, "-")


def bloco_economia(res):
    """Compras round a round: eco, force ou compra cheia, e se o time comprou junto."""
    eco = res.get("economia")
    if not eco:
        return ("<h2>Economia</h2><div class='vazio'>Sem dados de dinheiro nesta partida. Se ela foi analisada antes deste recurso, "
                "use “Reanalisar” em Analisar demos.</div>")
    rs, resumo = eco["rounds"], eco["resumo"]
    nomes = {"pistola": "Pistola", "eco": "Eco", "force": "Force", "cheia": "Compra cheia"}
    cards = "<div class='cards'>" + "".join(
        f"<div class='card'><b>{resumo[k]['rounds']}</b><span>{nomes[k]}</span>"
        f"<em>{(str(resumo[k]['vitorias']) + ' vitória(s) · ' + fmt(resumo[k]['pct_vitoria'])) if resumo[k]['rounds'] else 'nenhum round'}</em></div>"
        for k in ("pistola", "eco", "force", "cheia")) + "</div>"
    maxv = max([r["equip"] for r in rs] + [1])
    linhas = "".join(
        f"<tr><td>{r['round']}</td><td>{r['lado']}</td><td>{nomes[r['tipo']]}</td>"
        f"<td><div class='bar2'><i style='width:{r['equip'] / maxv * 100:.0f}%'></i></div></td><td>${r['equip']}</td>"
        f"<td>{('$' + str(r['time_media'])) if r['time_media'] is not None else '-'}</td><td>${r['saldo_final']}</td>"
        f"<td>{_res_cel(r['resultado'])}</td></tr>"
        for r in rs)
    alertas = ""
    if resumo["cheia_sozinho"]:
        alertas += f"<li>Compra cheia com o time de eco nos rounds {', '.join(map(str, resumo['cheia_sozinho']))}.</li>"
    if resumo["fora_do_time"]:
        alertas += f"<li>Você ficou de fora da compra do time nos rounds {', '.join(map(str, resumo['fora_do_time']))}.</li>"
    if resumo["dinheiro_parado"]:
        alertas += f"<li>Dinheiro parado (${4000}+ e compra pequena) nos rounds {', '.join(map(str, resumo['dinheiro_parado']))}.</li>"
    return ("<h2>Economia</h2>" + cards
            + (f"<ul class='alerta-lista'>{alertas}</ul>" if alertas else "<p class='nota'>Sem desalinhamentos de compra com o time. 👍</p>")
            + "<details><summary>Round a round</summary><table><tr><th>Round</th><th>Lado</th><th>Compra</th><th></th><th>Seu equip.</th>"
              "<th>Média do time</th><th>Sobrou</th><th>Resultado</th></tr>" + linhas + "</table></details>"
            + "<p class='nota'>Eco: equipamento abaixo de $1.500. Force: até $3.900. Compra cheia: acima disso. Comprar junto com o time "
              "vale mais do que uma arma boa sozinho.</p>")


def _metricas_util(res):
    """Numeros de utilitario de uma partida, comparaveis entre partidas: {chave: valor ou None}."""
    ut = res.get("utilitarios") or {}
    fl = (res.get("equipe") or {}).get("flash") or {}
    lanc = (ut.get("he") or {}).get("lancadas", 0) + (ut.get("molotov") or {}).get("lancadas", 0)
    return {
        "dano_gr": round(ut["dano_util_inimigo"] / lanc, 1) if ut and lanc else None,
        "pct_flash": fl.get("pct_eficaz"),
        "cegos_ali": fl.get("aliados_cegos") if fl else None,
        "dano_ali": ut.get("dano_util_aliado") if ut else None,
        "pct_util": ut.get("pct_rounds_com_util") if ut else None,
    }


# (rotulo, sufixo, maior_e_melhor)
_ROTULOS_UTIL = {
    "dano_gr": ("Dano por HE/molotov", "", True), "pct_flash": ("Flashes que cegaram inimigo", "%", True),
    "cegos_ali": ("Aliados cegados por você", "", False), "dano_ali": ("Dano em aliados", "", False),
    "pct_util": ("Rounds com granada", "%", True),
}


def _comparativo_util(res, pid):
    """Tabela: esta partida contra a media das suas ultimas 10 anteriores."""
    if not pid:
        return ""
    try:
        outras = [r for r in armazem.resultados(escopo(), ultimas=11) if r["id"] != pid][-10:]
    except Exception:
        return ""
    atual = _metricas_util(res)
    hist = [_metricas_util(r["res"]) for r in outras if r["res"].get("utilitarios")]
    if len(hist) < 3:
        return "<p class='nota'>Quando você tiver 3 ou mais partidas com este recurso, mostro aqui a comparação com a sua média.</p>"
    linhas = ""
    for k, (rot, suf, maior) in _ROTULOS_UTIL.items():
        v = atual.get(k)
        vs = [h[k] for h in hist if h.get(k) is not None]
        if v is None or not vs:
            continue
        m = sum(vs) / len(vs)
        d = v - m
        bom = (d > 0) == maior if abs(d) >= max(0.5, abs(m) * 0.1) else None
        cor = "" if bom is None else ("var(--ok)" if bom else "var(--ruim)")
        seta = "■" if bom is None else ("▲" if d > 0 else "▼")
        linhas += (f"<tr><td>{esc(rot)}</td><td><b>{v:g}{suf}</b></td><td>{round(m, 1):g}{suf}</td>"
                   f"<td style='color:{cor}'>{seta} {d:+.1f}{suf}</td></tr>")
    if not linhas:
        return ""
    return (f"<h3>Contra a sua média ({len(hist)} partidas anteriores)</h3>"
            "<table><tr><th></th><th>Esta partida</th><th>Sua média</th><th>Diferença</th></tr>" + linhas + "</table>")


def bloco_utilitarios(res, pid=None):
    ut = res.get("utilitarios")
    if not ut:
        return ""
    fl = (res.get("equipe") or {}).get("flash") or {}
    cards = ("<div class='cards'>"
             f"<div class='card'><b>{ut['dano_util_inimigo']}</b><span>Dano em inimigos (HE + molotov)</span></div>"
             f"<div class='card'><b>{ut['dano_util_aliado']}</b><span>Dano em aliados</span><em>quanto menos, melhor</em></div>"
             f"<div class='card'><b>{fmt(ut.get('pct_rounds_com_util'))}</b><span>Rounds com granada ({ut['rounds_com_util']} de {ut['rounds']})</span></div>"
             f"<div class='card'><b>{ut['flash']['lancadas']} · {ut['fumaca']['lancadas']} · {ut['he']['lancadas']} · {ut['molotov']['lancadas']}</b>"
             "<span>Flash · Smoke · HE · Molotov</span></div></div>")
    if fl.get("lancadas"):
        cards += ("<div class='cards'>"
                  f"<div class='card'><b>{fmt(fl.get('pct_eficaz'))}</b><span>Flashes que cegaram inimigo</span><em>{fl.get('eficazes', 0)} de {fl['lancadas']}</em></div>"
                  f"<div class='card'><b>{fl.get('inimigos_cegos', 0)}</b><span>Inimigos cegados</span><em>por mais de 1,5 s</em></div>"
                  f"<div class='card'><b>{fl.get('aliados_cegos', 0)}</b><span>Aliados cegados por você</span><em>quanto menos, melhor</em></div>"
                  f"<div class='card'><b>{fl.get('assistencias_flash', 0)}</b><span>Assistências de flash</span><em>o inimigo cego morreu para o time</em></div></div>")
    return ("<h2>Granadas</h2>" + cards + _comparativo_util(res, pid)
            + "<p class='nota'>Granada boa abre espaço para o time: flash cega para entrar, smoke tapa a visão, molotov nega passagem e HE termina duelo.</p>")


def pg_partida(pid):
    d = armazem.obter_partida(pid)
    if not d:
        return pagina("Partida", "<h1>Partida não encontrada</h1><a href='/partidas'>Voltar</a>", "/partidas"), 404
    res, g = d["resultado"], d["resultado"]["geral"]
    ab = res.get("abertura", {})
    cards = ("<div class='cards'>"
             f"<div class='card'><b>{g['kills']}/{g['mortes']}</b><span>Kills / Mortes (K/D {g['kd']})</span></div>"
             f"<div class='card'><b>{g['adr']:.0f}</b><span>Dano por round (ADR)</span></div>"
             f"<div class='card'><b>{fmt(g.get('hs_pct'))}</b><span>Headshot nas kills</span></div>"
             f"<div class='card'><b>{fmt(ab.get('winrate'))}</b><span>Duelos de abertura ({ab.get('ganhas', 0)}V/{ab.get('perdidas', 0)}D)</span></div></div>")
    rk = armas_mod.ordenar(armas_mod.ranking(armazem.armas_da_partida(pid)), "dano")
    ck, _ = _semaforo("kd", g.get("kd"))
    ca, _ = _semaforo("adr", g.get("adr"))
    pts = [c for c in (ck, ca) if c]
    veredito = ("Boa partida" if pts and all(c == "bom" for c in pts) else
                "Partida abaixo do seu melhor" if "ruim" in pts else "Partida mediana") if pts else ""
    foco = (d["dicas"][0]["titulo"] if d.get("dicas") else "")
    resumo_p = (f"<div class='resumo'><h3>{esc(veredito)}</h3><p>Você fez <b>{g['kills']} kills</b> e morreu <b>{g['mortes']}</b> vez(es) "
                f"(K/D {g['kd']}), causando <b>{g['adr']:.0f}</b> de dano por round."
                + (f" O principal ponto a melhorar foi: <b>{esc(foco)}</b>." if foco else "")
                + "</p><div class='nota'>Role a página: abaixo estão os detalhes. Os lances para rever têm o comando pronto para copiar. "
                  "Termos difíceis: <a href='/glossario'>glossário</a>.</div></div>") if veredito else ""
    corpo = (f"<p><a href='/partidas'>← Partidas</a></p><h1>{esc(d['mapa'] or '')} · {data_br(d['data_demo'])}</h1>"
             f"<div class='sub'>{esc(d['demo'] or '')} · {g['rounds']} rounds · jogador {esc(d['jogador'] or '')}</div>"
             "<div class='acoes'>"
             + (f"<a class='btn' href='/partida/{pid}/replay'>▶ Replay 2D</a>" if replay_mod.caminho(armazem.PASTA_DADOS, pid).exists() else "")
             + f"<a class='btn sec' href='/partida/{pid}/kills'>Kills e mortes</a>"
             f"<a class='btn sec' href='/partida/{pid}/relatorio'>Relatório completo</a>"
             + ("" if replay_mod.caminho(armazem.PASTA_DADOS, pid).exists() else
                "<span class='nota'>Replay 2D: use “refazer” em Analisar demos para gerar.</span>") + "</div>"
             + resumo_p + cards + bloco_scope(armazem.resultados(d.get("steamid")), pid) + "<h2>O que mais pesou</h2>" + (lista_dicas(d["dicas"][:6]) or "<div class='vazio'>Sem pontos fortes de alerta.</div>")
             + "".join(f"<div class='ok'>✔ {esc(f)}</div>" for f in d["fortes"])
             + bloco_pontuacao(res) + bloco_impacto(res) + bloco_equipe(res) + bloco_economia(res) + bloco_utilitarios(res, pid) + bloco_momentos_partida(pid, res)
             + "<h2>Dano por arma nesta partida</h2>" + tabela_armas(rk)
             + "<p class='nota'>A nota só existe para armas com 40+ tiros e compara as suas armas entre si; "
               "veja o ranking somado em <a href='/armas'>Armas</a>.</p>")
    mom = armazem.momentos_partidas().get(pid, {})
    ant = None
    ps = sorted(armazem.listar_partidas(escopo()), key=lambda p: ((armazem.momentos_partidas().get(p["id"]) or {}).get("momento") or "", p["id"]))
    ids = [p["id"] for p in ps]
    if pid in ids and ids.index(pid) > 0:
        mm = armazem.momentos_partidas()
        ant = armazem.escolher_config(armazem.configs_cronologicas(), (mm.get(ids[ids.index(pid) - 1]) or {}).get("momento"))
    corpo += bloco_config(mom.get("momento"), mom.get("preciso"), ant)
    sv = armazem.sessao_da_partida(pid)
    if sv:
        corpo += (f"<h2>Complemento do painel ao vivo</h2><div class='ok'>Esta partida também foi acompanhada ao vivo "
                  f"(sessão de {data_br(sv['iniciado'])}). Os dados abaixo só existem no ao vivo e completam a demo; "
                  f"nada foi contado duas vezes. <a href='/sessao/{sv['id']}'>Abrir a sessão</a></div>" + bloco_sessao(sv, completo=False))
    return pagina(f"Partida {pid}", corpo, "/partidas"), 200


# --------------------------------------------------------------------------
# Metricas estilo Scope, kills (onde e como), evolucao e plano de treino
# --------------------------------------------------------------------------
def _pill(txt, cls=""):
    return f"<span class='pill {cls}'>{esc(txt)}</span> "


def _vel_txt(v):
    if v is None:
        return ""
    return "parado" if v < 40 else "andando" if v < 110 else "correndo"


def _nota_html(nota):
    if nota is None:
        return "<span class='sub'>—</span>"
    cor = "#3ddc97" if nota >= 66 else "#ff6b6b" if nota <= 33 else "#ffb84c"
    return f"<b>{nota}</b> {barra(nota, cor)}"


def bloco_scope(todos, pid):
    notas = metricas_mod.notas_partida(todos, pid)
    if not notas or all(n["valor"] is None for n in notas):
        return ""
    linhas = ""
    for n in notas:
        if n["valor"] is None:
            continue
        casas = 2 if n["chave"] == "kd" else 0 if n["chave"] in ("ttk", "adr") else 1
        media = f"{n['media']:.{casas}f}{n['sufixo']}" if n["media"] is not None else "—"
        valor = f"{n['valor']:.{casas}f}{n['sufixo']}"
        dica = "menor é melhor" if n["melhor"] == "baixo" else "maior é melhor"
        linhas += (f"<tr><td>{esc(n['rotulo'])} <span class='sub'>({dica})</span></td><td><b>{esc(valor)}</b></td>"
                   f"<td>{esc(media)}</td><td style='min-width:140px'>{_nota_html(n['nota'])}</td></tr>")
    return ("<h2>Detalhes de mira e jogo (além do placar)</h2><table><tr><th>Métrica</th><th>Esta partida</th>"
            "<th>Sua média nas outras</th><th>Nota (0–100)</th></tr>" + linhas + "</table>"
            "<p class='nota'>A nota compara esta partida com o <b>seu próprio histórico</b> (quantas das suas outras partidas "
            "ela supera, já levando em conta se mais alto ou mais baixo é melhor). Aparece depois de 5 partidas analisadas. "
            "Não uso tabelas por rating porque não existem números oficiais para isso.</p>")


def _tags_kill(k):
    t = ""
    if k.get("hs"):
        t += _pill("Headshot", "ok")
    if k.get("abertura"):
        t += _pill("Abertura", "dados")
    if k.get("parede"):
        t += _pill("Parede")
    if k.get("fumaca"):
        t += _pill("Fumaça")
    if k.get("sem_mira"):
        t += _pill("Sem mira")
    if k.get("cego"):
        t += _pill("Você cego", "ruim")
    vt = _vel_txt(k.get("vel_voce"))
    if vt:
        t += _pill(f"você {vt}", "ruim" if vt == "correndo" else "")
    return t


def _tags_morte(m):
    t = ""
    if m.get("hs"):
        t += _pill("Headshot sofrido", "ruim")
    if m.get("abertura"):
        t += _pill("Abertura", "dados")
    if m.get("tiros_antes") == 0:
        t += _pill("Sem atirar", "ruim")
    if m.get("fora_visao"):
        t += _pill("Fora da visão", "ruim")
    if m.get("cego"):
        t += _pill("Cego", "ruim")
    if m.get("parede"):
        t += _pill("Parede")
    if m.get("fumaca"):
        t += _pill("Fumaça")
    vt = _vel_txt(m.get("vel_voce"))
    if vt:
        t += _pill(f"você {vt}")
    return t


def radar_info(mapa):
    """(info do radar do mapa lido do jogo da pessoa, erro). Usa a pasta do jogo achada ou informada em Ajustes."""
    aj = armazem.ajustes_todos()
    _, pj = config_cs.resolver_pastas(aj.get("pasta_cfg_usuario"), aj.get("pasta_cfg_jogo"))
    man = radar_mapas.obter(armazem.PASTA_DADOS / "radares", (mapa or "").lower())
    if man and all(k in man for k in ("pos_x", "pos_y", "scale")):
        return man, None
    return radar_mod.obter(mapa, armazem.PASTA_DADOS, pj)


def _proj_radar(info):
    """Funcoes que levam coordenadas do jogo para pixels do radar (imagem quadrada)."""
    f = (info.get("largura") or 1024) / 1024.0
    return (lambda x: (x - info["pos_x"]) / info["scale"] * f), (lambda y: (info["pos_y"] - y) / info["scale"] * f)


def mapa_kills_svg(kills, mortes, modo, mapa=None):
    """Pontos e linhas por posicao no mapa (sem a imagem do radar): verde = suas kills, vermelho = suas mortes."""
    todos = []
    for k in kills:
        todos += [(k.get("x"), k.get("y")), (k.get("vx"), k.get("vy"))]
    for m in mortes:
        todos += [(m.get("x"), m.get("y")), (m.get("ax"), m.get("ay"))]
    todos = [(x, y) for x, y in todos if x is not None and y is not None]
    if not todos:
        return ""
    rad = radar_info(mapa)[0] if mapa else None
    if rad:
        w = h = int(rad.get("largura") or 1024)
        X, Y = _proj_radar(rad)
    else:
        w, h, mg = 640, 470, 26
        minx, maxx = min(x for x, _ in todos), max(x for x, _ in todos)
        miny, maxy = min(y for _, y in todos), max(y for _, y in todos)
        sc = min((w - 2 * mg) / max(maxx - minx, 1), (h - 2 * mg) / max(maxy - miny, 1))

        def X(x):
            return mg + (x - minx) * sc

        def Y(y):
            return h - mg - (y - miny) * sc

    p = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Mapa de kills e mortes" '
         f'style="background:#0f141b;border-radius:10px;width:100%;height:auto;max-width:{760 if rad else 900}px">']
    if rad:
        p.append(f'<image href="/img/mapa/{esc(mapa)}.png" width="{w}" height="{h}"/>')
    else:
        for fr in (0.25, 0.5, 0.75):
            p.append(f'<line x1="{w * fr:.0f}" x2="{w * fr:.0f}" y1="0" y2="{h}" stroke="#1a2230"/>'
                     f'<line y1="{h * fr:.0f}" y2="{h * fr:.0f}" x1="0" x2="{w}" stroke="#1a2230"/>')
    if modo in ("mortes", "ambas"):
        for m in mortes:
            if None in (m.get("x"), m.get("y"), m.get("ax"), m.get("ay")):
                continue
            tip = (f"Round {m['rnd']} · morte para {_nome_arma(m['arma'])} · {m['dist']:.0f} m"
                   + (" · headshot" if m.get("hs") else ""))
            p.append(f'<g><title>{esc(tip)}</title>'
                     f'<line x1="{X(m["ax"]):.1f}" y1="{Y(m["ay"]):.1f}" x2="{X(m["x"]):.1f}" y2="{Y(m["y"]):.1f}" '
                     f'stroke="#ff6b6b" stroke-width="1.6" opacity=".75"/>'
                     f'<circle cx="{X(m["ax"]):.1f}" cy="{Y(m["ay"]):.1f}" r="3.5" fill="none" stroke="#ff6b6b" stroke-width="1.6"/>'
                     f'<rect x="{X(m["x"]) - 4:.1f}" y="{Y(m["y"]) - 4:.1f}" width="8" height="8" fill="#ff6b6b" '
                     f'transform="rotate(45 {X(m["x"]):.1f} {Y(m["y"]):.1f})"/>'
                     f'<text x="{X(m["x"]) + 7:.1f}" y="{Y(m["y"]) - 5:.1f}" fill="#ffb3ba" font-size="10">{m["rnd"]}</text></g>')
    if modo in ("kills", "ambas"):
        for k in kills:
            if None in (k.get("x"), k.get("y"), k.get("vx"), k.get("vy")):
                continue
            tip = (f"Round {k['rnd']} · {_nome_arma(k['arma'])} · {k['dist'] or 0:.0f} m"
                   + (" · headshot" if k.get("hs") else "") + (" · parede" if k.get("parede") else "")
                   + (" · fumaça" if k.get("fumaca") else "") + (" · sem mira" if k.get("sem_mira") else ""))
            vx, vy = X(k["vx"]), Y(k["vy"])
            p.append(f'<g><title>{esc(tip)}</title>'
                     f'<line x1="{X(k["x"]):.1f}" y1="{Y(k["y"]):.1f}" x2="{vx:.1f}" y2="{vy:.1f}" '
                     f'stroke="#3ddc97" stroke-width="1.6" opacity=".8"/>'
                     f'<circle cx="{X(k["x"]):.1f}" cy="{Y(k["y"]):.1f}" r="4" fill="#3ddc97"/>'
                     f'<line x1="{vx - 4:.1f}" y1="{vy - 4:.1f}" x2="{vx + 4:.1f}" y2="{vy + 4:.1f}" stroke="#3ddc97" stroke-width="2"/>'
                     f'<line x1="{vx - 4:.1f}" y1="{vy + 4:.1f}" x2="{vx + 4:.1f}" y2="{vy - 4:.1f}" stroke="#3ddc97" stroke-width="2"/>'
                     f'<text x="{X(k["x"]) + 7:.1f}" y="{Y(k["y"]) - 5:.1f}" fill="#9be6bd" font-size="10">{k["rnd"]}</text></g>')
    p.append("</svg>")
    return "".join(p)


def _nome_arma(a):
    return armas_mod.nome_arma(armas_mod.norm_arma(a))


_REPLAY_JS = r"""
(function(){
var D=null,R=null,ri=0,t=0,play=false,vel=2,nomes=true,ult=0,RAD=__RAD__,C=document.getElementById('rc'),G=C.getContext('2d'),IMG=null;
var S=C.width,LIM=null;
if(RAD){IMG=new Image();IMG.src='/img/mapa/'+RAD.mapa+'.png';IMG.onload=desenha;}
function $(i){return document.getElementById(i)}
function proj(x,y){
  if(RAD){var f=(RAD.largura||1024)/1024;var px=(x-RAD.pos_x)/RAD.scale*f,py=(RAD.pos_y-y)/RAD.scale*f;var k=S/(RAD.largura||1024);return [px*k,py*k];}
  var m=30,k=Math.min((S-2*m)/Math.max(LIM.x1-LIM.x0,1),(S-2*m)/Math.max(LIM.y1-LIM.y0,1));
  return [m+(x-LIM.x0)*k+((S-2*m)-(LIM.x1-LIM.x0)*k)/2, S-(m+(y-LIM.y0)*k+((S-2*m)-(LIM.y1-LIM.y0)*k)/2)];
}
function limites(){var x0=1e9,x1=-1e9,y0=1e9,y1=-1e9;D.rounds.forEach(function(r){r.f.forEach(function(q){q[1].forEach(function(p){if(p[1]<x0)x0=p[1];if(p[1]>x1)x1=p[1];if(p[2]<y0)y0=p[2];if(p[2]>y1)y1=p[2];})})});LIM={x0:x0,x1:x1,y0:y0,y1:y1};}
function eqLado(r,i){var a=r.times[String(D.eu)],b=r.times[String(i)];return a&&b&&a===b;}
function quadro(r,tt){var f=r.f,lo=0,hi=f.length-1;if(!f.length)return [];while(hi-lo>1){var m=(lo+hi)>>1;if(f[m][0]<=tt)lo=m;else hi=m;}
  var A=f[lo],B=f[Math.min(lo+1,f.length-1)],k=B[0]>A[0]?Math.min(1,Math.max(0,(tt-A[0])/(B[0]-A[0]))):0,mb={};B[1].forEach(function(p){mb[p[0]]=p});
  return A[1].map(function(p){var q=mb[p[0]];if(q&&p[4]>0&&q[4]>0&&Math.abs(q[1]-p[1])<900&&Math.abs(q[2]-p[2])<900)return [p[0],p[1]+(q[1]-p[1])*k,p[2]+(q[2]-p[2])*k,p[3],p[4]];if(q&&p[4]>0&&q[4]<=0&&k>.5)return q;return p;});}
function nome(i){return i>=0&&D.jog[i]?D.jog[i].n:'?'}
function desenha(){
  if(!D)return;var r=D.rounds[ri];G.clearRect(0,0,S,S);
  G.fillStyle=getComputedStyle(document.body).getPropertyValue('--card2')||'#222';G.fillRect(0,0,S,S);
  if(RAD&&IMG&&IMG.complete&&IMG.naturalWidth){G.drawImage(IMG,0,0,S,S);}
  else{G.strokeStyle='rgba(128,128,128,.2)';for(var g=0;g<=8;g++){G.beginPath();G.moveTo(g*S/8,0);G.lineTo(g*S/8,S);G.moveTo(0,g*S/8);G.lineTo(S,g*S/8);G.stroke();}}
  r.ev.forEach(function(e){
    if(e.t>t)return;var idade=t-e.t,p;
    if(e.k==='smoke'&&idade<19){p=proj(e.x,e.y);G.fillStyle='rgba(200,200,200,'+(idade>16?.15:.4)+')';G.beginPath();G.arc(p[0],p[1],S*0.028,0,7);G.fill();}
    else if(e.k==='molotov'&&idade<7){p=proj(e.x,e.y);G.fillStyle='rgba(255,120,30,.45)';G.beginPath();G.arc(p[0],p[1],S*0.022,0,7);G.fill();}
    else if(e.k==='he'&&idade<1.5){p=proj(e.x,e.y);G.strokeStyle='rgba(255,80,80,'+(1-idade/1.5)+')';G.lineWidth=3;G.beginPath();G.arc(p[0],p[1],S*0.02*(1+idade),0,7);G.stroke();}
    else if(e.k==='flash'&&idade<1){p=proj(e.x,e.y);G.fillStyle='rgba(255,255,160,'+(0.7*(1-idade))+')';G.beginPath();G.arc(p[0],p[1],S*0.025,0,7);G.fill();}
    else if(e.k==='kill'&&idade<3&&e.ax!=null&&e.vx!=null&&e.a>=0){var a=proj(e.ax,e.ay),v=proj(e.vx,e.vy);G.strokeStyle='rgba(255,255,255,'+(1-idade/3)+')';G.lineWidth=2;G.beginPath();G.moveTo(a[0],a[1]);G.lineTo(v[0],v[1]);G.stroke();}
  });
  var q=quadro(r,t);
  q.forEach(function(p){
    var xy=proj(p[1],p[2]),eu=p[0]===D.eu,ali=eqLado(r,p[0]),viv=p[4]>0;
    if(!viv){G.strokeStyle='rgba(150,150,150,.8)';G.lineWidth=2;G.beginPath();G.moveTo(xy[0]-4,xy[1]-4);G.lineTo(xy[0]+4,xy[1]+4);G.moveTo(xy[0]+4,xy[1]-4);G.lineTo(xy[0]-4,xy[1]+4);G.stroke();return;}
    var cor=ali?'#4aa3ff':'#ff6b6b';
    var ang=-p[3]*Math.PI/180;G.strokeStyle=cor;G.lineWidth=2;G.beginPath();G.moveTo(xy[0],xy[1]);G.lineTo(xy[0]+Math.cos(ang)*14,xy[1]+Math.sin(ang)*14);G.stroke();
    G.fillStyle=cor;G.beginPath();G.arc(xy[0],xy[1],eu?7:5.5,0,7);G.fill();
    if(eu){G.strokeStyle='#fff';G.lineWidth=2.5;G.stroke();}
    if(nomes){var tx=nome(p[0]).slice(0,14)+' '+p[4];G.font='bold 11px sans-serif';G.lineJoin='round';G.lineWidth=3;G.strokeStyle='rgba(0,0,0,.8)';G.strokeText(tx,xy[0]+8,xy[1]-8);G.fillStyle='#fff';G.fillText(tx,xy[0]+8,xy[1]-8);}
  });
  var seg=Math.max(0,Math.round(t));$('tempo').textContent=Math.floor(seg/60)+':'+('0'+seg%60).slice(-2)+' / '+Math.floor(r.dur/60)+':'+('0'+Math.round(r.dur)%60).slice(-2);
  $('bar').value=t;
  var h='';r.ev.forEach(function(e){if(e.t>t)return;
    if(e.k==='kill'){var meu=e.a===D.eu,morri=e.v===D.eu;h='<div class="k'+(meu?' meu':'')+(morri?' morri':'')+'">'+nome(e.a)+' ➜ '+nome(e.v)+' <span class="nota">'+e.arma+(e.hs?' · HS':'')+'</span></div>'+h;}
    else if(e.k==='plant'||e.k==='defuse'||e.k==='boom'){var tx={plant:'Bomba plantada',defuse:'Bomba desarmada',boom:'Bomba explodiu'}[e.k];h='<div class="k b">'+tx+(e.site?' ('+e.site+')':'')+'</div>'+h;}});
  $('feed').innerHTML=h||'<div class="nota">Nada ainda neste round.</div>';
}
function lado(r){var m=r.times[String(D.eu)];return m===2?'T':m===3?'CT':'?'}
function marcaRound(){document.querySelectorAll('.rb').forEach(function(b,i){b.classList.toggle('on',i===ri)});var r=D.rounds[ri];$('bar').max=r.dur;$('rinfo').textContent='Round '+r.n+' · você de '+lado(r)+(r.venc?(' · '+(r.times[String(D.eu)]===r.venc?'vitória':'derrota')):'');}
function vaiRound(i){ri=Math.max(0,Math.min(D.rounds.length-1,i));t=0;marcaRound();desenha();}
function laco(ts){if(play){var dt=(ts-ult)/1000;t+=dt*vel;var r=D.rounds[ri];if(t>=r.dur){t=r.dur;play=false;$('pp').textContent='▶';}desenha();}ult=ts;requestAnimationFrame(laco);}
fetch('/partida/__PID__/replay.json').then(function(r){return r.json()}).then(function(d){
  D=d;if(!RAD)limites();var box=$('rounds');
  d.rounds.forEach(function(r,i){var b=document.createElement('button');b.className='rb';var meu=r.times[String(d.eu)];b.textContent=r.n;b.title='Round '+r.n;
    if(r.venc){b.style.borderBottom='3px solid '+(meu===r.venc?'#3ddc97':'#ff6b6b');}b.onclick=function(){vaiRound(i)};box.appendChild(b);});
  marcaRound();desenha();requestAnimationFrame(laco);
}).catch(function(){$('feed').textContent='Não consegui carregar o replay.'});
$('pp').onclick=function(){var r=D&&D.rounds[ri];if(!r)return;if(t>=r.dur)t=0;play=!play;$('pp').textContent=play?'❚❚':'▶';};
$('bar').oninput=function(){t=parseFloat(this.value);desenha();};
$('vel').onchange=function(){vel=parseFloat(this.value)};
$('nm').onchange=function(){nomes=this.checked;desenha();};
document.addEventListener('keydown',function(e){if(!D||/INPUT|SELECT/.test(e.target.tagName)&&e.target.type!=='range')return;
  if(e.key===' '){e.preventDefault();$('pp').click();}else if(e.key==='ArrowRight'){vaiRound(ri+1)}else if(e.key==='ArrowLeft'){vaiRound(ri-1)}});
})();
"""


def pg_replay(pid):
    d = armazem.obter_partida(pid)
    if not d:
        return pagina("Replay", "<h1>Partida não encontrada</h1><a href='/partidas'>Voltar</a>", "/partidas"), 404
    if not replay_mod.caminho(armazem.PASTA_DADOS, pid).exists():
        return pagina("Replay", f"<p><a href='/partida/{pid}'>← Partida</a></p><h1>Replay 2D</h1><div class='vazio'>Esta partida foi analisada antes do replay existir. "
                      "Em <a href='/analisar'>Analisar demos</a>, marque “refazer” e analise a demo de novo (a demo precisa ainda estar no computador).</div>",
                      "/partidas"), 404
    rad = radar_info(d["mapa"] or "")[0]
    rad_js = "null"
    if rad:
        rad_js = json.dumps({"mapa": d["mapa"], "pos_x": rad["pos_x"], "pos_y": rad["pos_y"], "scale": rad["scale"],
                             "largura": rad.get("largura") or 1024})
    js = _REPLAY_JS.replace("__RAD__", rad_js).replace("__PID__", str(int(pid)))
    css = ("<style>.rep{display:grid;grid-template-columns:minmax(0,820px) minmax(220px,1fr);gap:16px;align-items:start}"
           "@media(max-width:900px){.rep{grid-template-columns:1fr}}.rep canvas{width:100%;height:auto;border-radius:12px;background:var(--card2)}"
           ".rb{min-width:34px;padding:4px 6px;margin:2px;border:1px solid var(--bd,#8884);border-radius:6px;background:var(--card2);color:inherit;cursor:pointer}"
           ".rb.on{background:var(--ac,#4aa3ff);color:#fff}.ctl{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:8px 0}"
           ".ctl input[type=range]{flex:1;min-width:140px}#feed{max-height:480px;overflow:auto}#feed .k{padding:3px 0;border-bottom:1px solid #8883}"
           "#feed .k.meu{color:#3ddc97;font-weight:600}#feed .k.morri{color:#ff6b6b;font-weight:600}#feed .k.b{color:#ffb84a}</style>")
    corpo = (css + f"<p><a href='/partida/{pid}'>← Partida</a></p><h1>Replay 2D · {esc(d['mapa'] or '')} · {data_br(d['data_demo'])}</h1>"
             "<p class='sub' id='rinfo'>Carregando…</p><div id='rounds'></div>"
             "<div class='rep'><div><canvas id='rc' width='820' height='820' role='img' aria-label='Replay 2D da partida'></canvas>"
             "<div class='ctl'><button class='btn' id='pp'>▶</button><input type='range' id='bar' min='0' max='100' step='0.1' value='0' aria-label='Tempo do round'>"
             "<span id='tempo' class='nota'></span><select id='vel' aria-label='Velocidade'><option value='1'>1x</option><option value='2' selected>2x</option>"
             "<option value='4'>4x</option><option value='8'>8x</option></select>"
             "<label class='nota'><input type='checkbox' id='nm' checked> nomes</label></div></div>"
             "<div><h3>O que aconteceu</h3><div id='feed'></div></div></div>"
             "<p class='nota'><span style='color:#4aa3ff'>●</span> seu time · <span style='color:#ff6b6b'>●</span> inimigos · círculo branco = você · ✕ = morto · "
             "fumaça cinza, molotov laranja, HE vermelho, flash amarelo. Espaço = pausar, setas = trocar de round. "
             "O replay mostra o que a demo gravou (posições a cada meio segundo); tudo fica no seu computador.</p>"
             f"<script>{js}</script>")
    return pagina("Replay 2D", corpo, "/partidas"), 200


CALOR_MODOS = (("eu", "Onde você fica"), ("time", "Onde seu time fica"), ("minhas_mortes", "Onde você morre"), ("mortes_time", "Onde seu time morre"), ("mortes_inimigo", "Onde os inimigos morrem"))
CALOR_FASES = (("tudo", "Round inteiro"), ("ini", "Início (0–30 s)"), ("meio", "Meio (30–70 s)"), ("fim", "Final (70 s+)"))
CALOR_LADOS = (("ambos", "T e CT"), ("T", "Só T"), ("CT", "Só CT"))


def _calor_pontos(rs, modo, lado, fase, n_max):
    """[(x, y)] dos replays das partidas rs (ids), segundo modo/lado/fase. Devolve (pontos, partidas_usadas)."""
    faixa = {"tudo": (0, 1e9), "ini": (0, 30), "meio": (30, 70), "fim": (70, 1e9)}[fase]
    ids = [r["id"] for r in rs][-n_max:] if n_max else [r["id"] for r in rs]
    pts, usadas = [], 0
    for pid in ids:
        bruto = replay_mod.ler(armazem.PASTA_DADOS, pid)
        if bruto is None:
            continue
        try:
            dados = json.loads(bruto)
        except ValueError:
            continue
        eu = dados.get("eu", -1)
        usadas += 1
        for rd in dados.get("rounds", []):
            times = rd.get("times") or {}
            meu = times.get(str(eu))
            if not meu or (lado != "ambos" and ("T" if meu == 2 else "CT") != lado):
                continue
            if modo in ("eu", "time"):
                for t, lin in rd.get("f", []):
                    if not faixa[0] <= t < faixa[1]:
                        continue
                    for i, x, y, _yaw, hp in lin:
                        if hp <= 0 or (modo == "eu" and i != eu) or (modo == "time" and times.get(str(i)) != meu):
                            continue
                        pts.append((x, y))
            elif modo == "minhas_mortes":
                for e in rd.get("ev", []):
                    if e.get("k") == "kill" and e.get("v") == eu and e.get("vx") is not None and faixa[0] <= e["t"] < faixa[1]:
                        pts.append((e["vx"], e["vy"]))
            else:
                for e in rd.get("ev", []):
                    if e.get("k") != "kill" or e.get("vx") is None or not faixa[0] <= e["t"] < faixa[1]:
                        continue
                    amigo = times.get(str(e.get("v"))) == meu
                    if (modo == "mortes_time") == amigo:
                        pts.append((e["vx"], e["vy"]))
    return pts, usadas


_AREA_CACHE = {}


def _area_andavel(rs, max_part=40, cel=70):
    """Silhueta do mapa estimada pelos replays: celulas (em unidades do jogo) por onde qualquer jogador vivo ja passou.
    Nao usa nenhuma imagem do jogo: e so o desenho do que as demos mostram. Devolve {(cx, cy)}."""
    ids = tuple(r["id"] for r in rs)[-max_part:]
    if ids in _AREA_CACHE:
        return _AREA_CACHE[ids]
    cels = set()
    for pid in ids:
        bruto = replay_mod.ler(armazem.PASTA_DADOS, pid)
        if bruto is None:
            continue
        try:
            dados = json.loads(bruto)
        except ValueError:
            continue
        for rd in dados.get("rounds", []):
            for _t, lin in rd.get("f", []):
                for _i, x, y, _yaw, hp in lin:
                    if hp > 0:
                        cels.add((int(x // cel), int(y // cel)))
    if len(_AREA_CACHE) > 20:
        _AREA_CACHE.clear()
    _AREA_CACHE[ids] = cels
    return cels


def _cor_calor(v):
    """v em 0..1 -> (cor, opacidade): azul -> amarelo -> vermelho."""
    hue = int(230 - 230 * v)
    return f"hsl({hue},95%,52%)", 0.18 + 0.62 * v


def _mortes_por_lado(rs, n_max):
    """{'T': {'rounds': n, 'mortes': [(x, y)]}, 'CT': ...}: suas mortes e quantos rounds voce jogou em cada lado."""
    ids = [r["id"] for r in rs][-n_max:] if n_max else [r["id"] for r in rs]
    out = {"T": {"rounds": 0, "mortes": []}, "CT": {"rounds": 0, "mortes": []}}
    for pid in ids:
        bruto = replay_mod.ler(armazem.PASTA_DADOS, pid)
        if bruto is None:
            continue
        try:
            dados = json.loads(bruto)
        except ValueError:
            continue
        eu = dados.get("eu", -1)
        for rd in dados.get("rounds", []):
            meu = (rd.get("times") or {}).get(str(eu))
            if meu not in (2, 3):
                continue
            lado = "T" if meu == 2 else "CT"
            out[lado]["rounds"] += 1
            for e in rd.get("ev", []):
                if e.get("k") == "kill" and e.get("v") == eu and e.get("vx") is not None:
                    out[lado]["mortes"].append((e["vx"], e["vy"]))
    return out


def _foco_de_mortes(por_lado, minx, miny, cw, ch, N=8):
    """Texto e marcas: em cada lado, a zona onde voce mais morre e o que fazer com isso."""
    itens, marcas = "", []
    for lado in ("T", "CT"):
        d = por_lado[lado]
        n, rounds = len(d["mortes"]), d["rounds"]
        if not rounds:
            continue
        rot = "T (ataque)" if lado == "T" else "CT (defesa)"
        if n < 3:
            itens += f"<li><b>{rot}</b>: {n} morte(s) em {rounds} rounds. Poucos dados para achar um padrão.</li>"
            continue
        zonas = {}
        for x, y in d["mortes"]:
            z = _zona(x, y, minx, miny, cw, ch, N)
            zonas[z] = zonas.get(z, 0) + 1
        (c, r), qtd = max(zonas.items(), key=lambda kv: kv[1])
        cx = sum(x for x, y in d["mortes"] if _zona(x, y, minx, miny, cw, ch, N) == (c, r)) / qtd
        cy = sum(y for x, y in d["mortes"] if _zona(x, y, minx, miny, cw, ch, N) == (c, r)) / qtd
        marcas.append((lado, cx, cy, qtd))
        zona = f"{'ABCDEFGH'[c]}{r + 1}"
        dica = ("Mesmo ponto várias vezes: o inimigo já sabe onde você fica. Troque de ângulo, segure com granada ou combine com um companheiro."
                if qtd >= 3 and qtd / n >= 0.3 else "As mortes estão espalhadas: não há um único ponto viciado.")
        itens += (f"<li><b>{rot}</b>: {n} morte(s) em {rounds} rounds ({100.0 * n / rounds:.0f}% dos rounds). A zona que mais te mata é "
                  f"<b>{zona}</b> ({qtd} de {n}, marcada no mapa). {dica}</li>")
    return (f"<h2>Onde você morre, por lado</h2><ul class='alerta-lista'>{itens}</ul>" if itens else ""), marcas


def lado_marca_ok(lado, lado_sel):
    return lado_sel == "ambos" or lado_sel == lado


def pg_calor(q):
    sid = escopo()
    todos = [r for r in armazem.resultados(sid) if replay_mod.caminho(armazem.PASTA_DADOS, r["id"]).exists()]
    topo = "<h1>Mapa de calor</h1>"
    if not todos:
        return pagina("Mapa de calor", topo + "<div class='vazio'>Ainda não há replays. Analise demos (ou use “refazer” nas já analisadas) em "
                      "<a href='/analisar'>Analisar demos</a> para ver por onde você e seu time andam e morrem.</div>", "/calor")
    mapas = {}
    for r in todos:
        mapas[r["mapa"]] = mapas.get(r["mapa"], 0) + 1
    m = (q.get("m") or [""])[0]
    if m not in mapas:
        m = max(mapas, key=lambda k: mapas[k])

    def opc(nome, validos, padrao):
        v = (q.get(nome) or [padrao])[0]
        return v if v in validos else padrao
    modo = opc("o", [k for k, _ in CALOR_MODOS], "time")
    lado = opc("l", [k for k, _ in CALOR_LADOS], "ambos")
    fase = opc("f", [k for k, _ in CALOR_FASES], "tudo")
    try:
        n_max = int((q.get("n") or ["30"])[0])
    except ValueError:
        n_max = 30
    n_max = n_max if n_max in (10, 30, 0) else 30
    rs = [r for r in todos if r["mapa"] == m]
    pts, usadas = _calor_pontos(rs, modo, lado, fase, n_max)

    def url(**kw):
        d = {"m": m, "o": modo, "l": lado, "f": fase, "n": n_max}
        d.update(kw)
        return "/calor?" + "&".join(f"{k}={quote(str(v))}" for k, v in d.items())

    def abas(itens, atual, chave):
        return "<div class='tabs'>" + "".join(f"<a class='{'on' if atual == k else ''}' href='{url(**{chave: k})}'>{esc(rot)}</a>"
                                              for k, rot in itens) + "</div>"
    tabs_m = "<div class='tabs'>" + "".join(f"<a class='{'on' if k == m else ''}' href='{url(m=k)}'>{esc(k)} ({n})</a>"
                                           for k, n in sorted(mapas.items(), key=lambda kv: -kv[1])) + "</div>"
    ncs = (("10", 10, "Últimas 10"), ("30", 30, "Últimas 30"), ("0", 0, f"Todas ({len(rs)})"))
    tabs_n = "<div class='tabs'>" + "".join(f"<a class='{'on' if n_max == v else ''}' href='{url(n=v)}'>{rot}</a>" for _, v, rot in ncs) + "</div>"
    filtros = tabs_m + abas(CALOR_MODOS, modo, "o") + abas(CALOR_LADOS, lado, "l") + abas(CALOR_FASES, fase, "f") + tabs_n
    if len(pts) < (1 if modo == "minhas_mortes" else 5):
        return pagina("Mapa de calor", topo + filtros + "<div class='vazio'>Poucos dados com esses filtros. Tente “Round inteiro” e “T e CT”.</div>", "/calor")
    rad, _ = radar_info(m)
    G = 48
    if rad:
        w = h = int(rad.get("largura") or 1024)
        sc = ((rad.get("largura") or 1024) / 1024.0) / rad["scale"]
        minx, maxy = rad["pos_x"], rad["pos_y"]
        maxx, miny = minx + w / sc, maxy - h / sc
        ox = oy = 0
    else:
        area = _area_andavel(rs)
        base = [(cx * 70, cy * 70) for cx, cy in area] + [(x, y) for x, y in pts]
        minx, maxx = min(p[0] for p in base), max(p[0] for p in base) + 70
        miny, maxy = min(p[1] for p in base), max(p[1] for p in base) + 70
        w, h, mg = 820, 820, 24
        sc = min((w - 2 * mg) / max(maxx - minx, 1), (h - 2 * mg) / max(maxy - miny, 1))
        ox = mg + ((w - 2 * mg) - (maxx - minx) * sc) / 2
        oy = mg + ((h - 2 * mg) - (maxy - miny) * sc) / 2
    gx, gy = max(maxx - minx, 1) / G, max(maxy - miny, 1) / G
    grade = {}
    for x, y in pts:
        c, r = int((x - minx) / gx), int((y - miny) / gy)
        if 0 <= c < G and 0 <= r < G:
            for dc in (-1, 0, 1):
                for dr in (-1, 0, 1):
                    k = (c + dc, r + dr)
                    if 0 <= k[0] < G and 0 <= k[1] < G:
                        grade[k] = grade.get(k, 0) + (1.0 if dc == 0 and dr == 0 else 0.5 if dc == 0 or dr == 0 else 0.25)
    mx = max(grade.values())
    sv = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Mapa de calor" style="background:var(--card2);border-radius:12px;width:100%;height:auto;max-width:820px">']
    if rad:
        sv.append(f'<image href="/img/mapa/{esc(m)}.png" width="{w}" height="{h}"/>')
    if not rad:                                      # silhueta estimada do mapa (so das posicoes dos replays)
        sv.append('<g opacity=".22" fill="var(--mut)" stroke="var(--mut)" stroke-width="1" shape-rendering="crispEdges">')
        for cx, cy in area:
            ax, ay = ox + (cx * 70 - minx) * sc, h - oy - (cy * 70 + 70 - miny) * sc
            sv.append(f'<rect x="{ax:.1f}" y="{ay:.1f}" width="{70 * sc:.1f}" height="{70 * sc:.1f}"/>')
        sv.append('</g>')
    cw_px, ch_px = gx * sc, gy * sc
    sv.append(f'<defs><filter id="bl" x="-5%" y="-5%" width="110%" height="110%"><feGaussianBlur stdDeviation="{max(cw_px, 2) * 0.9:.1f}"/></filter></defs><g filter="url(#bl)">')
    for (c, r), v in grade.items():
        if v < mx * 0.06:
            continue
        cor, op = _cor_calor((v / mx) ** 0.6)
        px = ox + (minx + c * gx - minx) * sc
        py = h - oy - (r + 1) * gy * sc
        sv.append(f'<rect x="{px:.1f}" y="{py:.1f}" width="{cw_px + .6:.1f}" height="{ch_px + .6:.1f}" fill="{cor}" opacity="{op:.2f}"/>')
    sv.append("</g>")
    N = 8
    cw, ch = max(maxx - minx, 1) / N, max(maxy - miny, 1) / N
    foco = ""
    if modo == "minhas_mortes":
        foco, marcas = _foco_de_mortes(_mortes_por_lado(rs, n_max), minx, miny, cw, ch, N)
        for lj, mx_, my_, qtd in marcas:
            if lado_marca_ok(lj, lado_sel=lado):
                px, py = ox + (mx_ - minx) * sc, h - oy - (my_ - miny) * sc
                cor = "#ff9f1a" if lj == "T" else "#4da3ff"
                sv.append(f'<circle cx="{px:.0f}" cy="{py:.0f}" r="22" fill="none" stroke="{cor}" stroke-width="4"/>'
                          f'<text x="{px:.0f}" y="{py - 28:.0f}" text-anchor="middle" font-size="16" font-weight="700" fill="{cor}">{lj} · {qtd}</text>')
    sv.append("</svg>")
    zonas = {}
    for x, y in pts:
        z = _zona(x, y, minx, miny, cw, ch, N)
        zonas[z] = zonas.get(z, 0) + 1
    linhas = "".join(f"<tr><td><b>{'ABCDEFGH'[c]}{r + 1}</b></td><td>{n}</td><td>{100.0 * n / len(pts):.0f}%</td></tr>"
                     for (c, r), n in sorted(zonas.items(), key=lambda kv: -kv[1])[:8] if 0 <= c < N and 0 <= r < N)
    fotos = "posições (uma por meio segundo, só vivos)" if modo in ("eu", "time") else "mortes"
    corpo = (topo + f"<p class='sub'>{usadas} partida(s) em {esc(m)} · {len(pts)} {fotos}. Quanto mais quente (vermelho), mais vezes. O contorno cinza é o mapa estimado pelas suas demos (por onde jogadores já passaram).</p>"
             + filtros + "".join(sv) + foco
             + "<h2>Zonas mais quentes</h2><table><tr><th>Zona</th><th>Registros</th><th>% do total</th></tr>" + linhas + "</table>"
             + "<p class='nota'>As zonas usam as mesmas letras e números do <a href='/radar'>Mapa de mortes</a>. "
               "“Seu time” são os jogadores do mesmo lado que você em cada round (T ou CT). "
               + ("Fundo: radar lido dos arquivos do seu jogo." if rad else "Sem o radar do jogo o fundo fica em branco; o calor continua certo.") + "</p>")
    return pagina("Mapa de calor", corpo, "/calor")


def pg_kills(pid, q):
    d = armazem.obter_partida(pid)
    if not d:
        return pagina("Kills", "<h1>Partida não encontrada</h1><a href='/partidas'>Voltar</a>", "/partidas"), 404
    res = d["resultado"]
    kills, mortes = res.get("kills_det"), res.get("detalhes_mortes") or []
    topo = (f"<p><a href='/partida/{pid}'>← Partida</a></p><h1>Kills e mortes · {esc(d['mapa'] or '')} · "
            f"{data_br(d['data_demo'])}</h1>")
    if kills is None:
        return pagina("Kills", topo + "<div class='aviso'>Esta partida foi analisada antes dos detalhes de kills existirem. "
                      "Reanalise para ver onde e como cada kill aconteceu (a demo precisa continuar numa das pastas vigiadas)."
                      + form_post("reanalisar", f"<input type='hidden' name='id' value='{pid}'>", "Reanalisar esta partida", "")
                      + "</div>", "/partidas"), 200
    modo = (q.get("v") or ["ambas"])[0]
    if modo not in ("kills", "mortes", "ambas"):
        modo = "ambas"
    tabs = "<div class='tabs'>" + "".join(
        f"<a class='{'on' if modo == v else ''}' href='/partida/{pid}/kills?v={v}'>{rot}</a>"
        for v, rot in (("ambas", "Kills e mortes"), ("kills", "Só kills"), ("mortes", "Só mortes"))) + "</div>"
    mapa_html = mapa_kills_svg(kills, mortes, modo, d.get("mapa"))
    leg = ("<p class='nota'><span style='color:#3ddc97'>●</span> você (kill) → <span style='color:#3ddc97'>✕</span> inimigo abatido · "
           "<span style='color:#ff6b6b'>◇</span> você (morte) ← <span style='color:#ff6b6b'>○</span> quem te matou. "
           "O número é o round; passe o mouse para ver arma e distância. É um mapa de pontos: não uso a imagem do radar do jogo.</p>")
    linhas_k = ""
    for k in kills:
        linhas_k += (f"<tr><td>{k['rnd']}</td><td>{k['t']:.0f}s</td><td>{icone_arma(k['arma'], 22)}{esc(_nome_arma(k['arma']))}</td>"
                     f"<td>{fmt(k.get('dist'), ' m', 0)}</td><td>{fmt(k.get('ttk_ms'), ' ms', 0)}</td>"
                     f"<td>{_tags_kill(k)}</td><td>{esc(k.get('vitima') or '')}</td></tr>")
    linhas_m = ""
    for m in mortes:
        linhas_m += (f"<tr><td>{m['rnd']}</td><td>{fmt(m.get('t'), 's', 0)}</td><td>{icone_arma(m['arma'], 22)}{esc(_nome_arma(m['arma']))}</td>"
                     f"<td>{fmt(m.get('dist'), ' m', 0)}</td><td>{_tags_morte(m)}</td><td>{esc(m.get('atacante') or '')}</td></tr>")
    corpo = topo + tabs + mapa_html + leg
    if modo in ("kills", "ambas"):
        corpo += ("<h2>Como foi cada kill</h2>" + ("<table><tr><th>Round</th><th>Tempo</th><th>Arma</th><th>Distância</th>"
                  "<th title='Do primeiro dano até a morte'>Tempo p/ matar</th><th>Como</th><th>Vítima</th></tr>"
                  + linhas_k + "</table>" if linhas_k else "<div class='vazio'>Nenhuma kill sua nesta partida.</div>"))
    ac = res.get("acertos_det")
    if ac and modo in ("kills", "ambas"):
        tot = sum((ac.get("locais") or {}).values()) or 1
        locais = " · ".join(f"{esc(k)} {100 * v / tot:.0f}%" for k, v in
                            sorted((ac.get("locais") or {}).items(), key=lambda kv: -kv[1]))
        kr = {}
        for k in kills:
            kr[k["rnd"]] = kr.get(k["rnd"], 0) + 1
        linhas_d = "".join(
            f"<tr><td>{x['rnd']}</td><td>{x['dano']}</td><td>{x['acertos']}</td><td>{kr.get(x['rnd'], 0)}</td>"
            f"<td>{fmt(x.get('dist_media'), ' m', 0)}</td>"
            f"<td class='sub'>{esc(', '.join(f'{n}× {l}' for l, n in sorted(x['locais'].items(), key=lambda kv: -kv[1])) or '—')}</td></tr>"
            for x in ac.get("rounds", []))
        corpo += ("<h2>Dano e onde os tiros acertaram</h2>"
                  f"<p class='nota'>Distribuição dos seus acertos: {locais or '—'}.</p>"
                  "<table><tr><th>Round</th><th>Dano</th><th>Acertos</th><th>Kills</th><th>Dist. média</th>"
                  "<th>Onde acertou</th></tr>" + linhas_d + "</table>")
    if modo in ("mortes", "ambas"):
        corpo += ("<h2>Como você morreu</h2>" + ("<table><tr><th>Round</th><th>Tempo</th><th>Arma</th><th>Distância</th>"
                  "<th>Como</th><th>Quem</th></tr>" + linhas_m + "</table>" if linhas_m else "<div class='vazio'>Nenhuma morte.</div>"))
    return pagina("Kills e mortes", corpo, "/partidas"), 200


# --------------------------------------------------------------------------
# Nota de impacto, momentos para rever e mapa de mortes (varias partidas)
# --------------------------------------------------------------------------
TIPOS_MOMENTO = {"sem_atirar": "Morte sem atirar", "rajada": "Rajada longa sem kill", "correndo": "Correndo contra alvo parado",
                 "cego": "Morreu cego", "abertura": "Abertura perdida",
                 "isolado": "Morreu isolado", "sem_troca": "Morte sem troca", "sem_util": "Entrou sem utilitário", "compra": "Compra fora do time"}


def _copiar(texto, rotulo):
    return (f"<button class='sec cp' type='button' data-c=\"{esc(texto)}\" onclick='copia(this)' title=\"{esc(texto)}\">"
            f"{esc(rotulo)}</button>")


_CAMINHOS_DEMO = {}


def _comandos_demo(nome_demo, ir_para):
    if nome_demo not in _CAMINHOS_DEMO:
        _CAMINHOS_DEMO[nome_demo] = _acha_demo(nome_demo) if nome_demo else None
        if len(_CAMINHOS_DEMO) > 200:
            _CAMINHOS_DEMO.clear()
    arq = _CAMINHOS_DEMO[nome_demo]
    abrir = ""
    if arq:
        abrir = _copiar('playdemo "' + str(arq).replace("\\", "/") + '"', "1. copiar: abrir a demo") + " "
    elif nome_demo:
        abrir = _copiar('playdemo "' + nome_demo + '"', "1. copiar: abrir a demo") + " "
    return abrir + _copiar(f"demo_gototick {ir_para}", "2. copiar: ir ao lance")


def tabela_momentos(res, limite=None, nome_demo=None):
    _CAMINHOS_DEMO.clear()
    ms = res.get("momentos")
    if ms is None:
        return None
    nome_demo = nome_demo or (res.get("meta") or {}).get("demo")
    ms = ms[:limite] if limite else ms
    if not ms:
        return "<div class='ok'>✔ Nenhum erro marcante encontrado nesta partida.</div>"
    gcor = {3: "ruim", 2: "", 1: "dados"}
    linhas = "".join(
        f"<tr><td>{m['rnd']}</td><td>{m['t']:.0f}s</td><td>{_pill(TIPOS_MOMENTO.get(m['tipo'], m['tipo']), gcor.get(m.get('gravidade'), ''))}</td>"
        f"<td>{esc(m['texto'])}</td><td>{_nota_html(m.get('nota_round'))}</td><td>{_comandos_demo(nome_demo, m['ir_para'])}</td></tr>"
        for m in ms)
    return ("<table><tr><th>Round</th><th>Tempo</th><th>O que houve</th><th></th><th title='Nota de impacto do round'>Impacto</th>"
            "<th>Comando no jogo</th></tr>" + linhas + "</table>")


NOTA_COMANDOS = ("<p class='nota'>Como usar: abra o CS2, abra o console (tecla <code>'</code> ou <code>\"</code>) e cole o 1º comando para "
                 "abrir a demo. Quando ela carregar, cole o 2º para pular para 5 segundos antes do lance. "
                 "Se a demo já estiver aberta, use só o 2º.</p>")


def bloco_impacto(res):
    im = (res.get("impacto") or {}).get("rounds") or []
    if not im:
        return ""
    media_ = (res.get("impacto") or {}).get("media")
    melhores = sorted(im, key=lambda x: -x["nota"])[:3]
    piores = sorted(im, key=lambda x: x["nota"])[:3]
    graf = grafico_linha([(f"round {i['rnd']}", i["nota"]) for i in im], "Nota de impacto por round", "", "#8b6cff", 0) if len(im) >= 3 else ""
    graf = f"<div style='max-width:640px'>{graf}</div>" if graf else ""

    def lin(i):
        tags = " · ".join(i["tags"]) or "sem ação marcante"
        return (f"<tr><td>{i['rnd']}</td><td>{_nota_html(i['nota'])}</td><td class='sub'>{esc(tags)}</td></tr>")
    todas = "".join(lin(i) for i in im)
    return ("<h2>Impacto por round</h2>"
            f"<div class='cards'><div class='card'><b>{fmt(media_, '', 0)}</b><span>Impacto médio (0-100)</span></div>"
            f"<div class='card'><b>{melhores[0]['rnd']}</b><span>Seu melhor round ({melhores[0]['nota']})</span></div>"
            f"<div class='card'><b>{piores[0]['rnd']}</b><span>Seu pior round ({piores[0]['nota']})</span></div></div>"
            + graf +
            "<details><summary>Ver a nota de cada round e o que pesou</summary><table><tr><th>Round</th><th>Nota</th><th>O que pesou</th></tr>"
            + todas + "</table></details>"
            "<p class='nota'>A nota soma: dano, kills, abrir o round, kills em desvantagem numérica, dano de granada, assistências "
            "e se o round foi ganho (e você sobreviveu). É uma medida própria para comparar os seus rounds entre si, não a nota de outro site.</p>")


def bloco_momentos_partida(pid, res):
    t = tabela_momentos(res, limite=6)
    if t is None:
        return ""
    return ("<h2>Momentos para rever</h2>" + t + NOTA_COMANDOS
            + f"<p><a href='/rever?p={pid}'>Ver todos os momentos desta partida</a> · <a href='/rever'>Momentos de todas as partidas</a></p>")


def pg_rever(q):
    sid = escopo()
    pid_f = (q.get("p") or [""])[0]
    tipo_f = (q.get("t") or [""])[0]
    if pid_f.isdigit():
        todos = armazem.resultados(None, so_id=int(pid_f))
    else:
        todos = list(reversed(armazem.resultados(sid, ultimas=12)))
    tabs = "<div class='tabs'>" + "".join(
        f"<a class='{'on' if tipo_f == k else ''}' href='/rever?t={k}'>{esc(v)}</a>"
        for k, v in (("", "Todos"),) + tuple(TIPOS_MOMENTO.items())) + "</div>" if not pid_f.isdigit() else ""
    blocos, sem = "", 0
    for r in todos:
        res = r["res"]
        if res.get("momentos") is None:
            sem += 1
            continue
        res2 = dict(res)
        if tipo_f in TIPOS_MOMENTO:
            res2["momentos"] = [m for m in res["momentos"] if m["tipo"] == tipo_f]
        if not res2["momentos"]:
            continue
        blocos += (f"<h2><a href='/partida/{r['id']}'>{esc(r['mapa'] or '')} · {data_br(r['data_demo'])}</a></h2>"
                   + tabela_momentos(res2))
    aviso = ""
    if sem:
        aviso = (f"<div class='aviso'>{sem} partida(s) foram analisadas antes desta função existir e ainda não têm momentos. "
                 "Elas serão atualizadas quando você reanalisar (a demo precisa estar numa das pastas vigiadas). "
                 + form_post("reanalisar-todas", "", "Reanalisar essas partidas", "") + "</div>")
    corpo = ("<h1>Momentos para rever</h1><p class='sub'>Rounds com erro: morte sem atirar, rajada longa sem kill, correr contra alvo parado, "
             "morrer cego, aberturas perdidas, morrer longe do time, morte sem troca, entrar sem utilitário e compra fora do time. Cada um vem com o comando para ir direto ao lance na demo.</p>"
             + tabs + aviso + (blocos or "<div class='vazio'>Nenhum momento encontrado com esse filtro.</div>") + NOTA_COMANDOS)
    return pagina("Momentos para rever", corpo, "/rever")


def _zona(x, y, minx, miny, cw, ch, n=8):
    c = min(n - 1, max(0, int((x - minx) / cw)))
    r = min(n - 1, max(0, int((y - miny) / ch)))
    return c, r


def pg_radar(q):
    sid = escopo()
    todos = armazem.resultados(sid)
    mapas = {}
    for r in todos:
        if (r["res"].get("detalhes_mortes") or r["res"].get("kills_det")) is not None:
            mapas[r["mapa"]] = mapas.get(r["mapa"], 0) + 1
    topo = "<h1>Mapa de mortes e kills</h1>"
    if not mapas:
        return pagina("Mapa de mortes", topo + "<div class='vazio'>Analise algumas demos em <a href='/analisar'>Analisar demos</a> para ver onde você mais morre e mata.</div>",
                      "/radar")
    m = (q.get("m") or [""])[0]
    if m not in mapas:
        m = max(mapas, key=lambda k: mapas[k])
    modo = (q.get("v") or ["ambas"])[0]
    if modo not in ("kills", "mortes", "ambas"):
        modo = "ambas"
    tabs = "<div class='tabs'>" + "".join(
        f"<a class='{'on' if k == m else ''}' href='/radar?m={esc(k)}&v={modo}'>{esc(k)} ({n})</a>"
        for k, n in sorted(mapas.items(), key=lambda kv: -kv[1])) + "</div>"
    tabs2 = "<div class='tabs'>" + "".join(
        f"<a class='{'on' if modo == v else ''}' href='/radar?m={esc(m)}&v={v}'>{rot}</a>"
        for v, rot in (("ambas", "Mortes e kills"), ("mortes", "Só mortes"), ("kills", "Só kills"))) + "</div>"
    rs_todas = [r for r in todos if r["mapa"] == m]
    try:
        n_max = int((q.get("n") or ["60"])[0])
    except ValueError:
        n_max = 60
    n_max = n_max if n_max in (30, 60, 0) else 60
    rs = rs_todas[-n_max:] if n_max else rs_todas
    if len(rs_todas) > 30:
        tabs2 += ("<div class='tabs'>" + "".join(
            f"<a class='{'on' if n_max == v else ''}' href='/radar?m={esc(m)}&v={modo}&n={v}'>{rot}</a>"
            for v, rot in ((30, "Últimas 30 partidas"), (60, "Últimas 60"), (0, f"Todas ({len(rs_todas)})"))) + "</div>")
    mortes, kills = [], []
    for r in rs:
        mortes += [x for x in (r["res"].get("detalhes_mortes") or []) if x.get("x") is not None and x.get("y") is not None]
        kills += [x for x in (r["res"].get("kills_det") or []) if x.get("x") is not None and x.get("y") is not None]
    pts = [(x["x"], x["y"]) for x in mortes] + [(x["x"], x["y"]) for x in kills]
    if not pts:
        return pagina("Mapa de mortes", topo + tabs + "<div class='vazio'>Sem posições nesse mapa.</div>", "/radar")
    N = 8
    rad, rad_erro = radar_info(m)
    if rad:                                  # radar do proprio jogo: o mapa inteiro, zonas sobre ele
        w = h = int(rad.get("largura") or 1024)
        sc = ((rad.get("largura") or 1024) / 1024.0) / rad["scale"]
        minx, maxy, ox, oy = rad["pos_x"], rad["pos_y"], 0, 0
        maxx, miny = minx + w / sc, maxy - h / sc
    else:
        minx, maxx = min(p[0] for p in pts), max(p[0] for p in pts)
        miny, maxy = min(p[1] for p in pts), max(p[1] for p in pts)
        w, h, mg = 700, 520, 24
        sc = min((w - 2 * mg) / max(maxx - minx, 1), (h - 2 * mg) / max(maxy - miny, 1))
        ox = mg + ((w - 2 * mg) - (maxx - minx) * sc) / 2
        oy = mg + ((h - 2 * mg) - (maxy - miny) * sc) / 2
    cw, ch = max(maxx - minx, 1) / N, max(maxy - miny, 1) / N

    def X(x):
        return ox + (x - minx) * sc

    def Y(y):
        return h - oy - (y - miny) * sc
    zonas = {}
    for x in mortes:
        z = zonas.setdefault(_zona(x["x"], x["y"], minx, miny, cw, ch, N), {"m": 0, "k": 0, "tipos": {}, "armas": {}})
        z["m"] += 1
        z["tipos"][x.get("tipo") or tipo_de_duelo_hub(x)] = z["tipos"].get(x.get("tipo") or tipo_de_duelo_hub(x), 0) + 1
        a = _nome_arma(x["arma"])
        z["armas"][a] = z["armas"].get(a, 0) + 1
    for x in kills:
        z = zonas.setdefault(_zona(x["x"], x["y"], minx, miny, cw, ch, N), {"m": 0, "k": 0, "tipos": {}, "armas": {}})
        z["k"] += 1
    maxm = max([z["m"] for z in zonas.values()] + [1])
    esc_pt = (w / 700.0) if rad else 1.0
    sv = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Mapa de mortes e kills" style="background:var(--card2);border-radius:12px;width:100%;height:auto;max-width:{820 if rad else 900}px">']
    if rad:
        sv.append(f'<image href="/img/mapa/{esc(m)}.png" width="{w}" height="{h}"/>')
    for (c, r), z in zonas.items():
        if modo != "kills" and z["m"]:
            xa, xb = X(minx + c * cw), X(minx + (c + 1) * cw)
            ya, yb = Y(miny + r * ch), Y(miny + (r + 1) * ch)
            sv.append(f'<rect x="{min(xa, xb):.1f}" y="{min(ya, yb):.1f}" width="{abs(xb - xa):.1f}" height="{abs(yb - ya):.1f}" '
                      f'fill="#ff6b6b" opacity="{0.08 + 0.45 * z["m"] / maxm:.2f}"/>')
    for i in range(N + 1):
        sv.append(f'<line x1="{X(minx + i * cw):.1f}" x2="{X(minx + i * cw):.1f}" y1="{Y(miny):.1f}" y2="{Y(maxy):.1f}" stroke="rgba(128,128,128,.25)"/>'
                  f'<line y1="{Y(miny + i * ch):.1f}" y2="{Y(miny + i * ch):.1f}" x1="{X(minx):.1f}" x2="{X(maxx):.1f}" stroke="rgba(128,128,128,.25)"/>')
    for c in range(N):
        sv.append(f'<text x="{X(minx + (c + .5) * cw):.1f}" y="{h - 6}" fill="var(--mut)" font-size="{11 * esc_pt:.0f}" text-anchor="middle">{"ABCDEFGH"[c]}</text>')
    for r in range(N):
        sv.append(f'<text x="8" y="{Y(miny + (r + .5) * ch) + 4:.1f}" fill="var(--mut)" font-size="{11 * esc_pt:.0f}">{r + 1}</text>')
    if modo in ("kills", "ambas"):
        for x in kills:
            sv.append(f'<circle cx="{X(x["x"]):.1f}" cy="{Y(x["y"]):.1f}" r="{3.2 * esc_pt:.1f}" fill="#3ddc97" opacity=".75">'
                      f'<title>Kill · {esc(_nome_arma(x["arma"]))} · {x.get("dist") or 0:.0f} m</title></circle>')
    if modo in ("mortes", "ambas"):
        for x in mortes:
            cx, cy = X(x["x"]), Y(x["y"])
            sv.append(f'<rect x="{cx - 3.6 * esc_pt:.1f}" y="{cy - 3.6 * esc_pt:.1f}" width="{7.2 * esc_pt:.1f}" height="{7.2 * esc_pt:.1f}" fill="#ff6b6b" opacity=".9" '
                      f'transform="rotate(45 {cx:.1f} {cy:.1f})"><title>Morte · {esc(x.get("tipo") or "")} · {esc(_nome_arma(x["arma"]))} · {x["dist"]:.0f} m</title></rect>')
    sv.append("</svg>")
    top = sorted(zonas.items(), key=lambda kv: (-kv[1]["m"], -kv[1]["k"]))[:8]
    linhas = ""
    for (c, r), z in top:
        if not z["m"] and not z["k"]:
            continue
        tipo = max(z["tipos"].items(), key=lambda kv: kv[1])[0] if z["tipos"] else "—"
        arma = max(z["armas"].items(), key=lambda kv: kv[1])[0] if z["armas"] else "—"
        saldo = z["k"] - z["m"]
        linhas += (f"<tr><td><b>{'ABCDEFGH'[c]}{r + 1}</b></td><td>{z['m']}</td><td>{z['k']}</td>"
                   f"<td class='{'up' if saldo > 0 else 'down' if saldo < 0 else ''}'>{saldo:+d}</td><td>{esc(tipo)}</td><td>{esc(arma)}</td></tr>")
    tipos_tot = {}
    for x in mortes:
        t = x.get("tipo") or tipo_de_duelo_hub(x)
        tipos_tot[t] = tipos_tot.get(t, 0) + 1
    resumo_t = " · ".join(f"{esc(k)}: {v}" for k, v in sorted(tipos_tot.items(), key=lambda kv: -kv[1]))
    corpo = (topo + f"<p class='sub'>{len(rs)} partida(s) em {esc(m)} · {len(mortes)} mortes · {len(kills)} kills. "
             "Cada quadrado do mapa é uma zona (letra = coluna, número = linha); quanto mais vermelho, mais você morre ali.</p>"
             + tabs + tabs2 + "".join(sv)
             + "<p class='nota'><span style='color:#3ddc97'>●</span> onde você estava ao fazer uma kill · "
               "<span style='color:#ff6b6b'>◆</span> onde você estava ao morrer. Passe o mouse para ver arma, tipo de duelo e distância. "
               + ("Fundo: radar lido dos arquivos do seu próprio jogo.</p>" if rad else
                  "Sem o radar do jogo, o mapa é só de pontos e zonas." + (f" Motivo: {esc(rad_erro)}." if rad_erro else "") + "</p>")
             + "<h2>Zonas onde você mais morre</h2>"
             + ("<table><tr><th>Zona</th><th>Mortes</th><th>Kills</th><th>Saldo</th><th>Duelo mais comum</th><th>Arma que mais te mata</th></tr>"
                + linhas + "</table>" if linhas else "<div class='vazio'>Sem dados.</div>")
             + (f"<h2>Em que tipo de duelo você morre</h2><p>{resumo_t}</p>" if resumo_t else "")
             + _bloco_radar_imagens(m, bool(rad))
             + "<p class='nota'>Saldo = kills menos mortes na zona. Zonas com saldo negativo e muitas mortes são as que valem treino ou outra forma de entrar.</p>")
    return pagina("Mapa de mortes", corpo, "/radar")


PASTA_RADARES = armazem.PASTA_DADOS / "radares"
_RADAR_TENTADO = set()


def _pastas_do_jogo():
    aj = armazem.ajustes_todos()
    pastas = [aj.get("pasta_cfg_jogo"), aj.get("pasta_cfg_usuario")]
    with contextlib.suppress(Exception):
        j = config_cs.achar_pasta_jogo_cfg()
        pastas.append(str(j) if j else None)
        c = armazem.ultimas_configs(1)
        if c:
            pastas.append(c[0].get("pasta_jogo"))
    return [x for x in pastas if x]


def iniciar_busca_radares(forcar=False):
    if radar_mapas.STATUS["rodando"]:
        return
    threading.Thread(target=lambda: radar_mapas.buscar(PASTA_RADARES, _pastas_do_jogo()), daemon=True).start()


def _bloco_radar_imagens(mapa, tem):
    if not tem and mapa not in _RADAR_TENTADO:     # primeira vez neste mapa: procura sozinho no jogo
        _RADAR_TENTADO.add(mapa)
        iniciar_busca_radares()
    st = radar_mapas.STATUS
    linhas = "".join(f"<li>{esc(x)}</li>" for x in st["diag"][-12:])
    estado = "Procurando no seu jogo…" if st["rodando"] else ""
    return ("<details" + ("" if tem else " open") + "><summary>Imagens dos mapas (do seu próprio jogo)</summary>"
            + f"<p class='sub'>{estado}</p>"
            + form_post("radar-buscar", "", "Procurar imagens dos mapas no jogo", "sec")
            + (f"<ul class='sub'>{linhas}</ul>" if linhas else "")
            + "<p class='nota'>O programa não traz imagem de mapa: ele lê o radar do seu CS2 (arquivo pak01_dir.vpk) e guarda só no seu PC. "
              f"Você também pode colocar a sua imagem em <code>{esc(str(PASTA_RADARES))}</code> como <code>de_mirage.png</code> "
              "junto de <code>de_mirage.txt</code> com as linhas pos_x, pos_y e scale.</p></details>")


def tipo_de_duelo_hub(m):
    """Partidas analisadas antes do campo 'tipo' existir: calcula o rotulo aqui."""
    if m.get("abertura"):
        return "Abertura de round"
    if m.get("fora_visao"):
        return "Por trás/lado (fora da mira)"
    d = m.get("dist") or 0
    return "Longa distância" if d >= 25 else "Curta distância" if d < 8 else "Média distância"


def partidas_sem_detalhe(todos):
    return [r for r in todos if r["res"].get("kills_det") is None or r["res"].get("momentos") is None]


_INDICE_DEMOS = {"t": 0.0, "mapa": {}}
_LOCK_INDICE = threading.Lock()


def _acha_demo(nome):
    """Caminho da demo pelo nome. O indice das pastas fica em cache por 2 minutos (varrer as pastas a cada linha deixava a pagina lenta)."""
    with _LOCK_INDICE:
        if time.time() - _INDICE_DEMOS["t"] > 120 or nome not in _INDICE_DEMOS["mapa"]:
            if time.time() - _INDICE_DEMOS["t"] > 15 or not _INDICE_DEMOS["mapa"]:
                try:
                    _INDICE_DEMOS["mapa"] = {d.name: d for d in todas_as_demos()}
                except Exception:
                    pass
                _INDICE_DEMOS["t"] = time.time()
        return _INDICE_DEMOS["mapa"].get(nome)


def _celula_bloco(b, ant, chave, casas=0):
    v = b.get(chave)
    if v is None:
        return "<td class='sub'>—</td>"
    suf = metricas_mod.METRICAS[chave][1] if chave in metricas_mod.METRICAS else ""
    seta = ""
    if ant is not None and ant.get(chave) is not None:
        dif = v - ant[chave]
        if abs(dif) >= 10 ** -casas:
            melhor = metricas_mod.METRICAS[chave][2] if chave in metricas_mod.METRICAS else "alto"
            bom = (dif > 0) == (melhor == "alto")
            seta = f" <small class='{'up' if bom else 'down'}'>{'▲' if dif > 0 else '▼'}{abs(dif):.{casas}f}</small>"
    return f"<td>{v:.{casas}f}{esc(suf)}{seta}</td>"


def _sinal(n, sufixo=""):
    if n is None:
        return "—"
    cor = "var(--ok)" if n > 0 else "var(--ruim)" if n < 0 else "inherit"
    seta = "▲" if n > 0 else "▼" if n < 0 else "■"
    return f"<span style='color:{cor};font-weight:600'>{seta} {n:+,}{sufixo}</span>".replace(",", ".")


def _texto_sobre(cor):
    """Branco ou preto, o que ler melhor sobre a cor de fundo."""
    c = cor.lstrip("#")
    r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    return "#111" if (0.299 * r + 0.587 * g + 0.114 * b) > 150 else "#fff"


def _selo_rating(valor, com_nome=True):
    """Selo do CS Rating com a cor da faixa do jogo (cinza, azul-claro, azul, roxo, rosa, vermelho, dourado)."""
    nome, cor = pont_mod.faixa_premier(valor)
    selo = (f"<span class='selo' style='background:{cor};color:{_texto_sobre(cor)}' title='Faixa {esc(nome)}'>"
            f"{pont_mod.fmt_rating(valor)}</span>")
    return selo + (f" <span class='nota'>{esc(nome)}</span>" if com_nome else "")


def _selo_rank(n):
    """Selo do rank Competitivo/Wingman com a cor do grupo (Prata, Ouro Nova, Mestre Guardião, Águia, Supremo, Global)."""
    cor = pont_mod.cor_rank(n)
    return f"<span class='selo' style='background:{cor};color:{_texto_sobre(cor)}'>{esc(pont_mod.nome_rank(n))}</span>"


def bloco_pontuacao(res):
    """Card da pagina da partida: rank/CS Rating e se a partida subiu ou desceu a pontuacao."""
    p = (res or {}).get("pontuacao")
    if not p:
        return ""
    tipo, rot = p["tipo"], pont_mod.ROTULO.get(p["tipo"], p["tipo"])
    placar = p.get("placar") or [0, 0]
    resultado = {"vitoria": "Vitória", "derrota": "Derrota", "empate": "Empate"}.get(p.get("resultado"), "")
    parcial = "" if p.get("completa", True) else " <span class='nota'>(a demo termina antes do fim da partida: valor estimado pelo placar até ali)</span>"
    if tipo == "premier":
        if not p.get("valor"):
            return ("<h2>Pontuação (Premier)</h2><div class='vazio'>Você ainda não tinha CS Rating nesta partida "
                    "(o Premier libera o rating depois de 10 partidas).</div>")
        corpo = f"<p>CS Rating ao começar: {_selo_rating(p['valor'])}"
        if p.get("depois"):
            corpo += f" → ao terminar: {_selo_rating(p['depois'])} &nbsp; {_sinal(p.get('delta'))}"
        corpo += f"</p><p class='nota'>{resultado} {placar[0]}–{placar[1]}.{parcial}"
        if p.get("se_vitoria"):
            corpo += (f" Se tivesse vencido: {_sinal(p['se_vitoria'] - p['valor'])}; se perdesse: {_sinal(p['se_derrota'] - p['valor'])}"
                      f"; empate: {_sinal(p['se_empate'] - p['valor'])}.")
        if p.get("lobby_medio"):
            dif = p["valor"] - p["lobby_medio"]
            corpo += (f" Rating médio dos outros jogadores: {pont_mod.fmt_rating(p['lobby_medio'])} "
                      f"({'você acima' if dif > 0 else 'você abaixo'} por {pont_mod.fmt_rating(abs(dif))}).")
        corpo += "</p>"
    else:
        if not p.get("valor"):
            return f"<h2>Pontuação ({rot})</h2><div class='vazio'>Você estava sem rank nesta partida.</div>"
        corpo = (f"<p>Rank ao começar: {_selo_rank(p['valor'])} ({p['valor']}/18) · {resultado} {placar[0]}–{placar[1]}.{parcial}</p>"
                 "<p class='nota'>No Competitivo/Wingman o jogo não divulga os pontos: a mudança de rank aparece na tela "
                 "<a href='/evolucao'>Evolução</a>, comparando com a próxima partida analisada.</p>")
    return f"<h2>Pontuação ({rot})</h2><div class='resumo'>{corpo}</div>"


def secao_nivel(todos):
    """Evolucao: suas medias recentes contra a media da faixa de CS Rating em que voce esta."""
    por = pont_mod.serie(todos)
    lista = [x for x in por.get("premier", []) if x["valor"] > 0]
    if not lista:
        return ""
    atual = lista[-1].get("depois") or lista[-1]["valor"]
    ref = pont_mod.media_da_faixa(atual)
    rec = [r["res"] for r in todos[-10:] if (r["res"].get("pontuacao") or {}).get("tipo") == "premier"] or [r["res"] for r in todos[-10:]]
    g = [x.get("geral") or {} for x in rec]
    rounds = sum(x.get("rounds", 0) for x in g)
    if not ref or not rounds:
        return ""

    def media(ch):
        v = [x[ch] for x in g if isinstance(x.get(ch), (int, float))]
        return sum(v) / len(v) if v else None
    seu = {"hs": media("hs_pct"), "adr": media("adr"), "kd": media("kd"), "kpr": sum(x.get("kills", 0) for x in g) / rounds}
    linhas = ""
    for ch, rot, suf, casas in (("adr", "Dano por round (ADR)", "", 0), ("kd", "K/D", "", 2), ("hs", "Headshot nas kills", "%", 0),
                                ("kpr", "Kills por round", "", 2)):
        v = seu.get(ch)
        if v is None:
            continue
        d = v - ref[ch]
        lim = {"adr": 3, "kd": 0.05, "hs": 3, "kpr": 0.04}[ch]
        cor = "var(--ok)" if d >= lim else "var(--ruim)" if d <= -lim else "inherit"
        seta = "▲" if d >= lim else "▼" if d <= -lim else "■"
        linhas += (f"<tr><td>{rot}</td><td><b>{v:.{casas}f}{suf}</b></td><td>{ref[ch]:.{casas}f}{suf}</td>"
                   f"<td style='color:{cor};font-weight:600'>{seta} {d:+.{casas}f}{suf}</td></tr>")
    return (f"<h2>Você contra a sua faixa</h2><p class='sub'>Suas últimas {len(g)} partidas contra a média de quem joga na faixa "
            f"<b>{esc(ref['faixa'])}</b> do Premier.</p>"
            "<table><tr><th></th><th>Você</th><th>Média da faixa</th><th>Diferença</th></tr>" + linhas + "</table>"
            "<p class='nota'>Referência aproximada: médias de partidas Premier de usuários do "
            "<a target='_blank' href='https://metabot.gg/en/cs2/stats-by-level'>MetaBot</a> (amostra pequena, só de quem usa a ferramenta). "
            "Use para se situar, não como meta. Ficar abaixo em um número e acima em outro é normal.</p>")


def secao_pontuacao(todos):
    """Secao da Evolucao: CS Rating (Premier) e rank (Competitivo/Wingman) ao longo das partidas, com subidas e descidas."""
    por = pont_mod.serie(todos)
    if not por:
        return ""
    html = "<h2>Pontuação e rank</h2>"
    html += "<p class='nota'>Lido da própria demo (só partidas do Valve trazem isso).</p>"
    for tipo in ("premier", "competitivo", "wingman"):
        lista = por.get(tipo)
        if not lista:
            continue
        rot = pont_mod.ROTULO[tipo]
        com = [x for x in lista if x["valor"] > 0]
        if not com:
            html += f"<h3>{rot}</h3><div class='vazio'>Ainda sem rank nas partidas analisadas.</div>"
            continue
        ult = com[-1]
        if tipo == "premier":
            atual = ult.get("depois") or ult["valor"]
            melhor = max([x["valor"] for x in com] + [x["depois"] for x in com if x.get("depois")])
            saldo = atual - com[0]["valor"]
            ult_delta = next((x["delta"] for x in reversed(lista) if x.get("delta") is not None), None)
            cards = ("<div class='cards'>"
                     f"<div class='card'><b>{_selo_rating(atual, False)}</b><span>CS Rating atual (estimado após a última partida)</span></div>"
                     f"<div class='card'><b>{_sinal(ult_delta)}</b><span>Última partida</span></div>"
                     f"<div class='card'><b>{_selo_rating(melhor, False)}</b><span>Maior rating</span></div>"
                     f"<div class='card'><b>{_sinal(saldo)}</b><span>Desde a 1ª partida analisada</span></div></div>")
            graf = _grafico_linha([(x["data"], x["valor"]) for x in com] + ([("", ult["depois"])] if ult.get("depois") else []),
                                  rotulo="CS Rating ao longo das partidas", fmt=pont_mod.fmt_rating)
            linhas = ""
            for x in reversed(lista[-15:]):
                res_txt = {"vitoria": "Vitória", "derrota": "Derrota", "empate": "Empate"}.get(x["resultado"], "")
                pl = f" {x['placar'][0]}–{x['placar'][1]}" if x.get("placar") else ""
                linhas += (f"<tr><td>{data_br(x['data'])}</td><td>{esc(x['mapa'] or '')}</td><td>{res_txt}{pl}{'' if x['completa'] else '*'}</td>"
                           f"<td>{_selo_rating(x['valor'], False) if x['valor'] else '—'}</td><td>{_sinal(x['delta'])}</td>"
                           f"<td>{_sinal(x['mudou'])}</td><td><a href='/partida/{x['id']}'>abrir</a></td></tr>")
            tab = ("<table><tr><th>Data</th><th>Mapa</th><th>Resultado</th><th>Rating ao começar</th><th title='Calculado pelo placar da demo'>Esta partida</th>"
                   "<th title='Diferença até a próxima partida analisada (inclui partidas que você não analisou)'>Até a próxima</th><th></th></tr>"
                   + linhas + "</table><p class='nota'>* a demo termina antes do fim: valor estimado pelo placar até ali.</p>")
            html += f"<h3>{rot}</h3>" + cards + graf + tab
        else:
            anterior = com[-2]["valor"] if len(com) > 1 else None
            tend = (ult["valor"] - anterior) if anterior is not None else None
            cards = ("<div class='cards'>"
                     f"<div class='card'><b>{_selo_rank(ult['valor'])}</b><span>Rank atual ({ult['valor']}/18)</span></div>"
                     f"<div class='card'><b>{_sinal(tend, ' rank' if tend and abs(tend) == 1 else ' ranks')}</b><span>Mudança desde a partida anterior</span></div>"
                     f"<div class='card'><b>{_selo_rank(max(x['valor'] for x in com))}</b><span>Maior rank</span></div></div>")
            graf = _grafico_linha([(x["data"], x["valor"]) for x in com], rotulo=f"Rank {rot} ao longo das partidas", fmt=pont_mod.nome_rank)
            nomes_res = {"vitoria": "Vitória", "derrota": "Derrota", "empate": "Empate"}
            linhas = "".join(f"<tr><td>{data_br(x['data'])}</td><td>{esc(x['mapa'] or '')}</td>"
                             f"<td>{nomes_res.get(x['resultado'], '')}</td><td>{_selo_rank(x['valor'])}</td>"
                             f"<td>{_sinal(x['mudou'])}</td><td><a href='/partida/{x['id']}'>abrir</a></td></tr>" for x in reversed(lista[-15:]))
            html += f"<h3>{rot}</h3>" + cards + graf + ("<table><tr><th>Data</th><th>Mapa</th><th>Resultado</th><th>Rank</th><th>Mudou depois</th><th></th></tr>"
                                                         + linhas + "</table>")
    return html


def pg_evolucao():
    sid = escopo()
    todos = armazem.resultados(sid)
    topo = "<h1>Evolução</h1><div class='sub'>Você está melhorando? Aqui está a resposta, primeiro em resumo e depois em detalhes.</div>"
    if len(todos) < 2:
        return pagina("Evolução", topo + "<div class='aviso'>Preciso de pelo menos 2 partidas analisadas para mostrar a evolução. "
                      "Analise mais demos em <a href='/analisar'>Analisar demos</a>.</div>", "/evolucao")
    tam = 5 if len(todos) < 30 else 10 if len(todos) < 80 else metricas_mod.TAMANHO_BLOCO
    bl = metricas_mod.blocos(todos, tam)
    cols = [("kd", "K/D", 2), ("adr", "ADR", 0), ("hs_kills", "HS kills", 0), ("hs_acertos", "HS/acerto", 0),
            ("ttk", "Tempo p/ matar", 0), ("rifle_parado", "Acerta parado", 0), ("rifle_correndo", "Corre atirando", 0),
            ("sem_atirar", "Morte sem atirar", 0), ("abertura", "Abertura", 0)]
    explica = {"kd": "Kills ÷ mortes", "adr": "Dano médio por round", "hs_kills": "% das kills com tiro na cabeça",
               "hs_acertos": "% dos acertos que foram na cabeça", "ttk": "Tempo entre o 1º acerto e a kill (menor é melhor)",
               "rifle_parado": "% de rajadas de rifle que acertam quando você está parado",
               "rifle_correndo": "% de rajadas que acertam quando você está correndo",
               "sem_atirar": "% das mortes sem nenhum tiro seu (menor é melhor)", "abertura": "% dos duelos de abertura ganhos"}
    cab = "".join(f"<th title='{esc(explica.get(c, ''))}'>{esc(r)}</th>" for c, r, _ in cols)
    # resumo em palavras: ultimas N partidas contra as N anteriores
    k = max(2, min(5, len(todos) // 2))
    ult, ant_ = todos[-k:], todos[-2 * k:-k]
    itens = ""
    if ant_:
        for ch, nome in (("kd", "K/D"), ("adr", "Dano por round"), ("rifle_parado", "Rifle acertando parado"),
                         ("sem_atirar", "Mortes sem atirar"), ("abertura", "Duelos de abertura ganhos"),
                         ("mortes_trocadas", "Mortes trocadas por um companheiro")):
            a1, a0 = metricas_mod.media_metrica(ult, ch), metricas_mod.media_metrica(ant_, ch)
            if a1 is None or a0 is None:
                continue
            melhor = metricas_mod.METRICAS[ch][2] == "alto"
            suf = metricas_mod.METRICAS[ch][1]
            d = a1 - a0
            if abs(d) < max(0.02 * abs(a0), 0.01):
                ic, tx = "➖", "estável"
            elif (d > 0) == melhor:
                ic, tx = "✅", "melhorou"
            else:
                ic, tx = "🔻", "piorou"
            itens += f"<li><i>{ic}</i><span>{esc(nome)}: <b>{a0:.1f}{esc(suf)} → {a1:.1f}{esc(suf)}</b> — {tx}</span></li>"
    resumo_e = (f"<div class='resumo'><h3>Em resumo</h3><p class='sub'>Suas últimas {k} partidas comparadas com as {k} anteriores.</p>"
                f"<ul>{itens}</ul></div>") if itens else ""
    linhas = ""
    for i, b in enumerate(bl):
        ant = bl[i - 1] if i else None
        rot = f"{b['de']}–{b['ate']}" + ("" if b["completo"] else " (em andamento)")
        celulas = "".join(_celula_bloco(b, ant, c, casas) for c, _, casas in cols)
        linhas += (f"<tr><td><b>{esc(rot)}</b><div class='sub'>{data_br(b['inicio'])[:10]} → {data_br(b['fim'])[:10]}</div></td>"
                   f"<td>{b['n']}</td>{celulas}</tr>")
    tabela_b = (f"<h2>Detalhes: a cada {tam} partidas</h2><p class='sub'>Passe o mouse sobre o título de uma coluna para ver o que ela mede.</p><table><tr><th>Partidas</th><th>Jogos</th>{cab}</tr>"
                f"{linhas}</table><p class='nota'>As setas comparam com o bloco anterior (verde = melhorou, vermelho = piorou, "
                "considerando que em algumas métricas menos é melhor). Métricas como tempo para matar só existem em partidas "
                "analisadas na versão nova.</p>")

    def pts_bloco(chave):
        return [(f"{b['de']}-{b['ate']}", b.get(chave)) for b in bl]

    graf_b = (f"<p class='nota'>Os gráficos por bloco aparecem quando houver 2 blocos ({2 * tam} partidas); até lá, veja a evolução "
              "partida a partida abaixo.</p>" if len(bl) < 2 else "") + ("" if len(bl) < 2 else "<div class='grid2'>" + grafico_linha(pts_bloco("kd"), "K/D por bloco", casas=2)
              + grafico_linha(pts_bloco("adr"), "ADR por bloco", casas=0, cor="#3ddc97")
              + grafico_linha(pts_bloco("rifle_parado"), "Rifle: acerta parado (%)", casas=0, cor="#ffb84c")
              + grafico_linha(pts_bloco("sem_atirar"), "Mortes sem atirar (%)", casas=0, cor="#ff6b6b") + "</div>")

    def pts_partida(chave):
        return [(f"{data_br(r['data_demo'])[:5]} {r['mapa'] or ''}", metricas_mod.valor(r["res"], chave)) for r in todos]

    graf_p = ("<h2>Partida a partida</h2><div class='grid2'>" + grafico_linha(pts_partida("kd"), "K/D", casas=2)
              + grafico_linha(pts_partida("adr"), "ADR", casas=0, cor="#3ddc97") + "</div>")
    mp = metricas_mod.por_mapa(todos)
    linhas_m = "".join(f"<tr><td><b>{esc(m['mapa'])}</b></td><td>{m['partidas']}</td><td>{m['kd']:.2f}</td>"
                       f"<td>{fmt(m['adr'], '', 0)}</td><td>{fmt(m['hs'])}</td><td>{fmt(m['abertura'])}</td>"
                       f"<td>{fmt(m['sem_atirar'])}</td></tr>" for m in mp)
    tabela_m = ("<h2>Por mapa</h2><table><tr><th>Mapa</th><th>Partidas</th><th>K/D</th><th>ADR</th><th>HS kills</th>"
                "<th>Abertura ganha</th><th>Morte sem atirar</th></tr>" + linhas_m + "</table>")
    velhas = partidas_sem_detalhe(todos)
    aviso = ""
    if velhas:
        aviso = (f"<div class='aviso'>{len(velhas)} partida(s) foram analisadas antes das métricas novas "
                 "(tempo para matar, kills detalhadas). "
                 + form_post("reanalisar-todas", "", "Reanalisar essas partidas", "")
                 + " <span class='sub'>As demos precisam estar nas pastas vigiadas.</span></div>")
    return pagina("Evolução", topo + aviso + resumo_e + secao_pontuacao(todos) + secao_nivel(todos) + graf_p + tabela_b + graf_b + tabela_m, "/evolucao")


# ---- plano de treino semanal ----
DIAS_SEMANA = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]


def _plano_carregar():
    try:
        return json.loads(armazem.ajuste_get("plano_treino") or "null")
    except ValueError:
        return None


def _plano_guardar(p):
    armazem.ajuste_set("plano_treino", json.dumps(p, ensure_ascii=False))


def plano_atual(forcar=False):
    """Plano vigente; cria um novo se nao ha, se venceu (7 dias) ou se pediram. None se faltam partidas."""
    sid = escopo()
    todos = armazem.resultados(sid)
    p = _plano_carregar()
    vencido = (not p) or p.get("steamid") != (sid or "") or date.today().isoformat() > p.get("valido_ate", "")
    if (vencido or forcar) and len(todos) >= 3:
        if p and p.get("itens"):
            try:
                hist = json.loads(armazem.ajuste_get("plano_historico") or "[]")
            except ValueError:
                hist = []
            hist.append({"criado": p["criado"], "itens": [i["titulo"] for i in p["itens"] if i.get("metrica")],
                         "avaliacao": metricas_mod.avaliar_plano(p, todos),
                         "feitos": sum(len(v) for v in (p.get("feito") or {}).values())})
            armazem.ajuste_set("plano_historico", json.dumps(hist[-8:], ensure_ascii=False))
        p = metricas_mod.gerar_plano(todos)
        p["steamid"] = sid or ""
        _plano_guardar(p)
    return p if p and p.get("steamid", "") == (sid or "") else None


def card_treino_hoje():
    """Resumo para a pagina inicial: o que treinar hoje."""
    try:
        p = plano_atual()
    except Exception:
        return ""
    if not p:
        return ""
    hoje = date.today()
    itens = metricas_mod.itens_de_hoje(p, hoje)
    feitos = p.get("feito") or {}
    pend = [i for i in itens if hoje.isoformat() not in feitos.get(i["id"], [])]
    if not itens:
        return ""
    txt = ("Tudo feito hoje 🎉" if not pend else "Hoje: " + ", ".join(f"{esc(i['titulo'])} ({i['minutos']} min)" for i in pend))
    return f"<div class='ok'>🎯 <b>Treino do dia</b> — {txt} · <a href='/treino'>abrir plano</a></div>"


def _meta_carregar():
    try:
        m = json.loads(armazem.ajuste_get("meta_pessoal") or "null")
    except ValueError:
        return None
    return m if isinstance(m, dict) and m.get("metrica") in metricas_mod.METRICAS else None


def _brl(v):
    return "R$ " + f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _grafico_linha(pontos, largura=640, altura=120, rotulo='Valor do inventário ao longo do tempo', fmt=None):
    if len(pontos) < 2:
        return ""
    fmt = fmt or _brl
    vals = [v for _, v in pontos]
    lo, hi = min(vals), max(vals)
    if hi - lo < 0.01:
        lo, hi = lo - 1, hi + 1
    n = len(pontos)
    xy = [(8 + (largura - 16) * i / (n - 1), altura - 14 - (altura - 28) * (v - lo) / (hi - lo)) for i, (_, v) in enumerate(pontos)]
    linha = " ".join(f"{x:.1f},{y:.1f}" for x, y in xy)
    return (f"<div class='graf'><svg viewBox='0 0 {largura} {altura}' role='img' aria-label='{esc(rotulo)}'>"
            f"<polyline points='{linha}' fill='none' stroke='var(--ac)' stroke-width='2.2' stroke-linejoin='round'/>"
            f"<circle cx='{xy[-1][0]:.1f}' cy='{xy[-1][1]:.1f}' r='3.6' fill='var(--ac)'/>"
            f"<text x='8' y='12' fill='var(--mut)' font-size='11'>{esc(fmt(hi))}</text>"
            f"<text x='8' y='{altura - 2}' fill='var(--mut)' font-size='11'>{esc(fmt(lo))} · {esc(pontos[0][0])} → {esc(pontos[-1][0])}</text>"
            f"</svg></div>")


def _num_q(txt):
    try:
        return float(str(txt).replace(",", ".")) if str(txt).strip() else None
    except ValueError:
        return None


def pg_inventario(q):
    def P(k, padrao=""):
        return (q.get(k) or [padrao])[0].strip()

    meu = steam_do_usuario()
    lista = inv_mod.amigos()
    opcoes = ([(meu, "Meu inventário")] if meu else []) + [(a["sid"], a.get("nome") or a["sid"]) for a in lista]
    sid = P("de") if P("de") in {o[0] for o in opcoes} else (opcoes[0][0] if opcoes else "")
    topo = ("<h1>Skins</h1><div class='sub'>Seu inventário do CS2 e quanto ele vale. Só leitura: o programa nunca pede senha "
            "nem mexe na sua conta da Steam.</div>")
    abas = "<nav class='abas' aria-label='Inventário de'>" + "".join(
        f"<a class='btn {'' if v == sid else 'sec'}' href='/inventario?de={v}'>{esc(n)}</a> " for v, n in opcoes) + "</nav>"
    add = ("<details><summary>Adicionar um amigo</summary><p class='nota'>Cole o link do perfil dele (ou o SteamID). "
           "Só dá para ver se ele deixou o inventário <b>público</b>. O link de troca é opcional: serve para abrir a troca "
           "direto no Steam (no perfil dele → Trocar → “Quem pode me enviar ofertas de troca?”).</p>"
           + form_post("inv-amigo-add", "<input type='text' name='nome' placeholder='Apelido' aria-label='Apelido' style='width:140px'> "
                       "<input type='text' name='perfil' placeholder='Link do perfil ou SteamID' aria-label='Perfil' style='width:260px'> "
                       "<input type='text' name='troca' placeholder='Link de troca (opcional)' aria-label='Link de troca' style='width:240px'>",
                       "Adicionar") + "</details>")
    if not sid:
        return pagina("Skins", topo + "<div class='aviso'>Não sei qual é o seu SteamID ainda. Informe-o em "
                      "<a href='/ajustes'>Ajustes</a> ou adicione um perfil abaixo.</div>" + add, "/inventario")
    r = inv_mod.consultar(sid, P("atualizar") == "1")
    itens = r["itens"]
    dono = next((n for v, n in opcoes if v == sid), sid)
    if r.get("erro") and not itens:
        return pagina("Skins", topo + abas + f"<div class='aviso'>{esc(r['erro'])}</div>"
                      f"<p><a class='btn' href='/inventario?de={sid}&atualizar=1'>Tentar de novo</a></p>" + add, "/inventario")
    inv_mod.completar_precos(itens)
    ativo, aviso_p = inv_mod.buscando_precos()
    for it in itens:
        it["_v"] = inv_mod.preco_de(it["nome"]) if it["vendavel"] else None
    vendaveis = [i for i in itens if i["vendavel"]]
    com_preco = sum(1 for i in vendaveis if i["_v"] is not None)
    total = sum(i["_v"] * i["qtd"] for i in itens if i["_v"] is not None)
    qtd_total = sum(i["qtd"] for i in itens)
    completo = bool(vendaveis) and com_preco == len(vendaveis)
    if completo:
        inv_mod.registrar_valor(sid, total)
    status = ""
    if vendaveis and not completo:
        status = (f"<div class='aviso'>Preços: {com_preco} de {len(vendaveis)} itens já foram consultados"
                  + (" — buscando os outros em segundo plano, recarregue a página em alguns instantes." if ativo else ".")
                  + (f" {esc(aviso_p)}" if aviso_p else "") + " O total é parcial até terminar.</div>")
    if r.get("erro"):
        status += f"<div class='aviso'>{esc(r['erro'])}</div>"
    quando = time.strftime("%d/%m %H:%M", time.localtime(r["quando"])) if r.get("quando") else "-"
    cards = (f"<div class='cards'><div class='card'><b>{_brl(total)}</b><span>valor estimado (Mercado da Steam)</span></div>"
             f"<div class='card'><b>{qtd_total}</b><span>itens no inventário</span></div>"
             f"<div class='card'><b>{len(itens)}</b><span>itens diferentes</span></div>"
             f"<div class='card'><b>{quando}</b><span>última leitura</span></div></div>")

    # ---- filtros
    busca, tipo, rar, desg = P("busca").lower(), P("tipo"), P("rar"), P("desg")
    so_troca, so_st, vmin, vmax = P("troca") == "1", P("st") == "1", _num_q(P("min")), _num_q(P("max"))
    ordem = P("o", "valor") if P("o", "valor") in ("valor", "nome", "raridade", "qtd") else "valor"
    vista = P("v", "grade") if P("v", "grade") in ("grade", "lista", "grupos") else "grade"

    def passa(i):
        if busca and busca not in i["nome"].lower() and busca not in i["exibir"].lower():
            return False
        if tipo and i["categoria"] != tipo:
            return False
        if rar and i["cor"].lower() != rar:
            return False
        if desg and i["desgaste"] != desg:
            return False
        if so_troca and not i["negociavel"]:
            return False
        if so_st and not inv_mod.e_stattrak(i["nome"]):
            return False
        vt = (i["_v"] or 0) * i["qtd"]
        if vmin is not None and vt < vmin:
            return False
        if vmax is not None and vt > vmax:
            return False
        return True

    vis = [i for i in itens if passa(i)]
    chave = {"valor": lambda i: (-((i["_v"] or 0) * i["qtd"]), i["nome"]),
             "nome": lambda i: (i["exibir"].lower(),),
             "raridade": lambda i: (-inv_mod.RANK_COR.get(i["cor"].lower(), 0), -((i["_v"] or 0) * i["qtd"])),
             "qtd": lambda i: (-i["qtd"], i["nome"])}[ordem]
    vis.sort(key=chave)

    def op(valores, atual, vazio="Todos"):
        return f"<option value=''>{vazio}</option>" + "".join(
            f"<option value='{esc(v)}'{' selected' if v == atual else ''}>{esc(t)}</option>" for v, t in valores)

    tipos = sorted({(i["categoria"], i["categoria"]) for i in itens if i["categoria"]})
    raras = sorted({(i["cor"].lower(), i["raridade"]) for i in itens if i["cor"] and i["raridade"]},
                   key=lambda t: -inv_mod.RANK_COR.get(t[0], 0))
    desgs = sorted({(i["desgaste"], i["desgaste"]) for i in itens if i["desgaste"]})
    ordens = [("valor", "Maior valor"), ("raridade", "Raridade"), ("nome", "Nome (A–Z)"), ("qtd", "Quantidade")]
    vistas = [("grade", "Grade"), ("lista", "Lista"), ("grupos", "Por categoria")]
    filtros = (f"<form method='get' action='/inventario' class='filtros'><input type='hidden' name='de' value='{sid}'>"
               f"<input type='search' name='busca' value='{esc(P('busca'))}' placeholder='Buscar por nome…' aria-label='Buscar por nome'>"
               f"<select name='tipo' aria-label='Tipo' onchange='this.form.submit()'>{op(tipos, tipo, 'Todos os tipos')}</select>"
               f"<select name='rar' aria-label='Raridade' onchange='this.form.submit()'>{op(raras, rar, 'Todas as raridades')}</select>"
               f"<select name='desg' aria-label='Desgaste' onchange='this.form.submit()'>{op(desgs, desg, 'Qualquer desgaste')}</select>"
               f"<input type='text' name='min' value='{esc(P('min'))}' placeholder='R$ mín.' aria-label='Valor mínimo' style='width:80px'>"
               f"<input type='text' name='max' value='{esc(P('max'))}' placeholder='R$ máx.' aria-label='Valor máximo' style='width:80px'>"
               f"<label class='chk'><input type='checkbox' name='troca' value='1'{' checked' if so_troca else ''} onchange='this.form.submit()'> Só negociáveis</label>"
               f"<label class='chk'><input type='checkbox' name='st' value='1'{' checked' if so_st else ''} onchange='this.form.submit()'> StatTrak™</label>"
               f"<select name='o' aria-label='Ordenar por' onchange='this.form.submit()'>"
               + "".join(f"<option value='{v}'{' selected' if v == ordem else ''}>Ordenar: {t}</option>" for v, t in ordens) + "</select>"
               "<span class='seg' role='group' aria-label='Visualização'>"
               + "".join(f"<button name='v' value='{v}' class='{'on' if v == vista else ''}' aria-pressed='{str(v == vista).lower()}'>{t}</button>"
                         for v, t in vistas) + "</span>"
               f"<button>Filtrar</button> <a class='btn sec' href='/inventario?de={sid}&v={vista}'>Limpar</a></form>")

    def card(i):
        cor = f"#{i['cor']}" if i["cor"] else "var(--stroke)"
        img = inv_mod.url_icone(i["icone"], 128)
        imgh = (f"<img src='{esc(img)}' width='96' height='96' loading='lazy' alt='' onerror=\"this.style.visibility='hidden'\">" if img
                else "")
        if not i["vendavel"]:
            preco = "<span class='pill'>não vendável</span>"
        elif i["_v"] is None:
            preco = "<span class='nota'>consultando…</span>"
        else:
            preco = f"<b>{_brl(i['_v'])}</b>" + (f"<span class='nota'> × {i['qtd']} = {_brl(i['_v'] * i['qtd'])}</span>" if i["qtd"] > 1 else "")
        marcas = ("" if i["negociavel"] else "<span class='pill' title='Em espera ou preso à conta: não dá para trocar agora'>sem troca</span> ")
        marcas += "<span class='pill'>StatTrak™</span> " if inv_mod.e_stattrak(i["nome"]) else ""
        qt = f"<span class='qtd'>×{i['qtd']}</span>" if i["qtd"] > 1 else ""
        return (f"<div class='sk' style='border-top-color:{cor}' title='{esc(i['nome'])}'>{qt}{imgh}"
                f"<div class='skn'>{esc(i['exibir'])}</div><div class='nota'>{esc(i['desgaste'] or i['categoria'])}</div>"
                f"<div class='skp'>{preco}</div><div>{marcas}</div></div>")

    def linha(i):
        cor = f" style='color:#{i['cor']}'" if i["cor"] else ""
        img = inv_mod.url_icone(i["icone"])
        imgh = (f"<img src='{esc(img)}' width='44' height='44' loading='lazy' alt='' onerror=\"this.style.visibility='hidden'\" "
                "style='vertical-align:middle;margin-right:8px'>") if img else ""
        if not i["vendavel"]:
            preco = "<span class='pill'>não vendável</span>"
        elif i["_v"] is None:
            preco = "<span class='nota'>consultando…</span>"
        else:
            preco = _brl(i["_v"]) + (f"<div class='nota'>× {i['qtd']} = {_brl(i['_v'] * i['qtd'])}</div>" if i["qtd"] > 1 else "")
        trav = "" if i["negociavel"] else " <span class='pill' title='Em espera ou preso à conta'>sem troca</span>"
        return (f"<tr><td>{imgh}<b{cor}>{esc(i['exibir'])}</b>{trav}<div class='sub'>{esc(i['tipo'])}</div></td>"
                f"<td>{i['qtd']}</td><td>{preco}</td></tr>")

    def valor_de(lst):
        return sum((i["_v"] or 0) * i["qtd"] for i in lst)

    if not vis:
        corpo = "<div class='vazio'>Nenhum item com esses filtros. <a href='/inventario?de=%s'>Limpar filtros</a></div>" % sid
    elif vista == "lista":
        corpo = "<table><tr><th>Item</th><th>Qtd</th><th>Preço</th></tr>" + "".join(linha(i) for i in vis) + "</table>"
    elif vista == "grupos":
        grupos: dict = {}
        for i in vis:
            grupos.setdefault(i["categoria"] or "Outros", []).append(i)
        corpo = "".join(
            f"<details open class='grp'><summary><b>{esc(g)}</b> · {sum(x['qtd'] for x in l)} itens · {_brl(valor_de(l))}</summary>"
            f"<div class='skgrid'>{''.join(card(i) for i in l)}</div></details>"
            for g, l in sorted(grupos.items(), key=lambda t: -valor_de(t[1])))
    else:
        corpo = f"<div class='skgrid'>{''.join(card(i) for i in vis)}</div>"

    filtrando = len(vis) != len(itens)
    resumo = (f"<p class='nota'>Mostrando {len(vis)} de {len(itens)} itens diferentes"
              + (f" · valor do que está na tela: <b>{_brl(valor_de(vis))}</b>" if filtrando else "") + "</p>")

    # ---- destaque: valor por tipo e mais valiosos
    destaque = ""
    if total > 0 and not filtrando:
        por_tipo: dict = {}
        for i in itens:
            por_tipo[i["categoria"] or "Outros"] = por_tipo.get(i["categoria"] or "Outros", 0) + (i["_v"] or 0) * i["qtd"]
        barras = "".join(
            f"<div class='bar'><span>{esc(t)}</span><div><i style='width:{max(2, v / total * 100):.0f}%'></i></div><em>{_brl(v)}</em></div>"
            for t, v in sorted(por_tipo.items(), key=lambda t: -t[1])[:6] if v > 0)
        top = sorted([i for i in itens if i["_v"] is not None], key=lambda i: -(i["_v"] * i["qtd"]))[:5]
        destaque = ("<div class='grid2'><div class='graf'><b>Valor por tipo</b>" + barras + "</div>"
                    "<div class='graf'><b>Os 5 mais valiosos</b><ol class='top5'>"
                    + "".join(f"<li>{esc(i['exibir'])} <span>{_brl(i['_v'] * i['qtd'])}</span></li>" for i in top) + "</ol></div></div>")
    hist = inv_mod.historico(sid)
    graf = (f"<h2>Valor ao longo do tempo</h2>{_grafico_linha(hist)}" if len(hist) >= 2 else
            "<p class='nota'>O gráfico do valor ao longo do tempo aparece depois de dois dias com o inventário completo.</p>")

    extra = ""
    amigo = next((a for a in lista if a["sid"] == sid), None)
    if amigo:
        link_t = inv_mod.link_de_troca_valido(amigo.get("troca", ""))
        perfil = f"https://steamcommunity.com/profiles/{sid}/"
        extra = (f"<p><a class='btn' href='{esc(link_t or perfil + 'inventory/#730')}' target='_blank' rel='noopener'>"
                 + ("Abrir troca no Steam" if link_t else "Abrir o inventário dele no Steam") + "</a> "
                 + form_post("inv-amigo-del", f"<input type='hidden' name='sid' value='{sid}'>", "Remover amigo", "sec",
                             confirmar="Remover este amigo da lista?") + "</p>"
                 + ("" if link_t else "<p class='nota'>Sem link de troca salvo: adicione o amigo de novo com o mesmo perfil e o link dele "
                    "para abrir a oferta direto.</p>"))
    comparacao = ""
    if amigo and meu and meu != sid:
        rm = inv_mod.consultar(meu)
        mine = {i["nome"]: i for i in rm["itens"]}
        for i in mine.values():
            i["_v"] = inv_mod.preco_de(i["nome"]) if i["vendavel"] else None
        deles = {i["nome"]: i for i in itens}
        so_dele = sorted((i for n, i in deles.items() if n not in mine), key=lambda i: -((i["_v"] or 0) * i["qtd"]))[:8]
        so_meu = sorted((i for n, i in mine.items() if n not in deles), key=lambda i: -((i["_v"] or 0) * i["qtd"]))[:8]
        comuns = [n for n in deles if n in mine]
        tot_meu = sum((i["_v"] or 0) * i["qtd"] for i in mine.values())

        def lista_c(lst):
            return ("<ul>" + "".join(f"<li>{esc(i['exibir'])}" + (f" <span class='nota'>{_brl(i['_v'] * i['qtd'])}</span>" if i["_v"] is not None else "")
                                     + "</li>" for i in lst) + "</ul>") if lst else "<p class='nota'>Nenhum.</p>"
        comparacao = (f"<h2>Comparar com o meu</h2><div class='cards'><div class='card'><b>{_brl(tot_meu)}</b><span>meu inventário</span></div>"
                      f"<div class='card'><b>{_brl(total)}</b><span>de {esc(dono)}</span></div>"
                      f"<div class='card'><b>{len(comuns)}</b><span>itens em comum</span></div></div>"
                      f"<div class='grid2'><div class='graf'><b>Ele tem e eu não</b>{lista_c(so_dele)}</div>"
                      f"<div class='graf'><b>Eu tenho e ele não</b>{lista_c(so_meu)}</div></div>"
                      + ("<p class='nota'>Os totais podem estar parciais enquanto os preços são consultados.</p>" if not completo else ""))
    return pagina("Skins", topo + abas + f"<h2>{esc(dono)}</h2>" + status + cards + destaque
                  + f"<p><a class='btn sec' href='/inventario?de={sid}&atualizar=1'>Atualizar agora</a></p>"
                  + filtros + resumo + corpo + extra + comparacao + graf + add
                  + "<p class='nota'>Preços do Mercado da Steam em reais (menor preço de venda). São estimativas: o valor que você "
                    "recebe numa venda é menor por causa das taxas da Steam, e itens fora do Mercado não têm preço aqui. "
                    "Este programa não é afiliado à Valve.</p>", "/inventario")


def pg_feedback():
    repo = repo_github()
    base = f"https://github.com/{repo}/issues/new" if repo else ""
    ver = quote(VERSAO)
    if base:
        botoes = (f"<p><a class='btn' href='{base}?template=bug.yml&versao={ver}' target='_blank' rel='noopener'>Reportar um problema</a> "
                  f"<a class='btn sec' href='{base}?template=sugestao.yml&versao={ver}' target='_blank' rel='noopener'>Sugerir uma melhoria</a> "
                  f"<a class='btn sec' href='https://github.com/{repo}/issues' target='_blank' rel='noopener'>Ver o que já foi enviado</a></p>")
    else:
        botoes = "<div class='aviso'>Esta versão ainda não sabe o endereço do projeto no GitHub; o botão aparece na versão instalada.</div>"
    return pagina("Feedback", "<h1>Feedback</h1><div class='sub'>Conte o que não funciona ou o que ajudaria. Isso decide o que vem a seguir.</div>"
                  + botoes +
                  "<h2>Como funciona</h2><ol><li>O botão abre um formulário no GitHub (precisa de uma conta gratuita lá).</li>"
                  "<li>Se for um problema, abra <a href='/diagnostico'>o relatório de diagnóstico</a>, copie o texto e cole no formulário. "
                  "Ele não tem senhas, links de troca nem dados pessoais.</li>"
                  "<li>Cada pedido recebe uma etiqueta (problema ou sugestão) e entra na triagem. Dê 👍 nos que também são seus: "
                  "os mais votados passam na frente.</li></ol>"
                  "<p class='nota'>O programa <b>não envia nada sozinho</b>: só você decide o que publicar. Veja também a "
                  "<a href='/glossario'>ajuda com os termos</a>.</p>", "/feedback")


def pg_meta():
    sid = escopo()
    todos = armazem.resultados(sid)
    topo = ("<h1>Meta pessoal</h1><div class='sub'>Escolha um foco e o Hub acompanha só ele, usando as partidas analisadas "
            "a partir do dia em que você criou a meta.</div>")
    m = _meta_carregar()
    if not m:
        if len(todos) < 3:
            return pagina("Meta", topo + "<div class='aviso'>Preciso de pelo menos 3 partidas analisadas para saber de onde você parte. "
                          "Analise mais demos em <a href='/analisar'>Analisar demos</a>.</div>", "/meta")
        ops = ""
        for ch, (rot, suf, melhor, _) in metricas_mod.METRICAS.items():
            v = metricas_mod.base_da_meta(todos, ch)
            if v is None:
                continue
            ops += (f"<option value='{esc(ch)}'>{esc(rot)} — hoje {v:g}{esc(suf)} ({'quanto maior melhor' if melhor == 'alto' else 'quanto menor melhor'})</option>")
        if not ops:
            return pagina("Meta", topo + "<div class='aviso'>Ainda não há números suficientes nas partidas analisadas.</div>", "/meta")
        form = (f'<form method="post" action="/acao/meta-salvar"><input type="hidden" name="t" value="{E.token}">'
                f'<h2>Qual é o seu foco?</h2><p><select name="metrica">{ops}</select></p>'
                "<p class='sub'>Valor que você quer alcançar (deixe em branco para o Hub sugerir um):</p>"
                "<p><input type='number' step='any' name='alvo' placeholder='ex.: 70' style='max-width:200px'></p>"
                "<button>Começar a meta</button></form>")
        ex = ("<p class='nota'>Exemplos: <b>Rifle: acerta parado</b> para treinar mirar parado; <b>Mortes sem atirar</b> para pré-mirar melhor; "
              "<b>Duelos de abertura ganhos</b> para entrar com mais confiança.</p>")
        return pagina("Meta", topo + form + ex, "/meta")
    a = metricas_mod.avaliar_meta(m, todos)
    suf = a["sufixo"]

    def f(v):
        return "—" if v is None else f"{v:g}{suf}"
    cards = ("<div class='cards'>"
             f"<div class='card'><b>{esc(f(a['baseline']))}</b><span>Ponto de partida ({esc(data_br(m['criado']))})</span></div>"
             f"<div class='card'><b>{esc(f(a['atual']))}</b><span>Agora (média das últimas 5 desde a meta)</span></div>"
             f"<div class='card'><b>{esc(f(a['alvo']))}</b><span>Meta ({'subir' if a['melhor'] == 'alto' else 'baixar'})</span></div>"
             f"<div class='card'><b>{a['n']}</b><span>Partidas contadas</span></div></div>")
    if a["atual"] is None:
        estado = "<div class='aviso'>Ainda não há partida analisada depois de criar a meta. Jogue, analise a demo e volte aqui.</div>"
    elif a["bateu"]:
        estado = "<div class='dica p3'><h3>Meta batida! 🎯</h3><p>Você chegou no valor que queria. Que tal escolher o próximo foco?</p></div>"
    else:
        estado = f"<h2>Progresso</h2>{barra(a['progresso'], '#4cd68a')}<p class='sub'>{(a['progresso'] or 0):.0f}% do caminho até a meta.</p>"
    graf = grafico_linha(a["serie"], f"{a['rotulo']} por partida (desde a meta)", suf, "#4cc2ff", 1)
    dica = ""
    cfg = metricas_mod.FRACOS.get(m["metrica"])
    if cfg:
        dica = (f"<h2>Como treinar</h2><div class='dica p3'><h3>{esc(cfg['titulo'])}</h3><p>{esc(cfg['como'])}</p>"
                f"<p class='sub'>Mapa sugerido: {esc(cfg['mapa'])} · {cfg['minutos']} min por dia.</p></div>")
    fim = form_post("meta-encerrar", "", "Encerrar e escolher outra meta", "sec", "Encerrar esta meta?")
    return pagina("Meta", topo + f"<h2>{esc(a['rotulo'])}</h2>" + cards + estado + graf + dica + "<p>" + fim + "</p>", "/meta")


OFICINA_MAPAS = ("Aim Botz", "Recoil Master", "Yprac", "5E Prac", "AIM Map 1v1", "Deathmatch")


def links_oficina(texto):
    """Links de busca na Oficina do Steam para os mapas de treino citados em 'texto'. (Deathmatch e do proprio jogo: sem link.)"""
    out = []
    for nome in OFICINA_MAPAS:
        if nome.lower() in (texto or "").lower() and nome != "Deathmatch":
            termo = quote(nome.replace(" 1v1", ""), safe="")
            url = f"https://steamcommunity.com/workshop/browse/?appid=730&searchtext={termo}&browsesort=textsearch&section=readytouseitems"
            out.append(f"<a class='btn sec' target='_blank' href='{esc(url)}'>Abrir {esc(nome)} na Oficina</a>")
    return " ".join(out)


def pg_treino():
    p = plano_atual()
    sid = escopo()
    todos = armazem.resultados(sid)
    topo = "<h1>Plano de treino</h1><div class='sub'>Montado a partir dos seus pontos fracos nas últimas partidas e renovado a cada semana.</div>"
    if not p:
        return pagina("Treino", topo + "<div class='aviso'>Preciso de pelo menos 3 partidas analisadas para montar o seu plano. "
                      "Analise mais demos em <a href='/analisar'>Analisar demos</a>.</div>", "/treino")
    hoje = date.today()
    feitos = p.get("feito") or {}
    itens_hoje = metricas_mod.itens_de_hoje(p, hoje)
    linhas_hoje = ""
    for it in itens_hoje:
        feito = hoje.isoformat() in feitos.get(it["id"], [])
        botao = ("<span class='pill ok'>feito hoje ✔</span> " if feito else "") + form_post(
            "treino-feito", f"<input type='hidden' name='id' value='{esc(it['id'])}'>",
            "Desmarcar" if feito else "Marcar como feito", "sec" if feito else "")
        linhas_hoje += (f"<tr><td><b>{esc(it['titulo'])}</b><div class='sub'>{esc(it['mapa'])}</div><div style='margin-top:6px'>{links_oficina(it['mapa'])}</div></td>"
                        f"<td>{it['minutos']} min</td><td>{botao}</td></tr>")
    total_min = sum(i["minutos"] for i in itens_hoje)
    hoje_html = (f"<h2>Hoje ({DIAS_SEMANA[hoje.weekday()]}) · {total_min} min</h2><table><tr><th>Treino</th><th>Tempo</th><th></th></tr>"
                 + linhas_hoje + "</table>")
    # semana
    cab = ""
    for i, dia_nome in enumerate(DIAS_SEMANA):
        estilo = " style='color:var(--ac)'" if i == hoje.weekday() else ""
        cab += f"<th{estilo}>{dia_nome}</th>"
    sem = ""
    for it in p["itens"]:
        cel = ""
        for dia in range(7):
            marca = "●" if dia in it.get("dias", []) else ""
            cel += f"<td>{marca}</td>"
        sem += f"<tr><td>{esc(it['titulo'])}</td>{cel}</tr>"
    semana_html = f"<h2>Semana</h2><table><tr><th>Treino</th>{cab}</tr>{sem}</table>"
    # detalhes
    ava = {a["id"]: a for a in metricas_mod.avaliar_plano(p, todos)}
    det = ""
    for it in p["itens"]:
        a = ava.get(it["id"])
        prog = ""
        if it.get("metrica"):
            rot, suf, melhor, _ = metricas_mod.METRICAS[it["metrica"]]
            prog = (f"<p class='nota'>{esc(rot)}: antes <b>{it['baseline']:.0f}{esc(suf)}</b> · meta <b>{it['alvo']:.0f}{esc(suf)}</b>")
            if a and a["atual"] is not None:
                cls = "ok" if a["melhorou"] else "ruim" if a["melhorou"] is False else ""
                prog += f" · depois do plano <span class='pill {cls}'>{a['atual']:.0f}{esc(suf)}</span> ({a['n']} partidas)"
            else:
                prog += " · <span class='sub'>aguardando 2 partidas novas para medir o efeito</span>"
            prog += "</p>"
        det += (f"<div class='dica p3'><h3>{esc(it['titulo'])} · {it['minutos']} min</h3>"
                f"<p><b>Onde:</b> {esc(it['mapa'])} {links_oficina(it['mapa'])}</p><p><b>Como:</b> {esc(it['como'])}</p>"
                f"<p class='sub'>Por quê: {esc(it['motivo'])}</p>{prog}</div>")
    feitos_sem = sum(len(v) for v in feitos.values())
    cab_plano = (f"<p class='nota'>Plano de {data_br(p['criado'] + ' 00:00')[:10]} até {data_br(p['valido_ate'] + ' 00:00')[:10]}, baseado nas "
                 f"suas últimas {p.get('n_partidas_base', 0)} partidas. Treinos marcados: <b>{feitos_sem}</b>. "
                 + form_post("treino-novo", "", "Gerar plano novo agora", "sec", "Gerar um plano novo agora? O atual vai para o histórico.") + "</p>")
    try:
        hist = json.loads(armazem.ajuste_get("plano_historico") or "[]")
    except ValueError:
        hist = []
    hist_html = ""
    if hist:
        itens_h = ""
        for h in reversed(hist):
            res_h = ", ".join(
                f"{esc(metricas_mod.METRICAS[a['id']][0])}: {a['baseline']:.0f} → {a['atual']:.0f}"
                for a in h.get("avaliacao", []) if a.get("atual") is not None and a["id"] in metricas_mod.METRICAS) or "sem partidas novas para medir"
            itens_h += (f"<li>{data_br(h['criado'] + ' 00:00')[:10]} · {h.get('feitos', 0)} treinos marcados · {res_h}</li>")
        hist_html = f"<details><summary>Planos anteriores</summary><ul>{itens_h}</ul></details>"
    nota = ("<p class='nota'>Os mapas de treino (Aim Botz, Recoil Master, Yprac, 5E Prac) são mapas da Oficina do Steam "
            "feitos pela comunidade; o CS2 Coach só sugere, não baixa nada. Treinar em mapa da Oficina não conta nos números do Hub.</p>")
    return pagina("Treino", topo + cab_plano + hoje_html + semana_html + "<h2>O plano</h2>" + det + hist_html + nota, "/treino")


def pg_armas(q):
    ord_ = (q.get("ord") or ["nota"])[0]
    if ord_ not in armas_mod.ORDENACOES:
        ord_ = "nota"
    mapa = (q.get("mapa") or [""])[0]
    ult = (q.get("ult") or [""])[0]
    ultimas = int(ult) if ult.isdigit() else None
    sincronizar_sessoes()
    sid = escopo()
    agreg = armazem.armas_agregadas(sid, mapa or None, ultimas)
    if not agreg:
        return pagina("Armas", "<h1>Armas</h1><div class='vazio'>Ainda não há partidas analisadas. "
                      "Use <a href='/analisar'>Analisar demos</a>.</div>", "/armas")
    rk = armas_mod.ranking(agreg)
    fogo = armas_mod.ordenar([a for a in rk if a.get("tipo") == "arma"], ord_)
    outras = armas_mod.ordenar([a for a in rk if a.get("tipo") != "arma"], "dano")

    def link(**kw):
        p = {"ord": ord_, "mapa": mapa, "ult": ult}
        p.update(kw)
        return "/armas?" + "&".join(f"{k}={quote(str(v))}" for k, v in p.items() if v)

    abas = "".join(f'<a href="{link(ord=k)}" class="{"on" if k == ord_ else ""}">{esc(v[0])}</a>'
                   for k, v in armas_mod.ORDENACOES.items())
    periodo = "".join(f'<a href="{link(ult=v)}" class="{"on" if v == ult else ""}">{n}</a>'
                      for v, n in (("", "Todas as partidas"), ("10", "Últimas 10"), ("5", "Últimas 5")))
    mapas = armazem.mapas_disponiveis(sid)
    mapas_html = "".join(f'<a href="{link(mapa=m)}" class="{"on" if m == mapa else ""}">{esc(m)}</a>' for m in mapas)
    if mapas:
        mapas_html = f'<a href="{link(mapa="")}" class="{"" if mapa else "on"}">Todos os mapas</a>' + mapas_html
    melhores = [a for a in fogo if a["nota"] is not None][:3] if ord_ == "nota" else [a for a in fogo if not a["amostra_pequena"]][:3]
    cards = ""
    for i, a in enumerate(melhores, 1):
        extra = f"nota {a['nota']:.0f}" if a["nota"] is not None else f"{a['dano']} de dano"
        cards += (f"<div class='card'><b>{i}º {esc(a['nome'])}</b><span>{extra} · precisão {fmt(a['precisao'])} · "
                  f"{fmt(a['dano_por_tiro'], '', 1)} dano/tiro · {fmt(a['hs_pct'])} HS</span></div>")
    com_nota = sorted([a for a in fogo if a.get("nota") is not None], key=lambda a: -a["nota"])
    resumo_a = ""
    if len(com_nota) >= 2:
        top, pior = com_nota[0], com_nota[-1]
        resumo_a = (f"<div class='resumo'><h3>Em resumo</h3><ul>"
                    f"<li><i>🏆</i><span>Sua melhor arma é a <b>{esc(top['nome'])}</b> (nota {top['nota']:.0f} de 100). Use-a nos rounds em que puder escolher.</span></li>"
                    f"<li><i>🎯</i><span>A que menos rende é a <b>{esc(pior['nome'])}</b> (nota {pior['nota']:.0f}). "
                    "Treine-a no mapa de treino ou prefira outra quando tiver dinheiro.</span></li></ul></div>")
    elif len(com_nota) == 1:
        resumo_a = f"<div class='resumo'><h3>Em resumo</h3><p>Sua melhor arma até agora é a <b>{esc(com_nota[0]['nome'])}</b>. Jogue mais partidas para comparar com as outras.</p></div>"
    corpo = ("<h1>Armas</h1><div class='sub'>Dano causado por arma e ranking das suas melhores armas "
             f"({len(armazem.listar_partidas(sid, mapa or None, ultimas))} partidas consideradas).</div>"
             f"<div class='tabs'>{periodo}</div>" + (f"<div class='tabs'>{mapas_html}</div>" if mapas_html else "")
             + resumo_a
             + (f"<h2>Pódio</h2><div class='cards'>{cards}</div>" if cards else "")
             + f"<h2>Ranking</h2><div class='tabs'>Ordenar por: {abas}</div>"
             + tabela_armas(fogo, com_partidas=True, links=True)
             + "<p class='nota'><b>O que é a nota?</b> Uma nota de 0 a 100 que compara as suas armas entre si (não com outros jogadores): "
               "quanto mais alta, melhor você rende com ela. Só entram armas com 40 ou mais tiros. Granadas, faca e Zeus aparecem abaixo.</p>"
               "<details class='av'><summary>Como a nota é calculada (detalhe técnico)</summary><p class='nota'>Média de quatro percentis entre as suas armas — dano por tiro, "
               "precisão (tiros que acertam), % de headshot e kills por 100 tiros.<br><b>Ao vivo:</b> as sessões do painel ao vivo que ainda não têm demo "
               "entram nos totais de tiros e kills (indicados como “+N ao vivo”), mas não têm acertos nem dano, então "
               "não entram nas porcentagens nem na nota. Quando você analisa a demo, ela substitui a sessão (sem duplicar).</p></details>"
             + ("<h2>Granadas, faca e outros</h2>" + tabela_armas(outras, com_partidas=True) if outras else ""))
    return pagina("Armas", corpo, "/armas")


def pg_arma(nome):
    sid = escopo()
    linhas = armazem.arma_por_partida(nome, sid)
    if not linhas:
        return pagina("Arma", "<h1>Arma não encontrada</h1><a href='/armas'>Voltar</a>", "/armas"), 404
    n = armas_mod.nome_arma(nome)
    pts_dano, pts_prec, corpo_tab = [], [], ""
    for r in linhas:
        m = armas_mod.metricas(r)
        rot = f"{data_br(r['data_demo'])[:5]} {r['mapa'] or ''}"
        if r["tiros"] >= 10:
            pts_dano.append((rot, m["dano_por_tiro"]))
            pts_prec.append((rot, m["precisao"]))
        corpo_tab += (f"<tr><td><a href='/partida/{r['partida_id']}'>{data_br(r['data_demo'])}</a></td><td>{esc(r['mapa'] or '')}</td>"
                      f"<td>{r['tiros']}</td><td>{fmt(m['precisao'])}</td><td>{r['dano']}</td><td>{fmt(m['dano_por_tiro'], '', 1)}</td>"
                      f"<td>{r['kills']}</td><td>{fmt(m['hs_pct'])}</td></tr>")
    corpo = (f"<p><a href='/armas'>← Armas</a></p><h1>{esc(n)}</h1><div class='sub'>Desempenho partida a partida "
             "(gráficos usam partidas com 10+ tiros nesta arma).</div><div class='grid2'>"
             + grafico_linha(pts_prec, "Precisão (tiros que acertam)", "%", "#4cc2ff")
             + grafico_linha(pts_dano, "Dano por tiro", "", "#4cd68a", 1) + "</div>"
             "<h2>Por partida</h2><table><tr><th>Data</th><th>Mapa</th><th>Tiros</th><th>Precisão</th><th>Dano</th>"
             "<th>Dano/tiro</th><th>Kills</th><th>HS</th></tr>" + corpo_tab + "</table>")
    return pagina(n, corpo, "/armas"), 200


def pg_configuracoes():
    aj = armazem.ajustes_todos()
    aviso_leitura = ""
    nova = None
    try:                                   # sempre le de novo ao abrir a pagina (cai fora rapido: sao poucos arquivos)
        with _LOCK_CONFIG:
            nova = config_cs.ler_configuracoes(aj.get("pasta_cfg_usuario") or None, aj.get("pasta_cfg_jogo") or None)
            if nova.get("arquivos"):
                armazem.salvar_config(nova)
            else:
                aviso_leitura = "".join(f"<div class='aviso'>{esc(a)}</div>" for a in nova.get("avisos", []))
    except Exception:
        nova = None
    leituras = armazem.ultimas_configs(30)
    if not leituras:
        try:
            conf = config_cs.ler_configuracoes(aj.get("pasta_cfg_usuario") or None, aj.get("pasta_cfg_jogo") or None)
            armazem.salvar_config(conf)
            leituras = armazem.ultimas_configs(30)
        except Exception as exc:  # leitura e opcional: a pagina deve abrir mesmo se falhar
            return pagina("Configurações", f"<h1>Configurações</h1><div class='aviso'>Não consegui ler as configurações: "
                          f"{esc(str(exc))}</div>", "/configuracoes")
    conf = leituras[0]
    if nova and nova.get("arquivos"):      # pastas, avisos e arquivos mostrados sao sempre os da leitura de agora
        conf = dict(conf)
        for k in ("avisos", "pasta_usuario", "pasta_jogo", "pastas_lidas", "arquivos"):
            conf[k] = nova.get(k)
        conf["lido_em"] = nova.get("lido_em") or conf["lido_em"]
    sid = escopo()
    hist = armazem.historico(sid)
    rk = armas_mod.ranking(armazem.armas_agregadas(sid))
    tips, ok, r = config_cs.sugestoes(conf, ajustes_config(), hist, rk)

    cab = ("<h1>Configurações do CS2</h1><div class='sub'>O Hub lê os arquivos do seu jogo, explica cada ajuste em português "
           "e sugere mudanças. Ele <b>só lê</b>: nada é alterado nos seus arquivos. "
           f"Última leitura: {data_br(conf['lido_em'])}.</div><p>"
           + form_post("ler-config", "", "Reler configurações agora") + "</p>")
    _vistos = set()
    avisos = aviso_leitura + "".join(f"<div class='aviso'>{esc(a)}</div>" for a in conf.get("avisos", [])
                                     if not (a in _vistos or _vistos.add(a)) and f"<div class='aviso'>{esc(a)}</div>" not in aviso_leitura)
    if conf.get("pasta_usuario") or conf.get("pasta_jogo"):
        avisos += ("<div class='ok'>Lendo de: " + esc(conf.get("pasta_usuario") or "—") + " (usuário) · "
                   + esc(conf.get("pasta_jogo") or "—") + " (jogo)</div>")
    arqs = conf.get("arquivos") or []
    if arqs:
        linhas_a = "".join(f"<tr><td>{esc(a['nome'])}</td><td>{esc(a['modificado'])}</td><td class='sub'>{esc(a['pasta'])}</td></tr>"
                           for a in arqs)
        avisos += ("<details><summary>Arquivos lidos agora e quando o jogo os gravou</summary>"
                   "<table><tr><th>Arquivo</th><th>Gravado em</th><th>Pasta</th></tr>" + linhas_a + "</table>"
                   "<p class='nota'>O CS2 só grava as opções no disco quando você fecha o jogo (ou digita "
                   "<code>host_writeconfig</code> no console). Se mudou a sensibilidade e a data acima é antiga, "
                   "digite esse comando no console do jogo e clique em “Reler configurações agora”. "
                   "Se o autoexec.cfg tiver <code>sensitivity</code>, o valor do arquivo gravado mais recentemente é o que vale.</p></details>")

    def card(v, l, ajuda=""):
        return (f"<div class='card'><b>{esc(str(v))}</b><span>{esc(l)}</span>"
                + (f"<div class='expl'>{esc(ajuda)}</div>" if ajuda else "") + "</div>")

    cs = []
    if r.get("sensibilidade") is not None:
        origem = "" if r.get("sens_origem") == "arquivos do jogo" else f" (veio de: {r['sens_origem']})"
        cs.append(card(r["sensibilidade"], "Sensibilidade normal" + origem,
                       "Quanto a mira gira por movimento do mouse, no dia a dia (rifle, pistola...)."))
    else:
        cs.append(card("não achei", "Sensibilidade normal",
                       "Informe em Ajustes. O jogo costuma guardá-la no arquivo cs2_user_convars."))
    if r.get("zoom_ratio") is not None:
        extra = f" → sens com luneta {r['sens_zoom']}" if r.get("sens_zoom") else ""
        cs.append(card(r["zoom_ratio"], "Multiplicador da luneta (AWP/scout)" + extra,
                       "Com a luneta aberta, a sensibilidade é multiplicada por este número (e também depende do zoom). "
                       "1.0 = sem redução extra."))
    if r.get("edpi"):
        cs.append(card(r["edpi"], "eDPI (sens × DPI)",
                       "Número que permite comparar sua sensibilidade com a de outros jogadores, mesmo com mouses diferentes. "
                       "A faixa mais comum fica entre 600 e 1200."))
        cs.append(card(f"{r['cm_360']} cm", "Para girar 360°",
                       "Quanto você precisa deslizar o mouse para dar uma volta completa. Menos cm = mira mais rápida."))
    elif r.get("sensibilidade") is not None:
        cs.append(card("—", "eDPI", "Informe o DPI do mouse em Ajustes para calcular."))
    if r.get("resolucao"):
        cs.append(card(r["resolucao"], "Resolução", "Tamanho da imagem do jogo. Menor = mais FPS e inimigos mais largos."))
    if r.get("taxa_jogo_hz"):
        cs.append(card(f"{r['taxa_jogo_hz']} Hz", "Taxa de atualização no jogo",
                       "Quantas vezes por segundo a tela se atualiza. Deve ser igual ao Hz do seu monitor."))
    if r.get("fps_max") is not None:
        cs.append(card(int(r["fps_max"]), "Limite de FPS (fps_max)", "0 significa sem limite (o ideal para reduzir atraso)."))
    if r.get("mira_estilo") is not None:
        cs.append(card(r["mira_estilo"], "Estilo da mira",
                       "4 e 5 são estáticas (não abrem ao atirar); 0 a 3 mudam conforme o movimento."))
    resumo_html = ("<h2>Resumo: os números que mais importam</h2><div class='cards' style='grid-template-columns:repeat(auto-fit,minmax(230px,1fr))'>"
                   + "".join(cs) + "</div>")

    sug = "<h2>Sugestões de alteração</h2>"
    n_dados = sum(1 for x in tips if x.get("dados"))
    if len(hist) < 3:
        sug += (f"<div class='aviso'>Você tem {len(hist)} partida(s) analisada(s). Com <b>3 ou mais</b>, o Hub passa a cruzar "
                "suas configurações com o seu desempenho (acerto parado, mortes sem atirar, AWP...) e a sugerir ajustes "
                "personalizados. Quanto mais partidas, mais confiáveis ficam.</div>")
    elif n_dados:
        sug += f"<p class='nota'>{n_dados} sugestão(ões) abaixo vêm dos seus dados (selo roxo).</p>"
    if tips:
        for t in tips:
            selo = f"<span class='pill dados' title='{esc(t.get('base', ''))}'>baseada nas suas partidas</span>" if t.get("dados") else ""
            como = ""
            if t.get("como"):
                if ">" in t["como"]:      # caminho de menu
                    como = f"<p><b>Como fazer:</b> no menu do jogo, vá em <span class='cmd'>{esc(t['como'])}</span></p>"
                else:                     # comando de console
                    como = (f"<p><b>Como fazer:</b> abra o console do jogo (tecla ´ ou ') e digite "
                            f"<span class='cmd'>{esc(t['como'])}</span>. Para ficar salvo, ponha essa linha no seu autoexec.cfg.</p>")
            sug += (f"<div class='dica p{t['prioridade']}'><h3>{esc(t['titulo'])} <span class='pill'>{esc(t['categoria'])}</span> {selo}</h3>"
                    f"<p class='sub'><b>Hoje:</b> {esc(t['atual'])}</p><p><b>Sugestão:</b> {esc(t['sugestao'])}</p>"
                    f"<p><b>Por quê:</b> {esc(t['porque'])}</p>{como}</div>")
    else:
        sug += "<div class='vazio'>Nenhuma sugestão para o que foi encontrado nos arquivos.</div>"
    sug += "".join(f"<div class='ok'>✔ {esc(o)}</div>" for o in ok)
    sug += ("<p class='nota'>Prioridade: borda vermelha = vale mudar logo; amarela = vale testar; azul = preferência pessoal. "
            "São pistas baseadas em práticas comuns, não regras: mude <b>uma coisa de cada vez</b> e use a comparação abaixo "
            "para ver se suas partidas melhoraram. Se o DPI ou o Hz do monitor estiverem errados em "
            "<a href='/ajustes'>Ajustes</a>, algumas sugestões saem erradas.</p>")

    chrono = armazem.configs_cronologicas()
    mud = config_cs.mudancas(chrono)
    comp = "<h2>O que você mudou e como foram suas partidas</h2>"
    if mud:
        moms = armazem.momentos_partidas()
        for h in hist:
            h["momento"] = (moms.get(h.get("id")) or {}).get("momento")
        ad = config_cs.antes_depois(mud, hist)
        comp += "<table><tr><th>Quando</th><th>O que mudou</th><th>Antes da mudança</th><th>Depois da mudança</th><th>Diferença</th></tr>"
        for m in reversed(ad):
            itens = "<br>".join(f"{nome_chave(k)}: {esc(str(a))} → <b>{esc(str(b))}</b>" for k, a, b in m["itens"])
            da, dd = desempenho_armas(m["antes"]["ids"]), desempenho_armas(m["depois"]["ids"])

            def lado(x, d):
                linhas_ = [f"{x['n']} partida(s)", f"ADR {fmt(x['adr'], '', 0)} · K/D {fmt(x['kd'], '', 2)} · HS {fmt(x['hs'])}"]
                linhas_.append("Rifles: " + (f"{d['rifles'][0]:.0f}% acertam ({d['rifles'][1]} tiros)" if d["rifles"] else "poucos tiros"))
                linhas_.append("AWP: " + (f"{d['awp'][0]:.0f}% acertam ({d['awp'][1]} tiros)" if d["awp"] else "poucos tiros"))
                return "<br>".join(linhas_)

            def delta(nome, a, b, suf="", casas=0, inverter=False):
                if a is None or b is None:
                    return ""
                dif = b - a
                bom = dif < 0 if inverter else dif > 0
                cls = "up" if bom and abs(dif) >= 0.5 * 10 ** -casas else "down" if (not bom) and abs(dif) >= 0.5 * 10 ** -casas else ""
                seta = "▲" if dif > 0 else "▼" if dif < 0 else "•"
                return f"<div class='{cls}'>{nome}: {seta} {abs(dif):.{casas}f}{suf}</div>"
            dif_html = (delta("ADR", m["antes"]["adr"], m["depois"]["adr"]) + delta("K/D", m["antes"]["kd"], m["depois"]["kd"], "", 2)
                        + delta("HS", m["antes"]["hs"], m["depois"]["hs"], " pts")
                        + delta("Rifles", da["rifles"][0] if da["rifles"] else None, dd["rifles"][0] if dd["rifles"] else None, " pts")
                        + delta("AWP", da["awp"][0] if da["awp"] else None, dd["awp"][0] if dd["awp"] else None, " pts"))
            aviso = "" if m["confiavel"] else "<br><span class='pill'>poucas partidas: não conclua nada ainda</span>"
            fim = f"<br>até {data_br(m['ate'])}" if m.get("ate") else "<br>até agora"
            comp += (f"<tr><td>{data_br(m['para'])}{fim}</td><td>{itens}</td><td>{lado(m['antes'], da)}</td>"
                     f"<td>{lado(m['depois'], dd)}{aviso}</td><td>{dif_html or '—'}</td></tr>")
        comp += ("</table><p class='nota'>Cada partida é colocada na configuração que valia na hora em que foi jogada (pelo início da sessão ao vivo, quando existe; "
                 "senão pela data da demo, que é aproximada). O Hub confere seus arquivos do jogo a cada 30 segundos e registra qualquer mudança. "
                 "Poucas partidas deixam a comparação instável: use como pista, não como prova.</p>")
    else:
        comp += ("<div class='vazio'>Nenhuma mudança detectada ainda. Quando você alterar a sensibilidade, a mira ou o vídeo "
                 "e reler as configurações, o Hub compara suas partidas antes e depois.</div>")

    # ---- todas as configuracoes, agrupadas e explicadas
    conhecidas, outras, linhas_teclas = "", "", ""
    for grupo, nome_grupo in (("convars", "Jogo"), ("autoexec", "Autoexec"), ("video", "Vídeo")):
        for k, v in sorted((conf.get(grupo) or {}).items()):
            nome, expl = config_cs.explicar(k)
            origem = v["origem"]
            if nome:
                conhecidas += (f"<tr><td><b>{esc(nome)}</b><div class='expl'>{esc(expl)}</div></td><td><code>{esc(k)}</code></td>"
                               f"<td><b>{esc(str(v['valor']))}</b></td><td class='sub'>{esc(origem)}</td></tr>")
            else:
                outras += (f"<tr><td class='sub'>{nome_grupo}</td><td><code>{esc(k)}</code></td>"
                           f"<td>{esc(str(v['valor']))}</td><td class='sub'>{esc(origem)}</td></tr>")
    for k, v in sorted((conf.get("teclas") or {}).items()):
        acao = config_cs.explicar_tecla(v["valor"])
        linhas_teclas += (f"<tr><td><b>{esc(k)}</b></td><td>{esc(acao) or '—'}</td><td><code>{esc(str(v['valor']))}</code></td>"
                          f"<td class='sub'>{esc(v['origem'])}</td></tr>")
    arquivos = "".join(f"<li><code>{esc(a['nome'])}</code> <span class='sub'>({esc(a['modificado'])})</span></li>"
                       for a in conf.get("arquivos", []))
    todas = ("<h2>Todas as suas configurações</h2><input type='text' id='filtro' placeholder='Filtrar (ex.: sens, mira, volume, pular)...'>"
             "<h3>As que eu sei explicar</h3><table class='filtravel'><tr><th>O que é</th><th>Nome técnico</th><th>Seu valor</th><th>Onde está</th></tr>"
             + (conhecidas or "<tr><td colspan='4' class='sub'>nenhuma encontrada</td></tr>") + "</table>"
             + ("<h3>Teclas</h3><table class='filtravel'><tr><th>Tecla</th><th>O que faz</th><th>Comando</th><th>Onde está</th></tr>"
                + linhas_teclas + "</table>" if linhas_teclas else "")
             + (f"<details><summary>Outras configurações ({outras.count('<tr>')}) sem explicação cadastrada</summary>"
                "<table class='filtravel'><tr><th>Tipo</th><th>Nome</th><th>Valor</th><th>Onde está</th></tr>" + outras + "</table></details>"
                if outras else "")
             + f"<p class='nota'>Arquivos lidos:</p><ul>{arquivos or '<li>nenhum</li>'}</ul>"
             "<script>document.getElementById('filtro').addEventListener('input',function(e){var q=e.target.value.toLowerCase();"
             "if(q)document.querySelectorAll('details').forEach(function(d){d.open=true});"
             "document.querySelectorAll('table.filtravel tr').forEach(function(tr,i){if(tr.querySelector('th'))return;"
             "tr.style.display=tr.textContent.toLowerCase().indexOf(q)>-1?'':'none'})})</script>")
    return pagina("Configurações", cab + avisos + resumo_html + sug + comp + todas, "/configuracoes")


# ---- analise de demos -------------------------------------------------------
EXT_DEMO = (".dem", ".dem.bz2", ".dem.zst", ".dem.gz")


def eh_demo(nome):
    return str(nome).lower().endswith(EXT_DEMO)


def _demos_do_caminho(texto):
    p = Path(texto.strip().strip('"')).expanduser()
    if p.is_dir():
        return sorted(f for f in p.iterdir() if f.is_file() and eh_demo(f.name)), p
    if p.is_file() and eh_demo(p.name):
        return [p], p.parent
    return [], p


def _descomprimir_demo(caminho):
    """.dem.bz2/.zst/.gz -> .dem numa pasta temporaria dos dados. Devolve (caminho_dem, pasta_temp ou None)."""
    caminho = Path(caminho)
    nome = caminho.name.lower()
    if nome.endswith(".dem"):
        return caminho, None
    import shutil
    import tempfile
    tmp = Path(tempfile.mkdtemp(prefix="demo_", dir=str(_pasta_tmp_demos())))
    destino = tmp / caminho.name[:caminho.name.lower().rfind(".")]
    try:
        if nome.endswith(".bz2"):
            import bz2
            with bz2.open(caminho, "rb") as a, open(destino, "wb") as b:
                shutil.copyfileobj(a, b, 1 << 20)
        elif nome.endswith(".gz"):
            import gzip
            with gzip.open(caminho, "rb") as a, open(destino, "wb") as b:
                shutil.copyfileobj(a, b, 1 << 20)
        elif nome.endswith(".zst"):
            try:
                import zstandard
            except ImportError:
                raise RuntimeError("faltou o componente para ler .zst (zstandard)")
            with open(caminho, "rb") as a, open(destino, "wb") as b:
                zstandard.ZstdDecompressor().copy_stream(a, b)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return destino, tmp


def _pasta_tmp_demos():
    p = armazem.PASTA_DADOS / "tmp_demos"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _log(msg):
    with E.lock:
        if E.tarefa is not None:
            E.tarefa["linhas"].append(f"{datetime.now():%H:%M:%S}  {msg}")


def _trabalhador_analise(argv):
    """Processo filho: analisa UMA demo e escreve uma linha 'RESULTADO:{json}'. Se o leitor de demos (Rust) travar ou cair,
    so este processo morre e o Hub continua aberto."""
    caminho, steamid, nick, refazer = argv[0], argv[1], argv[2], argv[3] == "1"
    saida = {"estado": "erro", "msg": "sem resposta"}
    tmp = None
    try:
        import analisar_demo as ad
        try:
            caminho, tmp = _descomprimir_demo(caminho)
            pid, res, _d, _f, ja = ad.analisar_arquivo(caminho, steamid=None if nick != "-" else (steamid if steamid != "-" else None),
                                                       nome=nick if nick != "-" else None, refazer=refazer)
            if ja:
                saida = {"estado": "ja"}
            else:
                g = res["geral"]
                saida = {"estado": "ok", "pid": pid, "kills": g["kills"], "mortes": g["mortes"], "kd": g["kd"], "adr": g["adr"]}
        except ad.JogadorNaoEncontrado as e:
            saida = {"estado": "jogador", "ambiguo": bool(e.ambiguo), "jogadores": [[str(a), str(b)] for a, b in e.jogadores[:12]]}
    except BaseException as exc:        # PanicException do leitor de demos nao e Exception
        saida = {"estado": "erro", "msg": str(exc)}
    if tmp is not None:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
    print("RESULTADO:" + json.dumps(saida, ensure_ascii=False), flush=True)
    return 0


def _analisar_isolado(d, steamid, nick, refazer, limite_s=1800):
    """Roda a analise de uma demo em outro processo. Devolve o dict do trabalhador, ou {'estado': 'queda'/'tempo'} se ele morreu."""
    import subprocess
    if getattr(sys, "frozen", False):
        cmd = [sys.executable]
    else:
        cmd = [sys.executable, str(Path(__file__).resolve())]
    cmd += ["--analisar-um", str(d), (steamid or "-") if not nick else "-", nick or "-", "1" if refazer else "0"]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=limite_s,
                           creationflags=flags)
    except subprocess.TimeoutExpired:
        return {"estado": "tempo"}
    for linha in reversed((p.stdout or "").splitlines()):
        if linha.startswith("RESULTADO:"):
            with contextlib.suppress(ValueError):
                return json.loads(linha[len("RESULTADO:"):])
    return {"estado": "queda", "codigo": p.returncode, "detalhe": (p.stderr or "").strip()[-300:]}


def _rodar_analise(demos, steamid, nick, refazer):
    atualizar_config("demo")     # a configuracao em uso agora entra no historico antes de analisar
    try:
        for d in demos:
            _log(f"Analisando {d.name} ...")
            try:
                if d.stat().st_size == 0:
                    raise ValueError("o arquivo está vazio")
                r = _analisar_isolado(d, steamid, nick, refazer)
                est = r.get("estado")
                with E.lock:
                    if est == "ja":
                        E.tarefa["ja"] += 1
                        _log(f"  {d.name}: já estava no Hub (marque 'refazer' para analisar de novo).")
                    elif est == "ok":
                        E.tarefa["ok"] += 1
                        _log(f"  {d.name}: {r['kills']}/{r['mortes']} (K/D {r['kd']}), ADR {r['adr']:.0f} → partida nº {r['pid']}")
                    else:
                        E.tarefa["erros"] += 1
                if est == "jogador":
                    jogs = ", ".join(f"{n} ({s_})" for s_, n in r["jogadores"])
                    if r.get("ambiguo"):
                        _log(f"  {d.name}: mais de um jogador com esse nick: {jogs}. Use o SteamID em Ajustes.")
                    else:
                        _log(f"  {d.name}: não achei você nesta demo. Jogadores: {jogs}. "
                             "Confira o SteamID em Ajustes ou digite o nick.")
                elif est == "queda":
                    _log(f"  {d.name}: o leitor de demos travou nesta demo (arquivo incompleto, corrompido ou grande demais). "
                         "O Hub continua funcionando; as outras demos seguem normalmente.")
                elif est == "tempo":
                    _log(f"  {d.name}: demorou mais de 30 minutos e foi interrompida.")
                elif est == "erro":
                    _log(f"  {d.name}: não consegui ler esta demo (arquivo incompleto ou corrompido?). Detalhe: {r.get('msg')}")
            except (KeyboardInterrupt, SystemExit):
                raise
            except BaseException as exc:
                with E.lock:
                    E.tarefa["erros"] += 1
                _log(f"  {d.name}: não consegui ler esta demo. Detalhe: {exc}")
                traceback.print_exc()
    finally:
        with E.lock:
            E.tarefa["ativa"] = False
            E.tarefa["fim"] = time.time()
        _log("Concluído.")


def iniciar_analise(demos, steamid, nick, refazer, auto=False):
    with E.lock:
        if E.tarefa and E.tarefa.get("ativa"):
            return False
        E.tarefa = {"ativa": True, "linhas": [], "ok": 0, "ja": 0, "erros": 0, "total": len(demos), "inicio": time.time(),
                    "auto": auto}
    threading.Thread(target=_rodar_analise, args=(demos, steamid, nick, refazer), daemon=True).start()
    return True


def pg_analisar():
    aj = armazem.ajustes_todos()
    cadastradas = lista_pastas_demos()
    pasta = cadastradas[0] if cadastradas else ""
    sugestao = ""
    jogo = config_cs.achar_pasta_jogo_cfg()
    if jogo:
        sugestao = str(jogo.parent)       # ...\game\csgo (onde o jogo salva as demos baixadas)
    exemplo_pasta = sugestao or "C:\\...\\game\\csgo"
    campos_pasta = (f"<label>Pasta ou arquivo .dem (analisar agora)</label><input type='text' name='caminho' value='{esc(pasta)}' "
                    f"placeholder='{esc(exemplo_pasta)}'>")
    sid = steam_do_usuario()
    avisos = ""
    if not sid and not aj.get("nick"):
        avisos = ("<div class='aviso'>Não sei qual jogador é você. Vá em <a href='/ajustes'>Ajustes</a> e informe o SteamID, "
                  "ou digite o seu nick abaixo.</div>")
    form = ("<h2>Analisar</h2>"
            + f"<form method='post' action='/acao/analisar'><input type='hidden' name='t' value='{E.token}'>{campos_pasta}"
              "<label>Seu nick (opcional: o Hub já usa o seu SteamID)</label><input type='text' name='nick' value=''>"
              "<label><input type='checkbox' name='refazer' value='1' style='width:auto'> Refazer demos que já estão no Hub</label>"
              "<p><button>Analisar</button></p></form>" + bloco_pastas_demos("/analisar"))
    exemplos = ""
    demos = todas_as_demos()
    if demos:
        itens = "".join(f"<li><code>{esc(d.name)}</code> <span class='sub'>{esc(d.parent.name)} · {d.stat().st_size // 1_000_000} MB · "
                        f"{datetime.fromtimestamp(d.stat().st_mtime):%d/%m/%Y %H:%M}</span></li>" for d in demos[-15:])
        exemplos = (f"<h2>Demos nas pastas vigiadas ({len(demos)})</h2><ul>{itens}</ul>"
                    + form_post("analisar-todas", "", "Analisar todas as demos das pastas", ""))
    with E.lock:
        t = dict(E.tarefa) if E.tarefa else None
        linhas = list(t["linhas"]) if t else []
    status = ""
    if t:
        estado = "em andamento..." if t["ativa"] else "concluída"
        feitas = t["ok"] + t["ja"] + t["erros"]
        barra = (f"<div class='aviso'>Analisando: {feitas} de {t['total']} demo(s)"
                 f"<div class='bar2' style='width:100%;margin-top:6px'><i style='width:{int(100 * feitas / max(1, t['total']))}%'></i></div>"
                 "<div class='sub'>Cada demo pode levar de 10 s a alguns minutos. Pode usar o Hub enquanto isso.</div></div>") if t["ativa"] else ""
        status = (f"<h2>Última análise ({estado})</h2>{barra}<div class='cards'><div class='card'><b>{t['ok']}</b><span>novas</span></div>"
                  f"<div class='card'><b>{t['ja']}</b><span>já estavam no Hub</span></div>"
                  f"<div class='card'><b>{t['erros']}</b><span>com erro</span></div>"
                  f"<div class='card'><b>{t['total']}</b><span>demos</span></div></div><pre>{esc(chr(10).join(linhas))}</pre>")
    ajuda = ("<p class='nota'>Onde achar as demos: no CS2, abra Seu perfil &gt; Partidas, escolha a partida e clique em baixar. "
             "O arquivo .dem fica na pasta do jogo (<code>...\\Counter-Strike Global Offensive\\game\\csgo</code>). "
             "Demos de partidas de matchmaking ficam disponíveis por tempo limitado, então baixe logo depois de jogar.</p>")
    return pagina("Analisar demos", "<h1>Analisar demos</h1>" + banner_auto() + avisos + form + status + exemplos + ajuda,
                  "/analisar", refresh=2 if t and t["ativa"] else None)


# ---- aviso de versao nova (GitHub Releases) ----
def _numeros(v):
    return tuple(int(x) for x in re.findall(r"\d+", str(v))[:4]) or (0,)


def repo_github():
    # build oficial: o repositorio vem gravado no programa e nao pode ser trocado por um ajuste (evita atualizacao vinda de outro lugar)
    r = (REPO or armazem.ajuste_get("repo_github") or "").strip().strip("/")
    return r if re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*/[A-Za-z0-9_-][A-Za-z0-9_.-]*", r) else ""


def _ler_url(url, tempo=8, limite=1_000_000):
    import urllib.request
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": f"CS2Coach/{VERSAO}"})
    with urllib.request.urlopen(req, timeout=tempo) as r:
        return r.read(limite), r.geturl()


def _atualizacao_de_json(d, repo):
    """latest.json publicado junto de cada versao: {versao, sha256}. Nao passa pela API (que limita 60 consultas/hora por rede)."""
    v = str(d.get("versao") or "").lstrip("vV")
    if not re.fullmatch(r"\d+(\.\d+){1,3}", v):
        return None
    h = str(d.get("sha256") or "").lower()
    return {"versao": v, "url": f"https://github.com/{repo}/releases/tag/v{v}",
            "download": f"https://github.com/{repo}/releases/download/v{v}/CS2Coach-Setup.exe",
            "sha256": h if re.fullmatch(r"[0-9a-f]{64}", h) else "", "notas": ""}


def verificar_atualizacao(base=None):
    """Pergunta ao GitHub qual e a versao mais recente publicada. So le; nao envia nenhum dado seu.
    1) latest.json da ultima versao (sem limite de consultas); 2) API do GitHub; 3) so a pagina 'latest' (sem verificacao automatica)."""
    repo = repo_github()
    if not repo:
        E.update_erro = "repositório não informado"
        return None
    testes = bool(base or os.environ.get("CS2COACH_API"))
    base = base or os.environ.get("CS2COACH_API") or "https://api.github.com"
    E.update_checado_em = time.time()
    achada, erros = None, []
    if not testes:
        try:
            bruto, _ = _ler_url(f"https://github.com/{repo}/releases/latest/download/latest.json", limite=20_000)
            achada = _atualizacao_de_json(json.loads(bruto.decode("utf-8", "replace")), repo)
        except Exception as exc:
            erros.append(exc)
    if achada is None:
        try:
            bruto, _ = _ler_url(f"{base}/repos/{repo}/releases/latest")
            d = json.loads(bruto.decode("utf-8", "replace"))
            nova = str(d.get("tag_name") or "")
            url = str(d.get("html_url") or "")
            ativo = next((a for a in d.get("assets", []) if str(a.get("name", "")).lower().endswith("setup.exe")), None) or {}
            baixar = ativo.get("browser_download_url") or url
            m_hash = re.fullmatch(r"sha256:([0-9a-fA-F]{64})", str(ativo.get("digest") or ""))
            if nova and (url.startswith("https://github.com/") and str(baixar).startswith("https://github.com/") or base.startswith("http://127.0.0.1")):
                achada = {"versao": nova.lstrip("vV"), "url": url, "download": baixar,
                          "sha256": m_hash.group(1).lower() if m_hash else "", "notas": str(d.get("body") or "")[:600]}
        except Exception as exc:
            erros.append(exc)
    if achada is None and not testes:
        try:                                    # ultimo recurso: a pagina 'latest' redireciona para a tag mais nova
            _, final = _ler_url(f"https://github.com/{repo}/releases/latest", limite=1000)
            m = re.search(r"/releases/tag/v?(\d+(?:\.\d+){1,3})$", final)
            if m:
                achada = _atualizacao_de_json({"versao": m.group(1)}, repo)
        except Exception as exc:
            erros.append(exc)
    if achada is None:
        txt = str(erros[0]) if erros else "sem resposta"
        limitado = "403" in txt or "429" in txt
        E.update_erro = ("o GitHub limitou as consultas desta rede por um tempo; tente de novo mais tarde"
                         if limitado else f"não consegui consultar o GitHub ({txt})")
        return None
    E.update_erro = None
    if _numeros(achada["versao"]) <= _numeros(VERSAO):
        E.update = None
        return None
    E.update = achada
    return E.update


def _bloco_baixar(volta="/"):
    """Botoes do aviso de versao nova: baixar dentro do proprio app e instalar."""
    u = E.update or {}
    if os.name != "nt" and not str(u.get("download") or "").startswith("http://127.0.0.1"):
        return ("<span class='sub'>O instalador automático é só para Windows. Neste sistema, baixe o código da versão nova na página "
                f"de novidades e substitua a pasta do programa (seus dados em <code>{esc(str(armazem.PASTA_DADOS))}</code> ficam intactos).</span>")
    dl = E.dl or {}
    estado = dl.get("estado")
    if estado == "baixando":
        total = dl.get("total") or 0
        pct = f"{int(dl['bytes'] * 100 / total)}%" if total else f"{dl['bytes'] // 1_000_000} MB"
        return f"<b>Baixando a atualização... {pct}</b>"
    if estado == "pronto":
        return (form_post("instalar-atualizacao", f"<input type='hidden' name='volta' value='{esc(volta)}'>",
                          "Instalar agora (reinicia o CS2 Coach)", "")
                + " <span class='sub'>já baixada</span>")
    erro = (f"<div class='expl'>Não consegui baixar: {esc(dl.get('erro', ''))}. Você ainda pode "
            f"<a href='{esc(u.get('download', ''))}' target='_blank' rel='noopener'>baixar pelo navegador</a>.</div>"
            if estado == "erro" else "")
    return form_post("baixar-atualizacao", f"<input type='hidden' name='volta' value='{esc(volta)}'>",
                     "Baixar e instalar agora", "") + erro


def baixar_atualizacao():
    """Baixa o instalador da versao nova (so de github.com) para a pasta temporaria. Roda em segundo plano."""
    import tempfile
    import urllib.request
    u = E.update
    if not u:
        return False
    url = str(u.get("download") or "")
    if os.name != "nt" and not url.startswith("http://127.0.0.1"):
        return False                    # so existe instalador para Windows (o servidor local e dos testes)
    if not (url.startswith("https://github.com/") or url.startswith("http://127.0.0.1")):
        return False
    with E.lock:
        if E.dl and E.dl.get("estado") == "baixando":
            return True
        pasta = Path(tempfile.gettempdir()) / "CS2Coach-atualizacao"
        E.dl = {"estado": "baixando", "bytes": 0, "total": 0, "arquivo": str(pasta / "CS2Coach-Setup.exe"), "erro": ""}

    def rodar():
        try:
            pasta.mkdir(parents=True, exist_ok=True)
            destino = Path(E.dl["arquivo"])
            parcial = destino.with_suffix(".baixando")
            req = urllib.request.Request(url, headers={"User-Agent": f"CS2Coach/{VERSAO}"})
            with urllib.request.urlopen(req, timeout=30) as r, open(parcial, "wb") as f:
                E.dl["total"] = int(r.headers.get("Content-Length") or 0)
                while True:
                    bloco = r.read(256 * 1024)
                    if not bloco:
                        break
                    f.write(bloco)
                    E.dl["bytes"] += len(bloco)
            if E.dl["total"] and E.dl["bytes"] != E.dl["total"]:
                raise OSError("download incompleto")
            with open(parcial, "rb") as f:
                if f.read(2) != b"MZ" or E.dl["bytes"] < 500_000:
                    raise OSError("o arquivo baixado não parece um instalador")
            esperado = str(u.get("sha256") or "")
            if esperado:                     # confere a impressao digital publicada pelo GitHub antes de aceitar o arquivo
                h = hashlib.sha256()
                with open(parcial, "rb") as f:
                    for bloco in iter(lambda: f.read(1024 * 1024), b""):
                        h.update(bloco)
                if h.hexdigest() != esperado:
                    parcial.unlink(missing_ok=True)
                    raise OSError("a verificação de integridade falhou (o arquivo não é o publicado)")
            os.replace(parcial, destino)
            E.dl["estado"] = "pronto"
        except Exception as exc:
            E.dl["estado"] = "erro"
            E.dl["erro"] = str(exc)[:120]

    threading.Thread(target=rodar, daemon=True).start()
    return True


def _lancar_instalador(caminho):
    """Abre o instalador sozinho (sem janela de perguntas) e devolve True se conseguiu."""
    if os.name != "nt":
        return False
    import subprocess
    flags = 0x00000008 | 0x00000200            # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([str(caminho), "/SILENT", "/CLOSEAPPLICATIONS"], creationflags=flags, close_fds=True)
    return True


def instalar_atualizacao():
    dl = E.dl or {}
    arq = Path(dl.get("arquivo") or "")
    if dl.get("estado") != "pronto" or not arq.is_file():
        return "Baixe a atualização primeiro."
    if not _lancar_instalador(arq):
        return "A instalação automática só funciona no Windows. Abra o arquivo baixado: " + esc(str(arq))

    def sair():
        if E.coach is not None:
            with contextlib.suppress(Exception):
                with E.coach.lock:
                    E.coach._fechar_rajada()
                    E.coach._encerrar_partida()
        _marcar_saida_limpa()
        os._exit(0)
    threading.Timer(1.5, sair).start()
    return ""


def card_atualizacao(volta="/ajustes"):
    """Caixa de atualizacao dos Ajustes: situacao, botao de baixar/instalar e de conferir agora."""
    quando = ""
    if E.update_checado_em:
        quando = f"Última conferência: {datetime.fromtimestamp(E.update_checado_em).strftime('%d/%m %H:%M')}."
    conferir = form_post("checar-atualizacao", f"<input type='hidden' name='volta' value='{esc(volta)}'>", "Procurar atualização agora", "sec")
    if E.update:
        u = E.update
        notas = f"<p class='sub'>{esc(u['notas'])}</p>" if u.get("notas") else ""
        return (f"<div class='upd'><h3>🔔 Nova versão disponível: {esc(u['versao'])}</h3>"
                f"<p>Você está na versão {esc(VERSAO)}. A atualização fecha o CS2 Coach, instala a nova versão e abre de novo. "
                "Seus dados são mantidos.</p>" + notas + f"<p>{_bloco_baixar(volta)}</p>"
                f"<p class='nota'>{quando} <a href='{esc(u['url'])}' target='_blank' rel='noopener'>Ver novidades no GitHub</a></p></div>")
    if E.update_erro:
        return (f"<div class='upd'><h3>Não consegui conferir as atualizações</h3><p>{esc(E.update_erro)}. "
                f"Confira a internet e tente de novo.</p><p>{conferir}</p><p class='nota'>Você está na versão {esc(VERSAO)}.</p></div>")
    return (f"<div class='upd ok'><h3>✔ Você está na versão mais recente ({esc(VERSAO)})</h3>"
            f"<p class='nota'>O programa procura atualizações sozinho toda vez que abre e a cada poucas horas. {quando}</p>"
            f"<p>{conferir}</p></div>")


def vigia_atualizacao():
    time.sleep(3)           # confere logo que o programa abre
    while True:
        try:
            if (armazem.ajuste_get("avisar_atualizacao") or "1") != "0":
                verificar_atualizacao()
                if E.update and (armazem.ajuste_get("baixar_auto") or "1") != "0":
                    baixar_atualizacao()     # deixa baixada: so falta um clique em "Instalar agora"
        except Exception:
            traceback.print_exc()
        time.sleep(3 * 3600)


# ---- importacao automatica de demos ----
def lista_pastas_demos():
    """Pastas de demos cadastradas pelo usuario (varias). Mantem compatibilidade com o ajuste antigo (uma so)."""
    bruto = (armazem.ajuste_get("pastas_demos") or "") + "\n" + (armazem.ajuste_get("pasta_demos") or "")
    out = []
    for linha in bruto.splitlines():
        t = linha.strip().strip('"')
        if t and t not in out:
            out.append(t)
    return out


def salvar_pastas_demos(lista):
    limpas = []
    for t in lista:
        t = t.strip().strip('"')
        if t and t not in limpas:
            limpas.append(t)
    armazem.ajuste_set("pastas_demos", "\n".join(limpas))
    armazem.ajuste_set("pasta_demos", "")      # o ajuste antigo foi absorvido pela lista


def listar_dems(pasta, profundidade=2):
    """.dem da pasta e de subpastas (ate `profundidade` niveis), para achar demos organizadas em subpastas."""
    achados = []
    try:
        for item in pasta.iterdir():
            if item.is_file() and eh_demo(item.name):
                achados.append(item)
            elif item.is_dir() and profundidade > 0 and not item.name.startswith("."):
                achados.extend(listar_dems(item, profundidade - 1))
    except OSError:
        pass
    return achados


SUBPASTAS_DEMOS_JOGO = ("replays", "demos", "demo")        # dentro de game/csgo: o CS2 baixa os replays do "Assistir" em "replays"
IGNORAR_NO_JOGO = {"maps", "materials", "models", "panorama", "particles", "resource", "sound", "shaders", "scripts", "cfg",
                   "bin", "soundcache", "gameinfo", "addons", "workshop", "download", "logs", "screenshots", "save", "cache",
                   "shadercache", "sounds", "textures", "movies", "gamestate_integration", "steam_cache", "vgui", "bots"}


def _comuns_ligado():
    return (armazem.ajuste_get("vigiar_comuns") or "1") != "0"


def pastas_comuns():
    """Lugares onde as pessoas costumam guardar demos baixadas (Faceit, Gamers Club, etc.)."""
    home = Path.home()
    cands = [(home / "Downloads", 1), (home / "Desktop", 0), (home / "Documents" / "CS2 Demos", 2),
             (home / "Documents" / "Demos", 2), (home / "Videos" / "Demos", 2)]
    return [(p, prof) for p, prof in cands if p.is_dir()]


def garantir_pasta_replays():
    """Cria game/csgo/replays quando o jogo esta instalado mas a pasta ainda nao existe, para ja ficar vigiada."""
    criadas = []
    for csgo in config_cs.pastas_do_jogo():
        r = csgo / "replays"
        if not r.exists():
            try:
                r.mkdir(exist_ok=True)
                criadas.append(r)
            except OSError:
                pass
    return criadas


def varredura_profunda():
    """Procura .dem em toda a pasta do jogo (ate 5 niveis, pulando as pastas de arquivos do jogo) e nos lugares comuns."""
    achados = []
    for csgo in config_cs.pastas_do_jogo():
        base_n = len(csgo.parts)
        for raiz, dirs, arqs in os.walk(csgo):
            nivel = len(Path(raiz).parts) - base_n
            dirs[:] = [d for d in dirs if d.lower() not in IGNORAR_NO_JOGO and not d.startswith(".")] if nivel < 5 else []
            achados += [Path(raiz) / a for a in arqs if eh_demo(a)]
    if _comuns_ligado():
        for p, prof in pastas_comuns():
            achados += listar_dems(p, prof)
    return achados


def pastas_de_demos():
    """Pastas vigiadas: as cadastradas, a do jogo (e replays/demos dentro dela) e os lugares comuns."""
    cands = [Path(t) for t in lista_pastas_demos()]
    for csgo in config_cs.pastas_do_jogo():
        cands.append(csgo)
        cands += [csgo / sub for sub in SUBPASTAS_DEMOS_JOGO]
    if _comuns_ligado():
        cands += [p for p, _ in pastas_comuns()]
    out = []
    for c in cands:
        if c.is_dir() and c not in out:
            out.append(c)
    return out


def todas_as_demos():
    jogo_raizes = set(config_cs.pastas_do_jogo())
    comuns = {p: prof for p, prof in pastas_comuns()} if _comuns_ligado() else {}
    vistos, out = set(), []

    def somar(d):
        if d not in vistos:
            vistos.add(d)
            out.append(d)
    for pasta in pastas_de_demos():
        if pasta in jogo_raizes:
            prof = 0                                  # a raiz do jogo tem subpastas que nao interessam (as de replays entram abaixo)
        elif pasta in comuns:
            prof = comuns[pasta]
        elif pasta.parent in jogo_raizes:
            prof = 3                                  # game/csgo/replays e similares: com subpastas
        else:
            prof = 2
        for d in listar_dems(pasta, prof):
            somar(d)
    for d in (E.auto.get("profundo") or []):          # achados pela varredura profunda (qualquer subpasta do jogo)
        if d.is_file():
            somar(d)

    def quando(d):
        try:
            return d.stat().st_mtime
        except OSError:
            return 0
    return sorted(out, key=quando)


def bloco_pastas_demos(volta):
    """Gerenciador de pastas de demos (formularios proprios; nao pode ficar dentro de outro <form>)."""
    cadastradas = lista_pastas_demos()
    linhas = ""
    for i, t in enumerate(cadastradas):
        existe = Path(t).is_dir()
        linhas += (f"<li><code>{esc(t)}</code> " + ("" if existe else "<span class='sub'>(pasta não encontrada)</span> ")
                   + form_post("rem-pasta", f"<input type='hidden' name='i' value='{i}'><input type='hidden' name='volta' value='{esc(volta)}'>",
                               "Remover", "sec") + "</li>")
    for csgo in config_cs.pastas_do_jogo():
        linhas += f"<li><code>{esc(str(csgo))}</code> <span class='sub'>(pasta do jogo: vigiada por inteiro)</span></li>"
        rep = csgo / "replays"
        linhas += (f"<li><code>{esc(str(rep))}</code> <span class='sub'>(replays baixados em Assistir → Suas partidas"
                   + ("" if rep.is_dir() else "; ainda não existe, o jogo cria ao baixar o primeiro") + ")</span></li>")
    if _comuns_ligado():
        for p, _ in pastas_comuns():
            linhas += f"<li><code>{esc(str(p))}</code> <span class='sub'>(lugar comum de demos, vigiado)</span></li>"
    if not linhas:
        linhas = "<li>nenhuma pasta ainda</li>"
    n_dem = len(todas_as_demos())
    procurar = (form_post("buscar-demos", f"<input type='hidden' name='volta' value='{esc(volta)}'>", "Procurar demos agora", "sec")
                + f" <span class='sub'>{n_dem} demo(s) encontrada(s) nas pastas acima.</span>")
    add = (f"<form method='post' action='/acao/add-pasta'><input type='hidden' name='t' value='{E.token}'>"
           f"<input type='hidden' name='volta' value='{esc(volta)}'>"
           "<label>Adicionar pasta de demos</label><input type='text' name='caminho' placeholder='D:\\Demos\\Faceit'>"
           "<small>Pode adicionar quantas quiser, de discos diferentes. O Hub também olha as subpastas (2 níveis).</small>"
           "<p><button>Adicionar pasta</button></p></form>")
    return ("<h2>Pastas de demos</h2><ul>" + linhas + "</ul><p>" + procurar + "</p>"
            "<p class='nota'>O CS2 só cria arquivos de demo quando você <b>baixa o replay</b> de uma partida (Assistir → Suas partidas → baixar) "
            "ou grava com o comando <code>record nome</code> no console. O Hub vigia essas pastas e analisa sozinho assim que o arquivo aparece.</p>" + add)


def auto_ligado():
    return (armazem.ajuste_get("auto_demos") or "1") != "0"


def vigia_demos():
    """De 15 em 15 segundos procura .dem novos nas pastas conhecidas e analisa sozinho."""
    rodada = 0
    while True:
        time.sleep(15)
        try:
            if rodada % 40 == 0:                            # na primeira volta e a cada ~10 min: procura em todo o jogo
                garantir_pasta_replays()
                E.auto["profundo"] = varredura_profunda()
            rodada += 1
            if not auto_ligado():
                continue
            sid = steam_do_usuario()
            if not sid:
                continue
            with E.lock:
                if E.tarefa and E.tarefa.get("ativa"):
                    continue
            agora, novas = time.time(), []
            for d in todas_as_demos():
                try:
                    st = d.stat()
                except OSError:
                    continue
                sig = (st.st_size, int(st.st_mtime))
                if E.auto["vistos"].get(str(d)) == sig:
                    continue
                if agora - st.st_mtime < 20:          # ainda esta sendo gravada pelo jogo
                    continue
                E.auto["vistos"][str(d)] = sig
                if agora - st.st_mtime > 30 * 86400:  # demos muito antigas: so sob pedido
                    continue
                novas.append(d)
            if novas:
                E.auto["ultima"] = time.time()
                iniciar_analise(novas, sid, None, False, auto=True)
        except Exception:
            traceback.print_exc()


def banner_auto():
    pastas = pastas_de_demos()
    if not auto_ligado():
        return ("<div class='aviso'>Importação automática de demos: <b>desligada</b>. "
                "Ligue em <a href='/ajustes'>Ajustes</a> para o Hub analisar as demos novas sozinho.</div>")
    if not pastas:
        return ("<div class='aviso'>Importação automática: não achei o CS2 nem pastas de demos neste PC. "
                "Informe a pasta em <a href='/ajustes'>Ajustes</a>.</div>")
    with E.lock:
        t = dict(E.tarefa) if E.tarefa and E.tarefa.get("auto") else None
    extra = ""
    if t:
        extra = (f" Última importação automática: {t['ok']} nova(s)" + (", em andamento..." if t["ativa"] else ".")
                 + " <a href='/analisar'>ver</a>")
    return ("<div class='ok'>Importação automática de demos <b>ligada</b>: o Hub analisa sozinho as demos novas que aparecem em "
            + ", ".join(f"<code>{esc(str(p))}</code>" for p in pastas) + "." + extra + "</div>")


def instalar_gsi_texto():
    saida = io.StringIO()
    try:
        import ao_vivo
        with contextlib.redirect_stdout(saida):
            ao_vivo.instalar(E.porta_gsi, E.gsi_token)
        return esc(saida.getvalue().strip()).replace("\n", "<br>")
    except Exception as exc:
        return f"erro: {esc(str(exc))}"


# ---- configuracao usada em cada momento ----
RIFLES = {"ak47", "m4a1", "m4a1_silencer", "galilar", "famas", "aug", "sg556"}


def nome_chave(k):
    n, _ = config_cs.explicar(k)
    return f"{esc(n)} (<code>{esc(k)}</code>)" if n else f"<code>{esc(k)}</code>"


def cfg_curta(conf):
    if not conf:
        return "—"
    r = config_cs.resumo(conf, ajustes_config())
    s = f"sens {r['sensibilidade']:g}" if r.get("sensibilidade") is not None else "sens ?"
    if r.get("zoom_ratio") is not None:
        s += f" · luneta ×{esc(str(r['zoom_ratio']))}"
    if r.get("edpi"):
        s += f" · eDPI {r['edpi']}"
    return s


def bloco_config(momento, preciso, conf_ant=None, titulo="Configuração usada nesta partida"):
    """Cartões da configuração que valia no momento + o que mudou em relação à partida anterior."""
    cron = armazem.configs_cronologicas()
    conf = armazem.escolher_config(cron, momento)
    quando = ("início da sessão ao vivo" if preciso else "data da demo (aproximada: é a hora em que o arquivo foi baixado)")
    if not conf:
        desde = data_br(cron[0]["vigente_desde"]) if cron else None
        return (f"<h2>{esc(titulo)}</h2><div class='aviso'>Não tenho registro da configuração para esta data. "
                + (f"O Hub só conhece as configurações a partir de {desde}; " if desde else "O Hub ainda não leu suas configurações; ")
                + "daqui para frente cada partida terá a sua registrada (o Hub confere os arquivos do jogo a cada 30 segundos "
                  "enquanto estiver aberto).</div>")
    r = config_cs.resumo(conf, ajustes_config())

    def card(v, l):
        return f"<div class='card'><b>{esc(str(v))}</b><span>{esc(l)}</span></div>"
    cs = [card(f"{r['sensibilidade']:g}" if r.get("sensibilidade") is not None else "?", "Sensibilidade normal")]
    if r.get("zoom_ratio") is not None:
        cs.append(card(r["zoom_ratio"], "Multiplicador da luneta (AWP)"))
    if r.get("edpi"):
        cs.append(card(r["edpi"], "eDPI"))
        cs.append(card(f"{r['cm_360']} cm", "Para girar 360°"))
    if r.get("resolucao"):
        cs.append(card(r["resolucao"], "Resolução"))
    if r.get("taxa_jogo_hz"):
        cs.append(card(f"{r['taxa_jogo_hz']} Hz", "Taxa no jogo"))
    if r.get("mira_estilo") is not None:
        cs.append(card(r["mira_estilo"], "Estilo da mira"))
    html_ = (f"<h2>{esc(titulo)}</h2><p class='nota'>Registrada em {data_br(conf['lido_em'])}, vale desde "
             f"{data_br(conf['vigente_desde'])}. Momento considerado: {quando}.</p><div class='cards'>" + "".join(cs) + "</div>")
    if conf_ant is not None and conf_ant.get("id") != conf.get("id"):
        d = config_cs.diferencas(conf_ant, conf)
        if d:
            html_ += ("<div class='aviso'><b>O que mudou desde a partida anterior:</b><br>"
                      + "<br>".join(f"{nome_chave(k)}: {esc(str(a))} → <b>{esc(str(b))}</b>" for k, a, b in d) + "</div>")
    return html_ + "<p class='nota'><a href='/configuracoes'>Ver todas as configurações e o histórico de mudanças →</a></p>"


def desempenho_armas(ids):
    rows = armazem.armas_de_partidas(ids)

    def agg(nomes):
        tiros = sum(r["tiros"] or 0 for r in rows if r["arma"] in nomes)
        hits = sum(r["tiros_com_acerto"] or 0 for r in rows if r["arma"] in nomes)
        return (100.0 * hits / tiros, tiros) if tiros >= 20 else None
    return {"awp": agg({"awp"}), "rifles": agg(RIFLES)}


def _tpk(s):
    d = s["dados"]
    k = d.get("kills") or 0
    tiros = d.get("tiros_total") or sum((v.get("tiros") or 0) for v in (d.get("por_arma") or {}).values())
    return (tiros / k) if k >= 5 and tiros else None


def grafico_treinos(treinos):
    """Evolucao nos treinos: tiros por kill (quanto menor, melhor) e kills por minuto, sessao a sessao."""
    cron = sorted(treinos, key=lambda s: s["iniciado"] or "")
    pts_tpk, pts_kpm = [], []
    for s in cron:
        d = armazem.obter_sessao(s["id"])["dados"]
        rot = f"{data_br(s['iniciado'])[:5]} {s['mapa'] or ''}"
        k, dur = d.get("kills") or 0, d.get("duracao_min") or 0
        pts_tpk.append((rot, _tpk({"dados": d})))
        pts_kpm.append((rot, round(k / dur, 1) if dur >= 3 else None))
    return ("<div class='grid2'>" + grafico_linha(pts_tpk, "Treino: tiros por kill (menor = melhor)", "", "#ffc857", 1)
            + grafico_linha(pts_kpm, "Treino: kills por minuto", "", "#4cd68a", 1) + "</div>")


# ---- ao vivo ----
def bloco_sessao(s, completo=True):
    """Dados que o painel ao vivo registrou (cards, armas, rajadas, tabelas, dicas)."""
    d = s["dados"]
    cards = "<div class='cards'>" + "".join(f"<div class='card'><b>{esc(str(v))}</b><span>{esc(str(l))}</span></div>"
                                            for v, l in d.get("cards", [])) + "</div>"
    pa = d.get("por_arma") or {}
    armas_t = ""
    if pa:
        linhas = "".join(f"<tr><td style='white-space:nowrap'>{icone_arma(a)}{esc(armas_mod.nome_arma(a))}</td>"
                         f"<td>{v.get('tiros', 0)}</td><td>{v.get('kills', 0)}</td></tr>"
                         for a, v in sorted(pa.items(), key=lambda kv: -((kv[1].get('kills') or 0) * 1000 + (kv[1].get('tiros') or 0))))
        armas_t = ("<h2>Armas nesta sessão</h2><table><tr><th>Arma</th><th>Tiros</th><th>Kills</th></tr>" + linhas + "</table>"
                   "<p class='nota'>O jogo informa ao painel só os tiros e as kills; acertos e dano por arma só vêm da demo.</p>")
    raj = d.get("rajadas_auto") or {}
    rajadas = ""
    if raj and (raj.get("tap") or raj.get("curta") or raj.get("media") or raj.get("longa")):
        rajadas = ("<h2>Rajadas automáticas</h2><div class='cards'>"
                   f"<div class='card'><b>{raj.get('tap', 0)}</b><span>tiros soltos (tap)</span></div>"
                   f"<div class='card'><b>{raj.get('curta', 0)}</b><span>rajadas curtas (2-3)</span></div>"
                   f"<div class='card'><b>{raj.get('media', 0)}</b><span>rajadas médias (4-7)</span></div>"
                   f"<div class='card'><b>{raj.get('longa', 0)}</b><span>rajadas longas (8+)</span></div></div>")
    dicas = ("<h2>Dicas da sessão</h2><ul>" + "".join(f"<li>{esc(x)}</li>" for x in d.get("dicas", [])) + "</ul>") if d.get("dicas") else ""
    tabs = ""
    if completo:
        for tb in d.get("tabelas", []):
            if not tb.get("linhas"):
                continue
            tabs += (f"<h2>{esc(tb['titulo'])}</h2><table><tr>" + "".join(f"<th>{esc(c)}</th>" for c in tb["colunas"]) + "</tr>"
                     + "".join("<tr>" + "".join(f"<td>{esc(str(c))}</td>" for c in row) + "</tr>" for row in tb["linhas"]) + "</table>")
    return cards + armas_t + rajadas + dicas + tabs


def pg_ao_vivo():
    sincronizar_sessoes()
    if E.coach is not None:
        painel = (f"<h2>Painel ao vivo</h2><p class='sub'>Rodando dentro do Hub. Abra o CS2 e entre numa partida; "
                  f"os dados chegam em <code>127.0.0.1:{E.porta_gsi}</code>. "
                  f"<a href='http://127.0.0.1:{E.porta_gsi}/' target='_blank'>Abrir em outra aba</a> "
                  "(boa ideia para o segundo monitor ou o celular).</p>"
                  f"<iframe src='http://127.0.0.1:{E.porta_gsi}/' title='Painel ao vivo' onload='temaAplica(temaGet())'></iframe>")
    else:
        painel = ("<h2>Painel ao vivo</h2><div class='aviso'>O painel ao vivo não está rodando dentro do Hub"
                  + (f": {esc(E.gsi_erro)}" if E.gsi_erro else "") + ". Se você abriu o <code>ao_vivo.py</code> em outra janela, "
                  "ele continua funcionando por lá e as sessões aparecem aqui.</div>")
    cron_ = armazem.configs_cronologicas()
    agora_cfg = (bloco_config(cron_[-1]["vigente_desde"], True, titulo="Configuração em uso agora") if cron_ else "")
    instalar = ("<h2>Conexão com o jogo</h2><p>O jogo precisa do arquivo <code>gamestate_integration_cs2coach.cfg</code> na pasta "
                "<code>game\\csgo\\cfg</code>. " + form_post("instalar-gsi", "", "Instalar / reinstalar o arquivo", "sec") + "</p>")
    ss = armazem.listar_sessoes(200)
    contam = armazem.modos_que_contam()

    def grupo(s):
        if s["modo"] in contam:
            return "oficial"
        return "treino" if s["modo"] == "treino" else "diversao"

    def estado(s):
        if grupo(s) != "oficial":
            return "<span class='pill'>fora da contagem do Hub</span>"
        if s.get("partida_id"):
            return f"<span class='pill ok'>completa com a demo <a href='/partida/{s['partida_id']}'>nº {s['partida_id']}</a></span>"
        return "<span class='pill live'>sem demo: conta só tiros e kills</span>"

    def tabela_sessoes(lista, com_estado=True):
        linhas = "".join(
            f"<tr><td>{data_br(s['iniciado'])}</td><td>{esc(s['mapa'] or '—')}</td><td>{esc(s['modo_nome'] or s['modo'] or '—')}</td>"
            f"<td>{s['kills']}/{s['mortes']}</td><td class='sub'>{cfg_curta(armazem.escolher_config(cron_, s['iniciado']))}</td>"
            f"<td>{estado(s) if com_estado else ''}</td><td><a href='/sessao/{s['id']}'>Abrir</a></td></tr>" for s in lista)
        return ("<table><tr><th>Início</th><th>Mapa</th><th>Modo</th><th>K/M</th><th>Configuração</th><th>Situação</th><th></th></tr>"
                + linhas + "</table>")

    of = [s for s in ss if grupo(s) == "oficial"]
    tr = [s for s in ss if grupo(s) == "treino"]
    dv = [s for s in ss if grupo(s) == "diversao"]
    if not ss:
        sessoes = "<h2>Sessões ao vivo salvas</h2><div class='vazio'>As sessões são salvas quando uma partida termina.</div>"
    else:
        sessoes = ("<h2>Partidas que valem para o Hub</h2>"
                   + (tabela_sessoes(of) if of else "<div class='vazio'>Nenhuma ainda.</div>")
                   + "<p class='nota'>Competitivo/Premier e Braço Direito (você pode mudar quais modos contam em "
                     "<a href='/ajustes'>Ajustes</a>). Quando você analisar a demo da mesma partida (mesmo mapa e mesmo número de kills "
                     "e mortes), o Hub liga as duas sozinho: a demo vale para os números e o ao vivo vira complemento, sem duplicar.</p>")
        if tr:
            sessoes += ("<h2>Treinos (detalhados, fora da contagem)</h2>" + grafico_treinos(tr) + tabela_sessoes(tr)
                        + "<p class='nota'>Treino e mapas da oficina não entram em Visão geral, Armas nem no ranking: aqui você vê só o seu "
                          "progresso no treino. Abra uma sessão para ver minuto a minuto e arma por arma.</p>")
        if dv:
            sessoes += ("<h2>Modos de diversão (fora da contagem)</h2>" + tabela_sessoes(dv))
    return pagina("Ao vivo", "<h1>Ao vivo</h1>" + painel + agora_cfg + instalar + sessoes, "/ao-vivo")


def bloco_treino(s):
    """Detalhes extras das sessoes de treino: minuto a minuto, arma por arma e ritmo de tiros por kill."""
    d = s["dados"]
    mins = d.get("minutos") or []
    pa = d.get("por_arma") or {}
    dur = d.get("duracao_min")
    kills = d.get("kills") or 0
    tiros = d.get("tiros_total") or sum((v.get("tiros") or 0) for v in pa.values())
    out = "<h2>Treino em detalhe</h2><div class='cards'>"
    out += f"<div class='card'><b>{dur if dur is not None else '—'}</b><span>minutos de treino</span></div>"
    out += f"<div class='card'><b>{kills}</b><span>kills</span></div>"
    out += f"<div class='card'><b>{tiros or '—'}</b><span>tiros contados</span></div>"
    out += f"<div class='card'><b>{(tiros / kills):.1f}</b><span>tiros por kill</span></div>" if kills and tiros else ""
    out += (f"<div class='card'><b>{kills / dur:.1f}</b><span>kills por minuto</span></div>" if dur and dur >= 1 and kills else "")
    out += "</div>"
    if mins:
        pts_tpk = [(f"min {m['min']}", (m["tiros"] / m["kills"]) if m.get("kills") and m.get("tiros") else None) for m in mins]
        pts_k = [(f"min {m['min']}", m.get("kills")) for m in mins]
        out += ("<div class='grid2'>" + grafico_linha(pts_k, "Kills por minuto", "", "#4cd68a")
                + grafico_linha(pts_tpk, "Tiros por kill, minuto a minuto", "", "#ffc857", 1) + "</div>")
        linhas = "".join(f"<tr><td>{m['min']}</td><td>{m.get('kills', 0)}</td><td>{m.get('tiros', 0)}</td>"
                         f"<td>{(m['tiros'] / m['kills']):.1f}</td><td>{m.get('longas', 0)}</td></tr>"
                         if m.get("kills") and m.get("tiros") else
                         f"<tr><td>{m['min']}</td><td>{m.get('kills', 0)}</td><td>{m.get('tiros', 0)}</td><td>—</td><td>{m.get('longas', 0)}</td></tr>"
                         for m in mins)
        out += ("<h3>Minuto a minuto</h3><table><tr><th>Minuto</th><th>Kills</th><th>Tiros</th><th>Tiros/kill</th><th>Rajadas 7+</th></tr>"
                + linhas + "</table>")
    if pa:
        linhas = "".join(f"<tr><td style='white-space:nowrap'>{icone_arma(a)}{esc(armas_mod.nome_arma(a))}</td><td>{v.get('tiros', 0)}</td>"
                         f"<td>{v.get('kills', 0)}</td><td>{(v['tiros'] / v['kills']):.1f}</td></tr>" if v.get("kills") and v.get("tiros") else
                         f"<tr><td style='white-space:nowrap'>{icone_arma(a)}{esc(armas_mod.nome_arma(a))}</td><td>{v.get('tiros', 0)}</td><td>{v.get('kills', 0)}</td><td>—</td></tr>"
                         for a, v in sorted(pa.items(), key=lambda kv: -((kv[1].get("tiros") or 0))))
        out += ("<h3>Arma por arma</h3><table><tr><th>Arma</th><th>Tiros</th><th>Kills</th><th>Tiros/kill</th></tr>" + linhas + "</table>")
    if d.get("municao_infinita"):
        out += "<div class='aviso'>Este mapa tem munição infinita: o jogo não informa os tiros, então só as kills foram contadas.</div>"
    return out


def pg_sessao(sid):
    s = armazem.obter_sessao(sid)
    if not s:
        return pagina("Sessão", "<h1>Sessão não encontrada</h1><a href='/ao-vivo'>Voltar</a>", "/ao-vivo"), 404
    contam = armazem.modos_que_contam()
    treino = s["modo"] == "treino"
    if s["modo"] not in contam:
        estado = ("<div class='aviso'>" + ("<b>Treino:</b> esta sessão tem mais detalhes que as demais, mas " if treino
                                            else "<b>Modo de diversão:</b> ") + "não entra nos números do Hub (Visão geral, Armas e ranking).</div>")
    elif s.get("partida_id"):
        estado = (f"<div class='ok'>Ligada à demo da <a href='/partida/{s['partida_id']}'>partida nº {s['partida_id']}</a>. "
                  "Nas armas e nos gráficos vale a demo (sem duplicar). "
                  + form_post("desvincular", f"<input type='hidden' name='id' value='{s['id']}'>", "Desfazer vínculo", "sec",
                              "Desfazer o vínculo? A sessão voltará a contar sozinha nas armas.") + "</div>")
    else:
        estado = ("<div class='aviso'>Sem demo ligada: esta sessão entra nas contagens de tiros e kills por arma. "
                  "Para completar com acertos e dano, baixe a demo desta partida e analise em "
                  "<a href='/analisar'>Analisar demos</a>.</div>")
    corpo = (f"<p><a href='/ao-vivo'>← Ao vivo</a></p><h1>{esc(s['mapa'] or '')} · {esc(s['modo_nome'] or '')}</h1>"
             f"<div class='sub'>{data_br(s['iniciado'])}</div>" + estado
             + bloco_config(s["iniciado"], True, titulo="Configuração usada nesta sessão")
             + (bloco_treino(s) if treino else "") + bloco_sessao(s))
    return pagina("Sessão ao vivo", corpo, "/ao-vivo"), 200


# ---- ajustes ---------------------------------------------------------------------
def pg_ajustes():
    aj = armazem.ajustes_todos()
    det = config_cs.detectar_steamid()
    usuario = config_cs.achar_userdata()
    pastas = "".join(f"<li><code>{esc(str(u['pasta']))}</code> <span class='sub'>(conta {u['conta']}, SteamID {u['steamid64']})</span></li>"
                     for u in usuario) or "<li>nenhuma encontrada</li>"
    tamanho = armazem.CAMINHO_DB.stat().st_size // 1024 if armazem.CAMINHO_DB.exists() else 0

    def campo(nome, rot, valor, dica=""):
        return (f"<div class='campo'><label>{esc(rot)}</label><input type='text' name='{nome}' value='{esc(valor or '')}'>"
                + (f"<small>{dica}</small>" if dica else "") + "</div>")

    def sel(nome, rot, opcoes, atual, dica=""):
        ops = "".join(f"<option value='{v}'{' selected' if v == atual else ''}>{esc(t)}</option>" for v, t in opcoes)
        return (f"<div class='campo'><label>{esc(rot)}</label><select name='{nome}'>{ops}</select>"
                + (f"<small>{dica}</small>" if dica else "") + "</div>")

    def secao(titulo, desc):
        return f"<h2 class='sec-h'>{esc(titulo)}</h2><p class='sec-d'>{desc}</p>"
    sim_nao = [("1", "Sim"), ("0", "Não")]
    form = (f"<form method='post' action='/acao/ajustes'><input type='hidden' name='t' value='{E.token}'>"
            + secao("Aparência", "Escolha o visual do programa. “Automático” segue o tema do Windows. Também dá para trocar pelo botão ◐ no menu.")
            + "<div class='tsel'><button type='button' data-t='auto' onclick=\"tema('auto')\">◐ Automático</button>"
              "<button type='button' data-t='light' onclick=\"tema('light')\">☀ Claro</button>"
              "<button type='button' data-t='dark' onclick=\"tema('dark')\">☾ Escuro</button></div>"
            + secao("Você e o seu equipamento", "Usados para saber quem é você nas demos e para calcular a sua sensibilidade real.")
            + campo("meu_steamid", "Seu SteamID64", aj.get("meu_steamid") or det,
                    f"Achei sozinho: {esc(det or 'não encontrado')}. É assim que o Hub sabe qual jogador é você.")
            + campo("dpi", "DPI do mouse", aj.get("dpi"), "Aparece no programa do seu mouse. Ex.: 800.")
            + campo("hz", "Taxa de atualização do monitor (Hz)", aj.get("hz"), "Ex.: 144, 165, 240.")
            + campo("sens", "Sensibilidade do jogo (rifle)", aj.get("sens"),
                    "Só preencha se o Hub não conseguir ler do jogo.")
            + secao("Demos", "Demos são os arquivos das suas partidas. O Hub as analisa para mostrar seus pontos fracos.")
            + sel("auto_demos", "Analisar demos novas sozinho", sim_nao, "1" if auto_ligado() else "0",
                  "Recomendado. O Hub confere a pasta do jogo e as pastas cadastradas (mais abaixo) a cada 15 segundos.")
            + secao("Painel ao vivo", "O que entra nos números do Hub quando você joga com o painel ligado.")
            + campo("modos_contam", "Modos que contam nos números",
                    aj.get("modos_contam") if aj.get("modos_contam") is not None else armazem.MODOS_CONTAM_PADRAO,
                    "Separe por vírgula. Opções: competitivo, wingman, casual, demolicao, dm, arms, perigo. "
                    "Treino (mapas da oficina) nunca conta; modos de diversão ficam de fora, a menos que você os inclua.")
            + secao("Ao ligar o computador", "Deixa o CS2 Coach aberto em segundo plano (perto do relógio) para o painel ao vivo já estar pronto quando você abrir o CS2.")
            + (sel("iniciar_windows", "Abrir junto com o Windows", sim_nao, "1" if iniciar_com_windows_ativo() else "0")
               if pode_iniciar_com_windows() else
               "<p class='nota'>Disponível só no programa instalado pelo <code>CS2Coach-Setup.exe</code>.</p>")
            + secao("Atualizações", "O programa confere sozinho toda vez que abre. Nenhum dado seu é enviado: ele só pergunta ao GitHub qual é a versão mais nova.")
            + sel("avisar_atualizacao", "Procurar atualizações sozinho", sim_nao, "0" if (aj.get("avisar_atualizacao") or "1") == "0" else "1")
            + sel("baixar_auto", "Baixar a atualização assim que ela sair", sim_nao, "0" if (aj.get("baixar_auto") or "1") == "0" else "1",
                  "Assim só falta um clique em “Instalar agora”.")
            + "<details class='av'><summary>Avançado (só mexa se o Hub não achou sozinho)</summary>"
            + campo("pasta_cfg_usuario", "Pasta de configuração do usuário", aj.get("pasta_cfg_usuario"),
                    "Ex.: ...\\Steam\\userdata\\&lt;número&gt;\\730\\local\\cfg")
            + campo("pasta_cfg_jogo", "Pasta cfg do jogo", aj.get("pasta_cfg_jogo"),
                    "Ex.: ...\\Counter-Strike Global Offensive\\game\\csgo\\cfg")
            + campo("repo_github", "Repositório do GitHub (usuario/nome)", aj.get("repo_github") or REPO,
                    "Já vem preenchido. Só mude se quem te passou o programa avisar.")
            + "</details>"
            + "<p><button>Salvar ajustes</button></p></form>")
    dados = (f"<h2 class='sec-h'>Seus dados</h2><p>Tudo fica em <code>{esc(str(armazem.CAMINHO_DB))}</code> ({tamanho} KB). Para fazer backup, "
             "copie a pasta <code>dados</code>; para começar do zero, apague-a (com o Hub fechado). Nada sai do seu computador.</p>"
             "<p><a class='btn' href='/backup.db'>Fazer backup dos meus dados</a> "
             "<a class='btn sec' href='/exportar.json'>Exportar resumo (JSON)</a> "
             "<a class='btn sec' href='/diagnostico'>Relatório de diagnóstico</a></p>"
             "<p class='nota'>O backup é um arquivo único com tudo (partidas, ajustes, meta). O relatório de diagnóstico serve para mandar "
             "a quem está te ajudando quando algo não funciona.</p>"
             "<details><summary>Restaurar um backup</summary><p>Troca os dados deste computador pelos do arquivo. "
             "<b>Antes, o banco atual é guardado ao lado</b> (nada se perde).</p>"
             "<p><input type='file' id='bk' accept='.db' aria-label='Arquivo de backup'> "
             "<button type='button' onclick='restaurarBackup()'>Restaurar</button></p></details>"
             "<script>function restaurarBackup(){var f=document.getElementById('bk').files[0];if(!f){alert('Escolha o arquivo de backup (.db).');return}"
             "if(!confirm('Trocar os dados deste computador pelos do backup? O banco atual será guardado ao lado.'))return;"
             "var r=new FileReader();r.onload=function(){var b=new Uint8Array(r.result),t='';for(var i=0;i<b.length;i+=32768)"
             "t+=String.fromCharCode.apply(null,b.subarray(i,i+32768));"
             "fetch('/acao/restaurar-backup',{method:'POST',body:new URLSearchParams({t:TK,dados:btoa(t)})}).then(function(){location.href='/ajustes'})};"
             "r.readAsArrayBuffer(f)}</script>")
    portatil = ("<h2 class='sec-h'>Levar meus dados para outro computador</h2>"
                "<p>Gera um arquivo <b>criptografado com uma senha sua</b> com o essencial: ajustes, resumo das partidas, desempenho por arma, "
                "meta, plano de treino e lista de amigos. <b>Não vão</b> as demos, as pastas do seu PC nem links de troca. "
                "No outro computador, instale o CS2 Coach e importe o arquivo aqui.</p>"
                + form_post("perfil-exportar",
                            "<input type='password' name='senha' placeholder='Crie uma senha (mín. 8)' autocomplete='new-password' "
                            "aria-label='Senha do perfil' minlength='8' required style='width:240px'> "
                            "<input type='password' name='senha2' placeholder='Repita a senha' autocomplete='new-password' "
                            "aria-label='Repita a senha' minlength='8' required style='width:200px'>", "Exportar perfil")
                + "<p class='nota'>Guarde a senha: <b>não existe recuperação</b>. Sem ela, ninguém (nem eu) consegue abrir o arquivo.</p>"
                "<details><summary>Importar um perfil</summary><p><input type='file' id='pf' accept='.cs2perfil' aria-label='Arquivo do perfil'> "
                "<input type='password' id='pfs' placeholder='Senha do perfil' autocomplete='off' aria-label='Senha do perfil' style='width:200px'> "
                "<button type='button' onclick='perfilImportar()'>Importar</button></p>"
                "<p class='nota'>A importação só <b>acrescenta</b>: não apaga nem troca o que já existe neste computador.</p></details>"
                "<script>function perfilImportar(){var f=document.getElementById('pf').files[0],s=document.getElementById('pfs').value;"
                "if(!f){alert('Escolha o arquivo do perfil (.cs2perfil).');return}if(!s){alert('Digite a senha do perfil.');return}"
                "var r=new FileReader();r.onload=function(){var b=new Uint8Array(r.result),t='';for(var i=0;i<b.length;i+=32768)"
                "t+=String.fromCharCode.apply(null,b.subarray(i,i+32768));"
                "var q=new URLSearchParams({t:TK,senha:s,dados:btoa(t)});"
                "fetch('/acao/perfil-importar',{method:'POST',body:q}).then(function(){location.href='/ajustes'})};r.readAsArrayBuffer(f)}</script>")
    bloco_pastas = bloco_pastas_demos("/ajustes")
    return pagina("Ajustes", f"<h1>Ajustes</h1><div class='sub'>CS2 Coach versão {esc(VERSAO)}</div>{card_atualizacao('/ajustes')}{form}"
                  f"{bloco_pastas}<h2 class='sec-h'>Contas do Steam neste PC</h2><ul>{pastas}</ul>{dados}{portatil}", "/ajustes")


# ---- qualidade de vida: diagnostico, backup, iniciar com o Windows ----
CHAVE_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"


def pode_iniciar_com_windows():
    return os.name == "nt" and bool(getattr(sys, "frozen", False))


def iniciar_com_windows_ativo():
    if not pode_iniciar_com_windows():
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CHAVE_RUN) as k:
            winreg.QueryValueEx(k, "CS2Coach")
        return True
    except OSError:
        return False


def definir_iniciar_com_windows(ligar):
    """Liga/desliga a entrada do CS2 Coach na inicializacao do Windows (so do usuario atual). Abre direto na bandeja."""
    if not pode_iniciar_com_windows():
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CHAVE_RUN, 0, winreg.KEY_SET_VALUE) as k:
            if ligar:
                winreg.SetValueEx(k, "CS2Coach", 0, winreg.REG_SZ, f'"{sys.executable}" --iniciar-na-bandeja')
            else:
                with contextlib.suppress(FileNotFoundError):
                    winreg.DeleteValue(k, "CS2Coach")
        return True
    except OSError:
        return False


def _cauda(arq, n):
    try:
        linhas = Path(arq).read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(linhas[-n:]) or "(vazio)"
    except OSError:
        return "(não existe)"


def pg_diagnostico():
    texto = relatorio_diagnostico()
    corpo = ("<p><a href='/ajustes'>← Ajustes</a></p><h1>Relatório de diagnóstico</h1>"
             "<p class='sub'>Mostra o estado do programa para achar o motivo de um problema. Não tem senhas nem dados da sua conta.</p>"
             "<p><button class='btn' id='cp' type='button'>Copiar o texto</button> "
             "<a class='btn sec' href='/diagnostico.txt?baixar=1'>Baixar como arquivo</a> <span class='nota' id='ok'></span></p>"
             f"<textarea id='tx' readonly style='width:100%;min-height:60vh;font-family:Consolas,monospace;font-size:12px;"
             f"background:var(--card2);color:var(--tx);border:1px solid var(--stroke);border-radius:10px;padding:10px'>{esc(texto)}</textarea>"
             "<script>document.getElementById('cp').onclick=function(){var t=document.getElementById('tx');t.focus();t.select();"
             "var ok=false;try{ok=document.execCommand('copy')}catch(e){}"
             "if(!ok&&navigator.clipboard){navigator.clipboard.writeText(t.value);ok=true}"
             "document.getElementById('ok').textContent=ok?'Copiado! Cole na mensagem para o desenvolvedor.':'Selecione o texto e use Ctrl+C.'};</script>")
    return pagina("Diagnóstico", corpo, "/ajustes")


def relatorio_diagnostico():
    """Texto simples com o estado do programa, para copiar e mandar quando algo nao funciona. Sem dados pessoais alem de pastas."""
    import platform
    L = ["CS2 COACH — RELATÓRIO DE DIAGNÓSTICO", f"Gerado em: {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}", ""]

    def sec(t):
        L.extend(["", f"== {t} =="])
    sec("Programa")
    L += [f"Versão: {VERSAO}", f"Instalado (.exe): {bool(getattr(sys, 'frozen', False))}", f"Python: {platform.python_version()}",
          f"Sistema: {platform.platform()}", f"Pasta de dados: {armazem.PASTA_DADOS}"]
    sec("Dados")
    try:
        L.append(f"Partidas analisadas: {len(armazem.listar_partidas())}")
        L.append(f"Tamanho do banco: {armazem.CAMINHO_DB.stat().st_size // 1024} KB")
        sid = steam_do_usuario()
        L.append(f"SteamID configurado: {'...' + sid[-4:] if sid else 'não'}")
        L.append(f"Modos que contam: {armazem.ajuste_get('modos_contam')}")
        L.append(f"Meta pessoal: {'sim' if _meta_carregar() else 'não'}")
    except Exception as exc:
        L.append(f"(erro ao ler dados: {exc})")
    sec("Ao vivo (conexão com o jogo)")
    L.append(f"Porta: {E.porta_gsi} | erro ao ligar: {E.gsi_erro or 'nenhum'}")
    c = E.coach
    if c is not None:
        try:
            ult = getattr(c, "ultimo_pacote", None)
            L += [f"Último pacote do jogo: {'nunca' if not ult else f'há {time.time() - ult:.0f} s'}",
                  f"Mapa: {c.mapa} | Modo: {c.modo} (forçado: {c.modo_forcado}) | Fase: {c.fase_mapa}",
                  f"Minutos de sessão: {c.minutos_sessao():.0f} | Derrotas seguidas: {c.derrotas_seguidas}"]
        except Exception as exc:
            L.append(f"(erro: {exc})")
    sec("Atualização")
    L += [f"Versão nova: {E.update['versao'] if E.update else 'nenhuma'}", f"Erro ao conferir: {E.update_erro or 'nenhum'}",
          f"Última conferência: {datetime.fromtimestamp(E.update_checado_em).strftime('%H:%M:%S') if E.update_checado_em else 'ainda não'}"]
    sec("Imagens dos mapas")
    try:
        L.append(str(radar_mapas.STATUS))
    except Exception:
        L.append("(indisponível)")
    sec("Quedas do programa (queda.log, últimas linhas)")
    L.append(_cauda(armazem.PASTA_DADOS / "queda.log", 40))
    sec("Janela (janela.log, últimas linhas)")
    L.append(_cauda(armazem.PASTA_DADOS / "janela.log", 25))
    sec("Registro do programa (hub.log, últimas linhas)")
    L.append(_cauda(armazem.PASTA_DADOS / "hub.log", 60))
    return "\n".join(L) + "\n"


def backup_banco():
    """Copia consistente do banco (mesmo com o Hub em uso) usando a API de backup do SQLite."""
    import sqlite3
    import tempfile
    tmp = Path(tempfile.mkdtemp()) / "cs2coach_backup.db"
    src = sqlite3.connect(str(armazem.CAMINHO_DB), timeout=30)
    dst = sqlite3.connect(str(tmp))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    dados = tmp.read_bytes()
    with contextlib.suppress(OSError):
        tmp.unlink()
        tmp.parent.rmdir()
    return dados


def exportar_json():
    sid = escopo()
    return json.dumps({"exportado_em": datetime.now().isoformat(timespec="seconds"),
                       "partidas": armazem.listar_partidas(sid), "historico": armazem.historico(sid),
                       "armas": armas_mod.ranking(armazem.armas_agregadas(sid)), "sessoes": armazem.listar_sessoes(500)},
                      ensure_ascii=False, indent=1, default=float)


# --------------------------------------------------------------------------
# Servidor
# --------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    # -- seguranca: so aceita pedidos feitos para localhost
    def _host_ok(self):
        host = (self.headers.get("Host") or "").lower()
        return host in (f"127.0.0.1:{E.porta}", f"localhost:{E.porta}")

    def _enviar(self, corpo, status=200, tipo="text/html; charset=utf-8", extra=None):
        dados = corpo.encode("utf-8") if isinstance(corpo, str) else corpo
        self.send_response(status)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(dados)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(dados)

    def _responder_instalando(self):
        corpo = ("<!doctype html><html lang='pt-BR'><head><meta charset='utf-8'><title>Atualizando</title>"
                 f"<style>{CSS}</style></head><body><div class='wrap'><h1>Atualizando o CS2 Coach...</h1>"
                 "<p>O instalador está rodando. Esta janela fecha sozinha e o CS2 Coach abre de novo em instantes "
                 "(se não abrir, procure “CS2 Coach” no menu Iniciar). Seus dados foram mantidos.</p></div></body></html>")
        self._enviar(corpo, 200, "text/html; charset=utf-8")

    def _redirecionar(self, destino):
        self.send_response(303)
        self.send_header("Location", destino)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        if not self._host_ok():
            return self._enviar("Acesso negado.", 403, "text/plain; charset=utf-8")
        u = urlparse(self.path)
        q = parse_qs(u.query)
        seg = [unquote(s) for s in u.path.strip("/").split("/") if s]
        try:
            if not seg:
                if armazem.ajuste_get("configurado") is None:
                    return self._redirecionar("/bem-vindo")
                return self._enviar(pg_inicio())
            if seg[0] == "ping":
                return self._enviar("cs2coach-hub", tipo="text/plain; charset=utf-8")
            if seg[0] == "mostrar":
                if E.mostrar_janela:
                    E.mostrar_janela()
                else:
                    webbrowser.open(f"http://127.0.0.1:{E.porta}")
                return self._enviar("ok", tipo="text/plain; charset=utf-8")
            if seg[0] == "abrir":
                alvo = (q.get("u") or [""])[0]
                if alvo.startswith(("https://github.com/", "https://steamcommunity.com/", "https://metabot.gg/", f"http://127.0.0.1:{E.porta_gsi}/")):
                    webbrowser.open(alvo)
                return self._enviar("ok", tipo="text/plain; charset=utf-8")
            if seg[0] == "bem-vindo":
                p_ = (q.get("passo") or ["1"])[0]
                return self._enviar(pg_bem_vindo(int(p_) if p_.isdigit() else 1))
            rota = seg[0]
            if rota == "partidas" and len(seg) == 1:
                return self._enviar(pg_partidas(q))
            if rota == "partida" and len(seg) >= 2 and seg[1].isdigit():
                pid = int(seg[1])
                if len(seg) == 3 and seg[2] == "relatorio":
                    h = armazem.html_partida(pid)
                    if h is None:
                        return self._enviar("Relatório não encontrado.", 404, "text/plain; charset=utf-8")
                    return self._enviar(h, extra={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"})
                if len(seg) == 3 and seg[2] == "kills":
                    corpo, status = pg_kills(pid, q)
                    return self._enviar(corpo, status)
                if len(seg) == 3 and seg[2] == "replay":
                    corpo, status = pg_replay(pid)
                    return self._enviar(corpo, status)
                if len(seg) == 3 and seg[2] == "replay.json":
                    dados = replay_mod.ler(armazem.PASTA_DADOS, pid)
                    if dados is None:
                        return self._enviar("{}", 404, "application/json")
                    return self._enviar(dados, 200, "application/json")
                corpo, status = pg_partida(pid)
                return self._enviar(corpo, status)
            if rota == "radar-img" and len(seg) > 1:
                nome = seg[1][:-4] if seg[1].endswith(".png") else ""
                rd = radar_mapas.obter(PASTA_RADARES, nome)
                if not rd:
                    return self._enviar("", 404, "text/plain; charset=utf-8")
                dados = rd["png"].read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(dados)))
                self.send_header("Cache-Control", "max-age=3600")
                self.end_headers()
                self.wfile.write(dados)
                return
            if rota == "radar":
                return self._enviar(pg_radar(q))
            if rota == "calor":
                return self._enviar(pg_calor(q))
            if rota == "rever":
                return self._enviar(pg_rever(q))
            if rota == "evolucao":
                return self._enviar(pg_evolucao())
            if rota == "treino":
                return self._enviar(pg_treino())
            if rota == "glossario":
                return self._enviar(pg_glossario())
            if rota == "meta":
                return self._enviar(pg_meta())
            if rota == "feedback":
                return self._enviar(pg_feedback())
            if rota == "inventario":
                return self._enviar(pg_inventario(q))
            if rota == "armas" and len(seg) == 1:
                return self._enviar(pg_armas(q))
            if rota == "arma" and len(seg) == 2:
                corpo, status = pg_arma(seg[1])
                return self._enviar(corpo, status)
            if rota == "configuracoes":
                return self._enviar(pg_configuracoes())
            if rota == "analisar":
                return self._enviar(pg_analisar())
            if rota == "ao-vivo":
                return self._enviar(pg_ao_vivo())
            if rota == "sessao" and len(seg) == 2 and seg[1].isdigit():
                corpo, status = pg_sessao(int(seg[1]))
                return self._enviar(corpo, status)
            if rota == "ajustes":
                return self._enviar(pg_ajustes())
            if rota == "img" and len(seg) == 3 and seg[1] == "arma" and seg[2].endswith(".png"):
                nome = seg[2][:-4]
                arq = armazem.PASTA_DADOS / "armas_img" / f"{nome}.png"
                if not arq.is_file():
                    arq = icones.arquivo_incluido(nome) or arq
                if icones.nome_png_valido(nome) and arq.is_file():
                    return self._enviar(arq.read_bytes(), tipo="image/png")
                return self._enviar("Imagem não encontrada.", 404, "text/plain; charset=utf-8")
            if rota == "img" and len(seg) == 3 and seg[1] == "mapa" and seg[2].endswith(".png"):
                nome = seg[2][:-4]
                arq = armazem.PASTA_DADOS / "mapas" / f"{nome}.png"
                if not arq.is_file():
                    arq = armazem.PASTA_DADOS / "radares" / f"{nome}.png"
                if icones.nome_png_valido(nome) and arq.is_file():
                    return self._enviar(arq.read_bytes(), tipo="image/png")
                return self._enviar("Imagem não encontrada.", 404, "text/plain; charset=utf-8")
            if rota == "diagnostico" and len(seg) == 1:
                return self._enviar(pg_diagnostico())
            if rota == "diagnostico.txt":
                return self._enviar(relatorio_diagnostico(), tipo="text/plain; charset=utf-8",
                                    extra={"Content-Disposition": 'attachment; filename="cs2coach-diagnostico.txt"'} if "baixar" in q else None)
            if rota == "backup.db":
                return self._enviar(backup_banco(), tipo="application/octet-stream",
                                    extra={"Content-Disposition": f'attachment; filename="cs2coach_backup_{date.today().isoformat()}.db"'})
            if rota == "exportar.json":
                return self._enviar(exportar_json(), tipo="application/json; charset=utf-8",
                                    extra={"Content-Disposition": 'attachment; filename="cs2coach_resumo.json"'})
            return self._enviar(pagina("Não encontrado", "<h1>Página não encontrada</h1><a href='/'>Voltar ao início</a>"), 404)
        except Exception as exc:
            traceback.print_exc()
            return self._enviar(pagina("Erro", f"<h1>Algo deu errado</h1><pre>{esc(str(exc))}</pre><a href='/'>Voltar</a>"), 500)

    def do_POST(self):
        if not self._host_ok():
            return self._enviar("Acesso negado.", 403, "text/plain; charset=utf-8")
        origem = self.headers.get("Origin")
        if origem and origem not in (f"http://127.0.0.1:{E.porta}", f"http://localhost:{E.porta}"):
            return self._enviar("Origem não permitida.", 403, "text/plain; charset=utf-8")
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n > (200_000_000 if self.path.endswith(("/acao/perfil-importar", "/acao/restaurar-backup")) else 1_000_000):
                return self._enviar("Pedido grande demais.", 413, "text/plain; charset=utf-8")
            campos = {k: v[0] for k, v in parse_qs(self.rfile.read(n).decode("utf-8", "replace")).items()}
        except Exception:
            return self._enviar("Pedido inválido.", 400, "text/plain; charset=utf-8")
        if not secrets.compare_digest(campos.get("t", ""), E.token):
            return self._enviar("Sessão expirada. Volte à página anterior e recarregue (F5).", 403, "text/plain; charset=utf-8")
        caminho = urlparse(self.path).path
        if caminho.startswith("/janela/"):
            return self._janela(caminho.rsplit("/", 1)[-1], campos.get("a", ""))
        acao = caminho.rsplit("/", 1)[-1]
        try:
            self._acao(acao, campos)
        except Exception as exc:
            traceback.print_exc()
            with E.lock:
                E.mensagem = f"Não consegui concluir a ação: {esc(str(exc))}"
            self._redirecionar("/")

    def _janela(self, acao, arg):
        """Botoes da barra do topo e arraste da janela: chamados pela pagina por HTTP local (token obrigatorio)."""
        j = E.janela_obj
        metodos = {"minimizar": lambda: j.minimizar(), "alternar": lambda: j.alternar_maximizar(), "fechar": lambda: j.fechar(),
                   "tela_cheia": lambda: j.alternar_tela_cheia(), "arrastar": lambda: j.arrastar(),
                   "redimensionar": lambda: j.redimensionar(arg if arg in ("l", "r", "t", "b", "tl", "tr", "bl", "br") else "")}
        if j is None or acao not in metodos:
            return self._enviar("", 404, "text/plain; charset=utf-8")

        def rodar():
            try:
                metodos[acao]()
            except Exception:
                janela_mod.registrar_erro(f"janela/{acao}")
        threading.Thread(target=rodar, daemon=True).start()
        self._enviar("ok", 200, "text/plain; charset=utf-8")

    def _acao(self, acao, c):
        if acao == "ajustes":
            for k in ("meu_steamid", "auto_demos", "avisar_atualizacao", "baixar_auto", "repo_github", "sens", "dpi", "hz", "modos_contam", "pasta_cfg_usuario", "pasta_cfg_jogo"):
                if k in c:
                    v = c[k].strip().strip('"')
                    if k in ("meu_steamid", "sens", "dpi", "hz") and v and not v.replace(".", "", 1).isdigit():
                        with E.lock:
                            E.mensagem = f"O valor de “{esc(k)}” precisa ser um número."
                        return self._redirecionar("/ajustes")
                    armazem.ajuste_set(k, v)
            if "iniciar_windows" in c and pode_iniciar_com_windows():
                if not definir_iniciar_com_windows(c["iniciar_windows"] == "1"):
                    with E.lock:
                        E.mensagem = "Salvei os ajustes, mas o Windows não deixou mudar a inicialização automática."
                    return self._redirecionar("/ajustes")
            radar_mod.esquecer_falhas()
            with E.lock:
                E.mensagem = "Ajustes salvos."
            return self._redirecionar("/ajustes")
        if acao == "radar-buscar":
            iniciar_busca_radares(True)
            with E.lock:
                E.mensagem = "Procurando as imagens dos mapas no seu jogo. Recarregue a página em alguns segundos."
            return self._redirecionar("/radar")
        if acao == "ler-config":
            aj = armazem.ajustes_todos()
            conf = config_cs.ler_configuracoes(aj.get("pasta_cfg_usuario") or None, aj.get("pasta_cfg_jogo") or None)
            if not conf.get("arquivos"):
                with E.lock:
                    E.mensagem = "Não achei arquivos de configuração do CS2 nas pastas. " + " ".join(conf.get("avisos", []))
                return self._redirecionar("/configuracoes")
            _, mudou = armazem.salvar_config(conf)
            with E.lock:
                E.mensagem = ("Configurações lidas: encontrei mudanças desde a última leitura." if mudou
                              else "Configurações lidas: nada mudou desde a última leitura.")
            return self._redirecionar("/configuracoes")
        if acao == "analisar":
            texto = (c.get("caminho") or "").strip()
            demos, pasta = _demos_do_caminho(texto) if texto else ([], None)
            if not demos:
                with E.lock:
                    E.mensagem = "Não encontrei nenhum arquivo .dem nesse caminho."
                return self._redirecionar("/analisar")
            if pasta and Path(texto).is_dir() and texto.strip().strip('"') not in lista_pastas_demos():
                salvar_pastas_demos(lista_pastas_demos() + [texto])
            ok = iniciar_analise(demos, steam_do_usuario(), (c.get("nick") or "").strip(), c.get("refazer") == "1")
            if not ok:
                with E.lock:
                    E.mensagem = "Já existe uma análise em andamento. Aguarde terminar."
            return self._redirecionar("/analisar")
        if acao == "add-pasta":
            destino = c.get("volta") if c.get("volta") in ("/ajustes", "/analisar", "/bem-vindo?passo=3") else "/analisar"
            novo = (c.get("caminho") or "").strip().strip('"')
            if not novo or not Path(novo).expanduser().is_dir():
                with E.lock:
                    E.mensagem = "Essa pasta não existe neste computador. Confira o caminho (ex.: D:\\Demos)."
                return self._redirecionar(destino)
            atuais = lista_pastas_demos()
            if novo in atuais:
                with E.lock:
                    E.mensagem = "Essa pasta já está na lista."
            else:
                salvar_pastas_demos(atuais + [novo])
                with E.lock:
                    E.mensagem = "Pasta adicionada. O Hub vai procurar demos nela a cada 15 segundos."
            return self._redirecionar(destino)
        if acao == "rem-pasta":
            destino = c.get("volta") if c.get("volta") in ("/ajustes", "/analisar", "/bem-vindo?passo=3") else "/analisar"
            atuais = lista_pastas_demos()
            if (c.get("i") or "").isdigit() and int(c["i"]) < len(atuais):
                atuais.pop(int(c["i"]))
                salvar_pastas_demos(atuais)
                with E.lock:
                    E.mensagem = "Pasta removida da lista (os arquivos não foram apagados)."
            return self._redirecionar(destino)
        if acao == "buscar-demos":
            destino = c.get("volta") if c.get("volta") in ("/ajustes", "/analisar", "/bem-vindo?passo=3") else "/analisar"
            criadas = garantir_pasta_replays()
            E.auto["profundo"] = varredura_profunda()
            achadas = todas_as_demos()
            with E.lock:
                if achadas:
                    pastas = sorted({str(d.parent) for d in achadas})
                    E.mensagem = (f"Encontrei {len(achadas)} demo(s) em {len(pastas)} pasta(s): " + ", ".join(esc(x) for x in pastas[:4])
                                  + (" ..." if len(pastas) > 4 else "") + ". As novas (dos últimos 30 dias) entram sozinhas; para as antigas use "
                                  "“Analisar todas” em Analisar demos.")
                else:
                    E.mensagem = ("Não encontrei nenhuma demo. O CS2 só gera o arquivo quando você baixa o replay da partida "
                                  "(Assistir → Suas partidas) ou grava com <code>record</code> no console."
                                  + (" Criei a pasta replays do jogo para já ficar vigiada." if criadas else ""))
            return self._redirecionar(destino)
        if acao == "analisar-todas":
            demos = todas_as_demos()
            if not demos:
                with E.lock:
                    E.mensagem = "Não encontrei nenhum arquivo .dem nas pastas cadastradas."
                return self._redirecionar(c.get("volta") if c.get("volta") == "/bem-vindo?passo=3" else "/analisar")
            if not iniciar_analise(demos, steam_do_usuario(), None, False):
                with E.lock:
                    E.mensagem = "Já existe uma análise em andamento. Aguarde terminar."
            return self._redirecionar(c.get("volta") if c.get("volta") == "/bem-vindo?passo=3" else "/analisar")
        if acao == "meta-salvar":
            todos = armazem.resultados(escopo())
            try:
                alvo = float((c.get("alvo") or "").replace(",", ".")) if (c.get("alvo") or "").strip() else None
                armazem.ajuste_set("meta_pessoal", json.dumps(metricas_mod.nova_meta(c.get("metrica") or "", alvo, todos), ensure_ascii=False))
            except (ValueError, KeyError):
                with E.lock:
                    E.mensagem = "Não consegui criar a meta: confira o valor."
            atualizar_foco()
            return self._redirecionar("/meta")
        if acao == "meta-encerrar":
            armazem.ajuste_set("meta_pessoal", "")
            atualizar_foco()
            return self._redirecionar("/meta")
        if acao == "treino-novo":
            plano_atual(forcar=True)
            return self._redirecionar("/treino")
        if acao == "perfil-exportar":
            if c.get("senha", "") != c.get("senha2", ""):
                with E.lock:
                    E.mensagem = "As duas senhas não são iguais. Tente de novo."
                return self._redirecionar("/ajustes")
            try:
                blob = perfil_mod.cifrar(perfil_mod.montar(steam_do_usuario()), c.get("senha", ""))
            except perfil_mod.PerfilErro as e:
                with E.lock:
                    E.mensagem = esc(str(e))
                return self._redirecionar("/ajustes")
            return self._enviar(blob, tipo="application/octet-stream",
                                extra={"Content-Disposition": f'attachment; filename="cs2coach_perfil_{date.today().isoformat()}.cs2perfil"'})
        if acao == "restaurar-backup":
            try:
                copia = armazem.restaurar_backup(base64.b64decode(c.get("dados", ""), validate=False))
                msg = f"Backup restaurado. O banco que estava aqui foi guardado como {esc(copia)} (na pasta de dados)."
            except (ValueError, OSError) as e:
                msg = "Não consegui restaurar: " + esc(str(e))
            with E.lock:
                E.mensagem = msg
            return self._redirecionar("/ajustes")
        if acao == "perfil-importar":
            try:
                perfil = perfil_mod.decifrar(base64.b64decode(c.get("dados", ""), validate=False), c.get("senha", ""))
                r = perfil_mod.importar(perfil)
                msg = (f"Perfil importado: {r['partidas_novas']} partida(s) nova(s) ({r['partidas_ja_existiam']} já existiam), "
                       f"{r['sessoes']} sessão(ões), {r['amigos']} amigo(s) e {r['ajustes']} ajuste(s).")
                if r["partidas_ignoradas"]:
                    msg += f" {r['partidas_ignoradas']} item(ns) inválido(s) foram ignorados."
            except (perfil_mod.PerfilErro, ValueError) as e:
                msg = "Não consegui importar: " + esc(str(e))
            with E.lock:
                E.mensagem = msg
            return self._redirecionar("/ajustes")
        if acao == "inv-amigo-add":
            sid = inv_mod.achar_steamid(c.get("perfil", ""))
            troca = (c.get("troca") or "").strip()
            lista = inv_mod.amigos()
            with E.lock:
                if not sid:
                    E.mensagem = "Não consegui achar o SteamID nesse perfil. Cole o link completo do perfil ou o número de 17 dígitos."
                elif troca and not inv_mod.link_de_troca_valido(troca):
                    E.mensagem = "Esse link de troca não parece o oficial da Steam (steamcommunity.com/tradeoffer/new/?partner=...&token=...)."
                    sid = None
                elif len(lista) >= 30:
                    E.mensagem = "Limite de 30 amigos na lista."
                    sid = None
                else:
                    E.mensagem = "Amigo adicionado."
            if sid:
                lista = [a for a in lista if a["sid"] != sid] + [{"sid": sid, "nome": (c.get("nome") or "").strip()[:40], "troca": troca}]
                inv_mod.salvar_amigos(lista)
                return self._redirecionar(f"/inventario?de={sid}")
            return self._redirecionar("/inventario")
        if acao == "inv-amigo-del":
            inv_mod.salvar_amigos([a for a in inv_mod.amigos() if a["sid"] != (c.get("sid") or "")])
            return self._redirecionar("/inventario")
        if acao == "treino-feito":
            p = _plano_carregar()
            ids = {i["id"] for i in (p or {}).get("itens", [])}
            if p and (c.get("id") or "") in ids:
                dias = p.setdefault("feito", {}).setdefault(c["id"], [])
                hoje_s = date.today().isoformat()
                if hoje_s in dias:
                    dias.remove(hoje_s)
                else:
                    dias.append(hoje_s)
                _plano_guardar(p)
            return self._redirecionar("/treino")
        if acao in ("reanalisar", "reanalisar-todas"):
            sid = steam_do_usuario()
            if acao == "reanalisar":
                d = armazem.obter_partida(int(c["id"])) if (c.get("id") or "").isdigit() else None
                nomes = [d["demo"]] if d else []
            else:
                nomes = [r["res"].get("meta", {}).get("demo") for r in partidas_sem_detalhe(armazem.resultados(escopo()))]
            achadas = [x for x in (_acha_demo(n) for n in nomes if n) if x]
            if not achadas:
                with E.lock:
                    E.mensagem = ("Não encontrei o arquivo da demo nas pastas vigiadas. Adicione a pasta onde ela está em "
                                  "<a href='/analisar'>Analisar demos</a> e tente de novo.")
                return self._redirecionar("/evolucao")
            if not iniciar_analise(achadas, sid, None, True):
                with E.lock:
                    E.mensagem = "Já existe uma análise em andamento. Aguarde terminar."
            else:
                with E.lock:
                    E.mensagem = f"Reanalisando {len(achadas)} partida(s)... acompanhe em Analisar demos."
            return self._redirecionar("/analisar")
        if acao == "excluir-partida" and (c.get("id") or "").isdigit():
            armazem.excluir_partida(int(c["id"]))
            with E.lock:
                E.mensagem = "Partida excluída do Hub (a demo original não foi apagada)."
            return self._redirecionar("/partidas")
        if acao == "desvincular" and (c.get("id") or "").isdigit():
            armazem.desvincular_sessao(int(c["id"]))
            with E.lock:
                E.mensagem = "Vínculo desfeito."
            return self._redirecionar(f"/sessao/{c['id']}")
        if acao == "instalar-gsi":
            with E.lock:
                E.mensagem = instalar_gsi_texto()
            return self._redirecionar("/ao-vivo")
        if acao == "wizard":
            passo = c.get("passo") or ""
            feitos = []
            sid = (c.get("meu_steamid") or "").strip()
            if sid.isdigit():
                armazem.ajuste_set("meu_steamid", sid)
                feitos.append("conta escolhida")
            if passo == "1":
                return self._redirecionar("/bem-vindo?passo=2")
            for k in ("dpi", "hz", "sens"):
                v = (c.get(k) or "").strip().replace(",", ".")
                try:
                    float(v)
                    armazem.ajuste_set(k, v)
                except ValueError:
                    pass
            armazem.ajuste_set("auto_demos", "1" if c.get("auto_demos") == "1" else "0")
            if c.get("instalar_gsi") == "1":
                feitos.append("integração ao vivo: " + instalar_gsi_texto())
            with contextlib.suppress(Exception):
                aj = armazem.ajustes_todos()
                armazem.salvar_config(config_cs.ler_configuracoes(aj.get("pasta_cfg_usuario") or None, aj.get("pasta_cfg_jogo") or None))
                feitos.append("configurações do jogo lidas")
            armazem.ajuste_set("configurado", "1")
            if passo == "2":
                with contextlib.suppress(Exception):          # ja procura e comeca a analisar enquanto o usuario ve o passo 3
                    garantir_pasta_replays()
                    E.auto["profundo"] = varredura_profunda()
                    demos = todas_as_demos()
                    if demos and steam_do_usuario():
                        iniciar_analise(demos, steam_do_usuario(), None, False)
                return self._redirecionar("/bem-vindo?passo=3")
            with E.lock:
                E.mensagem = "Tudo pronto! " + " · ".join(feitos) + "."
            return self._redirecionar("/")
        volta_upd = c.get("volta") if c.get("volta") in ("/", "/ajustes") else "/ajustes"
        if acao == "baixar-atualizacao":
            if not baixar_atualizacao():
                with E.lock:
                    E.mensagem = "Não há atualização para baixar agora."
            return self._redirecionar(volta_upd)
        if acao == "instalar-atualizacao":
            erro = instalar_atualizacao()
            if erro:
                with E.lock:
                    E.mensagem = erro
                return self._redirecionar(volta_upd)
            return self._responder_instalando()
        if acao == "checar-atualizacao":
            u = verificar_atualizacao()
            if u and (armazem.ajuste_get("baixar_auto") or "1") != "0":
                baixar_atualizacao()
            with E.lock:
                E.mensagem = (f"Versão nova encontrada: {esc(u['versao'])}." if u else
                              ("Você já está na versão mais recente." if not E.update_erro else f"Não deu para conferir: {esc(E.update_erro)}."))
            return self._redirecionar(volta_upd)
        if acao == "pular-wizard":
            armazem.ajuste_set("configurado", "1")
            return self._redirecionar("/")
        self._enviar("Ação desconhecida.", 400, "text/plain; charset=utf-8")


# --------------------------------------------------------------------------
def iniciar_ao_vivo(host, porta, token):
    """Liga o receptor dos dados do jogo (o mesmo do ao_vivo.py) dentro do Hub."""
    try:
        import ao_vivo
    except Exception as exc:
        E.gsi_erro = f"não consegui carregar o ao_vivo.py ({exc})"
        return
    try:
        coach = ao_vivo.Coach(token)
        srv = ao_vivo.ThreadingHTTPServer((host, porta), ao_vivo.criar_handler(coach))
    except OSError:
        E.gsi_erro = (f"a porta {porta} já está em uso (provavelmente o ao_vivo.py aberto em outra janela)")
        return
    E.coach = coach
    coach.ao_iniciar = lambda: (atualizar_config("ao vivo"), atualizar_foco())
    threading.Thread(target=atualizar_foco, daemon=True).start()
    with contextlib.suppress(Exception):
        if ao_vivo.migrar_cfg(porta, token):
            with E.lock:
                E.mensagem = ("Atualizei o arquivo de integração com o jogo (agora com posição e dano por round). "
                              "Reinicie o CS2 uma vez para valer.")
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def vigia():
        while True:
            time.sleep(0.2)
            coach.fechar_rajadas_inativas()

    threading.Thread(target=vigia, daemon=True).start()


_LOCK_CONFIG = threading.Lock()


def foco_do_dia():
    """Frase curta para o painel ao vivo: a meta pessoal em andamento ou, sem meta, o ponto mais fraco recente."""
    try:
        todos = armazem.resultados(escopo())
        m = _meta_carregar()
        if m:
            a = metricas_mod.avaliar_meta(m, todos)
            suf = a["sufixo"]
            agora = "sem partidas novas ainda" if a["atual"] is None else f"agora {a['atual']:g}{suf}"
            return f"{a['rotulo']} — {agora}, meta {a['alvo']:g}{suf}."
        recentes = todos[-10:]
        pts = []
        for ch, cfg in metricas_mod.FRACOS.items():
            vs = [x for x in (metricas_mod.valor(r["res"], ch) for r in recentes) if x is not None]
            if len(vs) >= 3:
                pts.append((metricas_mod._gravidade(ch, sum(vs) / len(vs)), cfg))
        pts.sort(key=lambda x: -x[0])
        if pts and pts[0][0] > 1.0:
            return f"{pts[0][1]['titulo']}. {pts[0][1]['como']}"
    except Exception:
        pass
    return ""


def atualizar_foco():
    if E.coach is not None:
        E.coach.foco = foco_do_dia()


def atualizar_config(motivo=""):
    """Le a configuracao do jogo agora (sens, mira, video...) e guarda se mudou. Retorna True se mudou."""
    with _LOCK_CONFIG:
        try:
            aj = armazem.ajustes_todos()
            conf = config_cs.ler_configuracoes(aj.get("pasta_cfg_usuario") or None, aj.get("pasta_cfg_jogo") or None)
            if conf.get("arquivos"):
                _, mudou = armazem.salvar_config(conf)
                return mudou
        except Exception:
            pass
    return False


def vigia_config():
    """Confere os arquivos de configuracao do jogo de tempos em tempos e registra qualquer mudanca."""
    while True:
        atualizar_config("vigia")
        time.sleep(20)


def _console_windows(mostrar: bool):
    """No Windows esconde/mostra a janela preta (so quando o icone da bandeja esta funcionando)."""
    if os.name != "nt":
        return
    with contextlib.suppress(Exception):
        import ctypes
        hwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 5 if mostrar else 0)


def iniciar_bandeja(url, janela=None):
    """Icone perto do relogio do Windows (abrir, pasta dos dados, sair), em segundo plano. Devolve o icone ou None."""
    try:
        import pystray
        from PIL import Image, ImageDraw
    except Exception:
        return None
    try:
        from icone_app import desenhar
        img = desenhar(64)
    except Exception:
        img = Image.new("RGBA", (64, 64), (15, 18, 24, 255))
        ImageDraw.Draw(img).ellipse((14, 14, 50, 50), outline=(76, 194, 255, 255), width=4)

    def abrir(icon, item):
        if janela is not None:
            janela.mostrar()
        elif E.mostrar_janela:
            E.mostrar_janela()
        else:
            webbrowser.open(url)

    def pasta(icon, item):
        with contextlib.suppress(Exception):
            if os.name == "nt":
                os.startfile(str(armazem.PASTA_DADOS))   # noqa: S606
            else:
                import subprocess
                subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(armazem.PASTA_DADOS)])

    def sair(icon, item):
        E.parar.set()
        icon.stop()
        if janela is not None:
            janela.sair()

    icone = pystray.Icon("cs2coach", img, "CS2 Coach", menu=pystray.Menu(
        pystray.MenuItem("Abrir o CS2 Coach", abrir, default=True),
        pystray.MenuItem("Abrir a pasta dos dados", pasta),
        pystray.MenuItem("Sair", sair)))
    try:
        icone.run_detached()
    except Exception:
        return None
    return icone


def _instalar_diagnostico_de_queda():
    """Registra erros nao tratados e quedas nativas (travamento do WebView2, por exemplo) em hub.log / queda.log, e detecta se a
    sessao anterior terminou sem fechar direito (marca 'sessao.ativa')."""
    import faulthandler
    pasta = armazem.PASTA_DADOS
    queda = None
    try:
        queda = open(pasta / "queda.log", "a", encoding="utf-8", buffering=1)
        queda.write(f"\n=== {datetime.now():%Y-%m-%d %H:%M:%S} versao {VERSAO} ===\n")
        faulthandler.enable(file=queda, all_threads=True)
    except Exception:
        pass

    def _gravar(titulo, exc_info):
        try:
            with open(pasta / "hub.log", "a", encoding="utf-8") as f:
                f.write(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {titulo}\n")
                traceback.print_exception(*exc_info, file=f)
        except Exception:
            pass
    sys.excepthook = lambda t, v, tb: _gravar("Erro não tratado", (t, v, tb))
    threading.excepthook = lambda a: _gravar(f"Erro numa thread ({getattr(a.thread, 'name', '?')})", (a.exc_type, a.exc_value, a.exc_traceback))

    marca = pasta / "sessao.ativa"
    try:
        if marca.exists():
            quando = marca.read_text(encoding="utf-8", errors="replace").strip()
            E.queda = quando or "horário desconhecido"
            with open(pasta / "hub.log", "a", encoding="utf-8") as f:
                f.write(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] A sessão anterior (iniciada em {E.queda}) terminou sem fechar direito.\n")
        marca.write_text(f"{datetime.now():%d/%m %H:%M}", encoding="utf-8")
    except OSError:
        pass


def _marcar_saida_limpa():
    try:
        (armazem.PASTA_DADOS / "sessao.ativa").unlink(missing_ok=True)
    except OSError:
        pass


def ja_esta_aberto(porta) -> bool:
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{porta}/ping", timeout=2) as r:
            return r.read().decode("utf-8", "ignore").strip() == "cs2coach-hub"
    except Exception:
        return False


def main():
    if len(sys.argv) >= 6 and sys.argv[1] == "--analisar-um":      # processo filho da analise (ver _analisar_isolado)
        sys.exit(_trabalhador_analise(sys.argv[2:6]))
    # versao "sem janela" (pythonw) nao tem terminal: manda as mensagens para um arquivo de log
    if sys.stdout is None or sys.stderr is None:
        log = open(armazem.PASTA_DADOS / "hub.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stdout or log
        sys.stderr = sys.stderr or log
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(Exception):
            stream.reconfigure(errors="replace", line_buffering=True)
    with contextlib.suppress(Exception):
        janela_mod.definir_identidade()     # icone proprio na barra de tarefas
    ap = argparse.ArgumentParser(description="CS2 Coach: Hub (central local).")
    ap.add_argument("--porta", type=int, default=3100, help="porta do Hub (padrão 3100)")
    ap.add_argument("--porta-gsi", type=int, default=3000, help="porta do painel ao vivo (padrão 3000)")
    ap.add_argument("--token", default="cs2coach", help="token do arquivo de integração do jogo")
    ap.add_argument("--sem-ao-vivo", action="store_true", help="não liga o painel ao vivo dentro do Hub")
    ap.add_argument("--sem-navegador", action="store_true", help="não abre janela nem navegador (só o servidor)")
    ap.add_argument("--janela-nativa", action="store_true", help="usa a moldura normal do Windows (sem a barra de título própria)")
    ap.add_argument("--sem-janela", action="store_true", help="usa o navegador em vez da janela própria")
    ap.add_argument("--sem-bandeja", action="store_true", help="não cria o ícone perto do relógio")
    ap.add_argument("--iniciar-na-bandeja", action="store_true", help="abre escondido perto do relogio (usado ao iniciar com o Windows)")
    ap.add_argument("--teste-janela", action="store_true", help="(teste automático) abre a janela, confere a página e sai")
    args = ap.parse_args()
    E.porta, E.porta_gsi, E.gsi_token = args.porta, args.porta_gsi, args.token
    url = f"http://127.0.0.1:{args.porta}"

    # ja tem um CS2 Coach aberto? So abre o navegador nele (evita duas copias brigando pela porta)
    if ja_esta_aberto(args.porta):
        print("O CS2 Coach já está aberto: trazendo a janela dele para frente.")
        if not args.sem_navegador:
            import urllib.request
            with contextlib.suppress(Exception):
                urllib.request.urlopen(url + "/mostrar", timeout=3).read()
        return

    _instalar_diagnostico_de_queda()

    # quem ja tinha dados ou ajustes de uma versao anterior nao precisa do assistente de primeira vez
    if armazem.ajuste_get("configurado") is None and (armazem.ajuste_get("dpi") or armazem.listar_partidas(limite=1)):
        armazem.ajuste_set("configurado", "1")
    if armazem.ajuste_get("modos_contam") is None:
        armazem.ajuste_set("modos_contam", armazem.MODOS_CONTAM_PADRAO)
    threading.Thread(target=vigia_config, daemon=True).start()
    threading.Thread(target=vigia_demos, daemon=True).start()
    threading.Thread(target=vigia_atualizacao, daemon=True).start()
    if not args.sem_ao_vivo:
        iniciar_ao_vivo("127.0.0.1", args.porta_gsi, args.token)
        if E.gsi_erro:
            print("Aviso (ao vivo):", E.gsi_erro)
    try:
        import ao_vivo as _av
        servidor = _av.ThreadingHTTPServer(("127.0.0.1", args.porta), Handler)
    except OSError:
        print(f"A porta {args.porta} está ocupada por outro programa. Tente: --porta {args.porta + 1}")
        sys.exit(1)
    print(f"CS2 Coach rodando em {url}")
    print(f"Dados guardados em: {armazem.PASTA_DADOS}")
    print("Para encerrar: Ctrl+C (ou 'Sair' no ícone perto do relógio).")
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    janela = None
    icone = None
    try:
        if not args.sem_navegador and not args.sem_janela and (os.name == "nt" or args.teste_janela):
            propria = not args.janela_nativa and armazem.ajuste_get("janela_nativa") != "1"
            candidata = janela_mod.Janela(url, armazem.PASTA_DADOS, moldura_propria=propria)
            if candidata.disponivel():
                janela = candidata
                janela.oculta = bool(args.iniciar_na_bandeja) and not args.sem_bandeja
        if not args.sem_bandeja:
            icone = iniciar_bandeja(url, janela)
            if icone is not None:
                _console_windows(False)
        if janela is not None:
            E.mostrar_janela = janela.mostrar
            E.janela_obj = janela
            janela.saindo = icone is None      # sem icone na bandeja nao ha como reabrir: fechar encerra
            E.moldura = janela.moldura_propria
            janela.criar()
            try:
                janela.iniciar(_teste_janela(janela) if args.teste_janela else None)
                if not (janela.fechou_pelo_usuario or E.parar.is_set() or args.teste_janela):
                    # a janela sumiu sem ninguem pedir (o WebView2 caiu?): nao encerra o programa, abre no navegador
                    print("A janela do programa terminou sozinha; continuando no navegador.")
                    E.mostrar_janela = None
                    E.janela_obj = None
                    E.moldura = False
                    janela = None
                    E.mensagem = "A janela do programa fechou sozinha, então abri no navegador. Detalhes em Ajustes → Relatório de diagnóstico."
                    if not janela_mod.abrir_modo_app(url):
                        webbrowser.open(url)
            except Exception as exc:
                print("Não consegui abrir a janela própria:", exc)
                E.mostrar_janela = None
                E.janela_obj = None
                E.moldura = False
                janela = None
                if not (janela_mod.abrir_modo_app(url)):
                    webbrowser.open(url)
        elif not args.sem_navegador:
            if not janela_mod.abrir_modo_app(url):
                threading.Timer(0.8, lambda: webbrowser.open(url)).start()
        if janela is None:
            # modo navegador (ou janela indisponivel): espera 'Sair' no icone ou Ctrl+C
            while not E.parar.wait(3600):
                pass
    except KeyboardInterrupt:
        print("\nEncerrando...")
    finally:
        if icone is not None:
            with contextlib.suppress(Exception):
                icone.stop()
        if E.coach is not None:
            with contextlib.suppress(Exception):
                with E.coach.lock:
                    E.coach._fechar_rajada()
                    E.coach._encerrar_partida()
        servidor.shutdown()
        servidor.server_close()
        _marcar_saida_limpa()


def _teste_janela(janela):
    """Teste automatico (CI): confere que a janela carregou o Hub e grava o resultado num arquivo."""
    def rodar():
        resultado = "FALHOU: tempo esgotado"
        for _ in range(60):
            time.sleep(1)
            try:
                titulo = janela.janela.evaluate_js("document.title")
                if titulo and "CS2 Coach" in str(titulo):
                    resultado = f"OK: janela abriu o Hub ({titulo})"
                    break
            except Exception as exc:
                resultado = f"FALHOU: {exc}"
        if resultado.startswith("OK"):
            extra = []
            with contextlib.suppress(Exception):
                time.sleep(2)
                extra.append("moldura propria=" + str(janela.moldura_propria))
                extra.append("api=" + str(janela.janela.evaluate_js("typeof (window.pywebview && window.pywebview.api && window.pywebview.api.alternar)")))
                extra.append("barra=" + str(janela.janela.evaluate_js("!!document.getElementById('tb')")))
                import urllib.parse
                import urllib.request

                def http(acao):
                    d = urllib.parse.urlencode({"t": E.token}).encode()
                    rq = urllib.request.Request(f"http://127.0.0.1:{E.porta}/janela/{acao}", data=d,
                                                headers={"Origin": f"http://127.0.0.1:{E.porta}"})
                    return urllib.request.urlopen(rq, timeout=5).status
                extra.append("http alternar=" + str(http("alternar")))
                time.sleep(1)
                extra.append("maximizada=" + str(janela.maximizada))
                http("alternar")
                time.sleep(1)
                extra.append("restaurada=" + str(not janela.maximizada))
                http("minimizar")
                time.sleep(1)
                extra.append("minimizada=" + str(bool(__import__("ctypes").windll.user32.IsIconic(janela._hwnd()))))
                janela.mostrar()
                time.sleep(1)
                janela.alternar_tela_cheia()
                time.sleep(1)
                h, w = janela._hwnd(), janela._w()
                extra.append(f"tela cheia={janela.tela_cheia_ativa} ret={w.retangulo(h)} monitor={w.monitor_da_janela(h)[0]}")
                janela.alternar_tela_cheia()
                time.sleep(1)
                extra.append("tela cheia saiu=" + str(not janela.tela_cheia_ativa))
                # arrastar de verdade: simula o mouse apertado na faixa do topo e puxa 200x100 px
                import ctypes
                u = ctypes.windll.user32
                x0, y0, w0, h0 = w.retangulo(h)
                u.SetCursorPos(x0 + w0 // 2, y0 + 15)
                time.sleep(0.3)
                u.mouse_event(0x0002, 0, 0, 0, 0)
                th = threading.Thread(target=janela.arrastar, daemon=True)
                th.start()
                for i in range(1, 21):
                    u.SetCursorPos(x0 + w0 // 2 + i * 10, y0 + 15 + i * 5)
                    time.sleep(0.03)
                u.mouse_event(0x0004, 0, 0, 0, 0)
                th.join(3)
                x1, y1, _, _ = w.retangulo(h)
                extra.append(f"arraste dx={x1 - x0} dy={y1 - y0}")
                from PIL import ImageGrab
                img = ImageGrab.grab()
                img.save(str(armazem.PASTA_DADOS / "janela_teste.png"))
                px = lambda x, y: img.getpixel((max(0, x), max(0, y)))
                extra.append(f"cantos(fora={px(x1 - 4, y1 - 4)} 1px={px(x1 + 1, y1 + 1)} 4px={px(x1 + 4, y1 + 4)} 12px={px(x1 + 12, y1 + 12)})")
            resultado += " | " + "; ".join(extra)
        with contextlib.suppress(Exception):
            (armazem.PASTA_DADOS / "janela_teste.txt").write_text(resultado, encoding="utf-8")
        janela.sair()
        E.parar.set()
    return rodar


if __name__ == "__main__":
    main()
