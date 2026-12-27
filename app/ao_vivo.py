#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
CS2 Coach - painel ao vivo (Game State Integration)

O CS2 tem um recurso oficial chamado Game State Integration (GSI): o proprio
jogo envia, a cada instante, vida, municao, kills, flash, dinheiro etc. para um
programa local. Isso NAO le a memoria do jogo e NAO afeta o VAC.

Este programa recebe esses dados e mostra, numa pagina do navegador, avisos
em tempo real e um resumo da sessao:
  - rajadas longas de rifle/SMG
  - mortes sem ter chegado a atirar (susto / falta de informacao)
  - mortes cego por flash e mortes muito cedo no round
  - sequencia de mortes (tilt) e rounds solidos

Uso:
  1) python ao_vivo.py --instalar      (cria o arquivo de configuracao do jogo)
  2) python ao_vivo.py                 (deixa rodando; abra http://127.0.0.1:3000)
  3) abra o CS2 e jogue (reinicie o jogo se ele ja estava aberto)

O painel detecta sozinho o modo (Competitivo/Premier, Wingman, Casual, Demolicao,
Mata-mata, Corrida Armamentista, Zona de Perigo e mapas de treino da oficina) e
adapta os cartoes, tabelas e dicas. Se a deteccao errar, escolha o modo no seletor
da pagina.

Limites do GSI: durante a partida ele nao informa a posicao dos inimigos nem a
sua mira. Para analise de movimento/mira/distancia use o analisar_demo.py
depois da partida.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import threading
import time
from collections import deque
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer as _ServidorPadrao
from socketserver import TCPServer as _TCPServer
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import caminhos  # noqa: E402
import economia_util as eu_  # noqa: E402
import posicao_vivo as pv_  # noqa: E402

PASTA_SESSOES = caminhos.pasta_dados() / "sessoes"

CLASSES = {
    "rifle": {"ak47", "m4a1", "m4a1_silencer", "galilar", "famas", "aug", "sg556"},
    "awp": {"awp"},
    "sniper": {"ssg08", "scar20", "g3sg1"},
    "escopeta": {"nova", "xm1014", "mag7", "sawedoff"},
    "smg": {"mac10", "mp9", "mp7", "mp5sd", "ump45", "p90", "bizon"},
    "pistola": {"glock", "hkp2000", "usp_silencer", "p250", "fiveseven", "tec9",
                "cz75a", "deagle", "elite", "revolver"},
    "metralhadora": {"m249", "negev"},
}
ARMA_PARA_CLASSE = {a: c for c, armas in CLASSES.items() for a in armas}
AUTOMATICAS = {"rifle", "smg", "metralhadora"}
GAP_RAJADA_S = 0.35          # pausa que encerra uma rajada
JANELA_SEM_ATIRAR_S = 4.0    # janela para "morreu sem atirar" (tiro, dano ou kill nos ultimos segundos)
JANELA_KILL_TARDIA_S = 3.0   # kill vista nos primeiros segundos de um round novo pertence ao round anterior
GRACA_FIM_ROUND_S = 40.0     # apos o fim do round, espera ate isto por kills/mortes atrasados antes de fechar o resumo
MORTE_CEDO_S = 20.0          # morte nos primeiros segundos do round
COOLDOWN_ALERTA_S = 20.0


def norm_arma(nome) -> str:
    return str(nome or "").lower().replace("weapon_", "").strip()


def categoria_rajada(n: int) -> str:
    if n <= 1:
        return "tap"
    if n <= 3:
        return "curta"
    if n <= 6:
        return "media"
    return "longa"


# --------------------------------------------------------------------------
# Modos de jogo (detectados sozinhos a partir dos dados do jogo)
# --------------------------------------------------------------------------
# id: (nome exibido, layout)   layout: "rounds" | "vidas" | "treino"
MODOS = {
    "competitivo": ("Competitivo / Premier", "rounds"),
    "wingman": ("Braço Direito (Wingman 2v2)", "rounds"),
    "casual": ("Casual", "rounds"),
    "demolicao": ("Demolição", "rounds"),
    "dm": ("Mata-mata (DM)", "vidas"),
    "arms": ("Corrida Armamentista", "vidas"),
    "perigo": ("Zona de Perigo", "vidas"),
    "treino": ("Treino / mapa da oficina", "treino"),
}
MODO_POR_GSI = {
    "competitive": "competitivo", "scrimcomp5v5": "competitivo", "scrimcomp2v2": "wingman",
    "casual": "casual", "deathmatch": "dm", "gungameprogressive": "arms",
    "gungametrbomb": "demolicao", "survival": "perigo",
    "training": "treino", "cooperative": "treino", "coopmission": "treino",
}
PALAVRAS_TREINO = ("aim", "recoil", "training", "treino", "yprac", "prefire", "crashz",
                   "1v1", "kz_", "surf_", "bhop", "botz", "flick", "tracking", "spray")
MORTE_CEDO_VIDA_S = 8.0      # DM/Arms Race: morte logo depois de nascer


def _n(v):
    """Numero vindo do jogo (ou None se vier vazio/estranho): protege o painel de pacotes fora do padrao."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return v
    try:
        return float(v) if "." in str(v) else int(v)
    except (TypeError, ValueError):
        return None


def nome_do_mapa(nome):
    """'workshop/123456/aim_botz' -> 'aim_botz' (igual ao nome que a demo traz)."""
    if not nome:
        return nome
    return str(nome).replace("\\", "/").split("/")[-1]


def detectar_modo(mapa: dict, rnd: dict) -> str:
    gm = str(mapa.get("mode") or "").lower()
    nome = str(mapa.get("name") or "").lower()
    ultimo = nome.split("/")[-1]
    oficina = "workshop" in nome or any(p in ultimo for p in PALAVRAS_TREINO)
    if gm in ("competitive", "scrimcomp5v5", "scrimcomp2v2") and "workshop" not in nome:
        return MODO_POR_GSI[gm]
    if oficina:
        return "treino"
    if gm in MODO_POR_GSI:
        return MODO_POR_GSI[gm]
    if rnd.get("phase") and mapa.get("round") is not None:
        return "casual"
    return "treino"


# --------------------------------------------------------------------------
# Estado e logica do coach
# --------------------------------------------------------------------------
class Coach:
    def __init__(self, token: str):
        self.token = token
        self.lock = threading.RLock()
        self.alertas = deque(maxlen=60)
        self._ultimo_alerta = {}
        self.sessao_inicio = datetime.now()
        self.pacotes = 0
        self.recusados = 0
        self.ultimo_raw = None
        self.iniciado_em = time.time()
        self.modo_forcado = None
        self.modo_det = None
        self._cand_modo = None        # (modo candidato, quantos pacotes seguidos)
        self._sem_mapa_t0 = None      # desde quando os pacotes chegam sem bloco "map" (menu, saiu da partida)
        # pausa: valem para a sessao inteira (nao zeram a cada partida)
        self._t_ritmo_ini = None      # inicio do periodo de jogo continuo
        self._t_ritmo_ult = None      # ultimo pacote com mapa
        self._nivel_pausa = 0
        self.derrotas_seguidas = 0
        self.resultados_sessao = []   # "V" / "D" / "E" das partidas de rounds desta sessao
        self.meu_time = None
        self.porta_hub = 3100           # porta do Hub (o painel busca a imagem do mapa la)
        self.historico_posicao = None   # o Hub define: funcao(mapa) -> {'bounds': (...), 'perfil': {...}} ou None
        self._perfil = None
        self._perfil_mapa = None
        self._perfil_t = 0.0
        self._perfil_busca = False
        self._placar_num = None       # (placar CT, placar T) do ultimo pacote
        self._zerar_partida()

    @property
    def modo(self) -> str:
        return self.modo_forcado or self.modo_det or "casual"

    @property
    def layout(self) -> str:
        return MODOS[self.modo][1]

    # ---- estado ----------------------------------------------------------
    def _zerar_partida(self):
        self._perfil_mapa = None   # recarrega o historico a cada partida (as analises novas entram)
        self.zona_atual = None
        self.pos_mortes = {}       # zona -> mortes nesta partida
        self.pos_kills = {}
        self.eco_rounds = []       # compra de cada round (dinheiro/equipamento) para a analise ao vivo
        self._eco = None           # ultimo estado de dinheiro/equipamento lido
        self._eco_live = None      # estado no fim da compra (inicio do round)
        self._eco_saldo0 = None
        self._eco_freeze_ini = None
        self._win_team = None
        self._seguidas = 0         # derrotas seguidas do seu time (GSI)
        self._resultado_contado = False
        self._inicio_marcado = False   # sessao_inicio so vale a partir do 1o pacote com mapa da partida
        self.mapa = None
        self.fase_mapa = None
        self.fase_round = None
        self.round_num = None
        self.placar = None
        self.nome = None
        self.steamid = None
        self.ultimo_pacote = None
        self.kills = 0
        self.mortes = 0
        self.assistencias = 0
        self.hs_kills = 0
        self.rajadas_cont = {}   # classe -> {tap, curta, media, longa, tiros}
        self.por_arma = {}       # arma -> {tiros, kills}
        self.foco = ""                      # texto do foco do dia (o Hub preenche: meta pessoal ou ponto mais fraco)
        self.ao_iniciar = getattr(self, "ao_iniciar", None)   # funcao chamada no inicio de cada partida/sessao
        self.rounds = []         # resumo por round (modos com rounds)
        self.vidas = []          # resumo por vida (DM / Arms Race)
        self.minutos = {}        # minuto -> {kills, tiros, longas} (DM / treino)
        self.t_jogo0 = None
        self.tiros_total = 0
        self.n_vida = 0
        self.mortes_seguidas = 0
        self.mortes_sem_atirar = 0
        self.mortes_cego = 0
        self.mortes_cedo = 0
        self.eventos = []
        self._zerar_round()
        self._ultima_arma = None
        self._ultima_municao = None
        self._vida_ant = None
        self._flash_ant = 0
        self._kills_ant = None
        self._deaths_ant = None   # ultimo total de mortes visto em pacote proprio
        self._d_pend = 0          # mortes que o placar mostrou e a vida zerada ainda nao confirmou
        self._d_adiant = 0        # mortes vistas pela vida/observador antes de o placar subir
        self._seg_aberto = False  # ha um round em andamento (ou esperando eventos atrasados)
        self._t_over = None
        self._base_k = None       # total de kills no inicio do round
        self._salvo = False
        self._tiros_recentes = deque(maxlen=200)  # (t_monotonico, n)
        self._rajada = None

    def _zerar_round(self):
        """Zera os contadores do segmento atual (round ou vida)."""
        self.r_kills = 0
        self.r_tiros = 0
        self.r_rajadas_longas = 0
        self.r_rajadas = 0
        self.r_morreu = False
        self.r_dano = None
        self.t_vida = None
        self._hs_round_ant = 0
        self._morte_origem = None
        self.r_kills_det = []     # {arma, hs, t, pos}: cada kill do round
        self.r_dano_ev = []       # {t, dano, arma}: cada aumento de dano causado
        self.r_dano_ant = 0
        self.r_pos_morte = None
        self.r_morreu_em = None
        self._zonas_avisadas = set()
        self._t_acao = None       # ultimo tiro / dano / kill
        self._sem_atirar_pend = False
        self._t_ult_proprio = None
        self._t_abertura = None
        self._pos = None

    def definir_modo(self, novo: str) -> bool:
        with self.lock:
            if novo == "auto":
                alvo = None
            elif novo in MODOS:
                alvo = novo
            else:
                return False
            if alvo != self.modo_forcado:
                self._fechar_rajada()
                self._encerrar_partida()
                self.modo_forcado = alvo
                self.alertas.clear()
                ultimo, mapa, nome = self.ultimo_pacote, self.mapa, self.nome
                self._zerar_partida()
                self.ultimo_pacote, self.mapa, self.nome = ultimo, mapa, nome  # segue conectado
            return True

    # ---- alertas ---------------------------------------------------------
    def alerta(self, tipo, texto, sev="info", cooldown=COOLDOWN_ALERTA_S):
        agora = time.monotonic()
        if cooldown and agora - self._ultimo_alerta.get(tipo, -1e9) < cooldown:
            return
        self._ultimo_alerta[tipo] = agora
        self.alertas.appendleft({"hora": datetime.now().strftime("%H:%M:%S"), "sev": sev, "texto": texto, "tipo": tipo,
                                 "round": self.round_num if self.layout == "rounds" else None})
        self._log("alerta", {"tipo": tipo, "texto": texto, "sev": sev})

    SESSAO_AVISOS = ("pausa", "derrotas")     # valem para a sessao inteira, nao so para uma partida

    def _limpar_avisos_da_partida(self):
        """Partida nova: some com os avisos da anterior (mantem so os de descanso, que contam a sessao toda)."""
        manter = [a for a in self.alertas if a.get("tipo") in self.SESSAO_AVISOS]
        self.alertas.clear()
        self.alertas.extend(manter)
        self._ultimo_alerta = {k: v for k, v in self._ultimo_alerta.items() if k in self.SESSAO_AVISOS}

    def _log(self, tipo, dados):
        self.eventos.append({"t": datetime.now().isoformat(timespec="seconds"), "tipo": tipo,
                             "round": self.round_num, "modo": self.modo, **dados})

    def _bucket(self):
        agora = time.monotonic()
        if self.t_jogo0 is None:
            self.t_jogo0 = agora
        i = int((agora - self.t_jogo0) // 60)
        return self.minutos.setdefault(i, {"kills": 0, "tiros": 0, "longas": 0})

    # ---- rajadas ---------------------------------------------------------
    def _registrar_tiros(self, arma, n, agora):
        classe = ARMA_PARA_CLASSE.get(arma)
        if classe is None:
            return
        self._tiros_recentes.append((agora, n))
        self.r_tiros += n
        self.tiros_total += n
        self._bucket()["tiros"] += n
        self.por_arma.setdefault(arma, {"tiros": 0, "kills": 0})["tiros"] += n
        gap = GAP_RAJADA_S if classe in AUTOMATICAS else 0.0
        b = self._rajada
        if b and b["arma"] == arma and agora - b["t_ult"] <= gap:
            b["n"] += n
            b["t_ult"] = agora
        else:
            self._fechar_rajada()
            self._rajada = {"arma": arma, "classe": classe, "n": n, "t_ult": agora}

    def _fechar_rajada(self):
        b = self._rajada
        if not b:
            return
        self._rajada = None
        classe, n = b["classe"], b["n"]
        c = self.rajadas_cont.setdefault(
            classe, {"tap": 0, "curta": 0, "media": 0, "longa": 0, "tiros": 0, "tiros_longos": 0})
        c[categoria_rajada(n)] += 1
        c["tiros"] += n
        if n >= 7:
            c["tiros_longos"] += n
        self.r_rajadas += 1
        if classe in AUTOMATICAS and n >= 7:
            self.r_rajadas_longas += 1
            self._bucket()["longas"] += 1
            if self.layout != "treino":  # no treino o spray costuma ser proposital
                self.alerta("spray", f"Rajada de {n} balas ({b['arma']}). Em média/longa distância prefira bursts de 2-3 balas.",
                            "aviso")

    def fechar_rajadas_inativas(self):
        with self.lock:
            b = self._rajada
            if b and time.monotonic() - b["t_ult"] > GAP_RAJADA_S + 0.05:
                self._fechar_rajada()

    def registrar_pacote(self, p: dict):
        with self.lock:
            self.pacotes += 1
            self.ultimo_raw = p
            if self.pacotes == 1:
                print("✔ Primeiro pacote do jogo recebido! A integração está funcionando.")
                self._avisar_inicio()

    def _atualizar_modo(self, mapa, rnd):
        """Detecta o modo sem ficar trocando: pacote sem dados do mapa nao muda nada, e o modo so muda depois de
        pacotes seguidos que concordam (2 quando o jogo diz o modo, 6 quando e so palpite)."""
        if not mapa.get("name") and not mapa.get("mode"):
            return
        cand = detectar_modo(mapa, rnd)
        gm = str(mapa.get("mode") or "").lower()
        explicito = gm in MODO_POR_GSI
        if self.modo_det is None:
            self.modo_det, self._cand_modo = cand, None
            return
        if cand == self.modo_det:
            self._cand_modo = None
            return
        n = (self._cand_modo[1] + 1) if self._cand_modo and self._cand_modo[0] == cand else 1
        self._cand_modo = (cand, n)
        if n >= (2 if explicito else 6):
            self._fechar_rajada()
            self._encerrar_partida()
            self._zerar_partida()
            self.modo_det, self._cand_modo = cand, None
            self._avisar_inicio()

    def _avisar_inicio(self):
        """Avisa quem usa o Coach (o Hub) que comecou uma sessao/partida: ele le a configuracao do jogo de novo."""
        f = getattr(self, "ao_iniciar", None)
        if f:
            threading.Thread(target=f, daemon=True).start()

    def _em_jogo(self, fase_round) -> bool:
        if self.fase_mapa == "gameover":
            return False
        lay = self.layout
        if lay == "rounds":
            return self.fase_mapa == "live" and fase_round == "live"
        if lay == "vidas":
            return self.fase_mapa != "warmup"
        return True

    # ---- processamento de um pacote GSI -------------------------------
    def processar(self, p: dict):
        with self.lock:
            agora = time.monotonic()
            prov = p.get("provider", {}) or {}
            mapa = p.get("map", {}) or {}
            rnd = p.get("round", {}) or {}
            jog = p.get("player", {}) or {}
            self._ritmo(agora, bool(mapa))

            # saiu da partida (menu): sem bloco "map" por 30 s fecha e salva a sessao em vez de esperar o proximo mapa
            if not mapa.get("name"):
                if self._sem_mapa_t0 is None:
                    self._sem_mapa_t0 = agora
                if self.mapa and agora - self._sem_mapa_t0 >= 30:
                    self._fechar_rajada()
                    self._encerrar_partida()
                    self._zerar_partida()
                    self.modo_det, self._cand_modo = None, None
                    self.ultimo_pacote = time.time()
                    return
            else:
                self._sem_mapa_t0 = None
            nome_mapa = nome_do_mapa(mapa.get("name"))
            num_round = _n(mapa.get("round"))
            fase_nova = mapa.get("phase")
            mapa_novo = bool(self.mapa and nome_mapa and nome_mapa != self.mapa)
            # nova partida: mapa mudou, (modos com round) round voltou para tras ou a partida acabou e outra comecou
            reinicio = (self.fase_mapa == "gameover" and fase_nova not in (None, "gameover"))
            if mapa_novo or reinicio or (
                    self.layout == "rounds" and self.round_num is not None and num_round is not None
                    and num_round < self.round_num):
                self._fechar_rajada()
                self._encerrar_partida()
                self._zerar_partida()
                self.modo_det, self._cand_modo = None, None
                self._avisar_inicio()
            self._atualizar_modo(mapa, rnd)
            lay = self.layout
            if nome_mapa and not self._inicio_marcado:
                self._inicio_marcado = True
                self.sessao_inicio = datetime.now()   # cada partida tem o seu inicio (e o seu arquivo)
                self._limpar_avisos_da_partida()

            self.ultimo_pacote = time.time()
            self.mapa = nome_mapa or self.mapa
            self.fase_mapa = mapa.get("phase", self.fase_mapa)
            if lay == "rounds" and mapa:
                self.placar = (f"CT {mapa.get('team_ct', {}).get('score', 0)} x "
                               f"{mapa.get('team_t', {}).get('score', 0)} T")

            meu = prov.get("steamid")
            proprio = not (jog.get("steamid") and meu and jog.get("steamid") != meu)
            if proprio and jog.get("team") in ("CT", "T"):
                self.meu_time = jog.get("team")
            if mapa.get("team_ct") is not None and mapa.get("team_t") is not None:
                self._placar_num = (int(_n(mapa["team_ct"].get("score")) or 0), int(_n(mapa["team_t"].get("score")) or 0))
            nova_fase = rnd.get("phase", self.fase_round)
            if rnd.get("win_team") in ("CT", "T"):
                self._win_team = rnd["win_team"]
            meu_bloco = mapa.get("team_ct" if self.meu_time == "CT" else "team_t") if self.meu_time else None
            if isinstance(meu_bloco, dict) and _n(meu_bloco.get("consecutive_round_losses")) is not None:
                self._seguidas = int(_n(meu_bloco["consecutive_round_losses"]))

            # 1) fases e rounds: o bloco "round" vale mesmo quando o jogo mostra outro jogador (voce morto, observando)
            if lay == "rounds":
                self._fase_round(nova_fase, num_round, agora)
            else:
                self.fase_round = nova_fase

            if not proprio:
                # o jogo passou a mostrar outro jogador. So conta como morte se o round estava rolando
                # (nao no congelamento nem depois do fim) e voce estava vivo no ultimo pacote seu.
                no_ar = self.fase_round == "live" and (self.fase_mapa == "live" or lay != "rounds")
                if lay != "treino" and no_ar and self._vida_ant and self._vida_ant > 0:
                    self._vida_ant = 0
                    self._morte(agora, origem="observador")
                self._checar_fim()
                return
            if jog.get("name"):
                self.nome = jog["name"]
            self.steamid = meu or self.steamid

            estado = jog.get("state", {}) or {}
            ms = jog.get("match_stats", {}) or {}
            vida = _n(estado.get("health"))
            ativo = self._em_jogo(self.fase_round)
            vivo = vida is None or vida > 0
            if ativo and vivo and self.t_jogo0 is None:
                self.t_jogo0 = agora
            if (lay == "vidas" and ativo and vida is not None and vida > 0
                    and (self._vida_ant is None or self._vida_ant == 0)):
                self._iniciar_vida(agora)   # renasceu: zera os contadores antes de ler a arma

            # --- arma ativa e tiros (variacao da municao no pente) -----------
            ativa, municao = None, None
            for w in (jog.get("weapons", {}) or {}).values():
                if w.get("state") == "active":
                    ativa = norm_arma(w.get("name"))
                    municao = _n(w.get("ammo_clip"))
                    break
            if lay == "rounds":
                try:
                    e_ = eu_.ler_estado_gsi(jog)
                except Exception:
                    e_ = None
                if e_ and vivo:
                    self._eco = e_
                    if self.fase_round == "freezetime" and self._eco_freeze_ini is None:
                        self._eco_freeze_ini = e_["saldo"]
            fim_aberto = lay == "rounds" and self._seg_aberto and self.fase_round in ("live", "over")
            self._t_ult_proprio = agora
            posic = jog.get("position")
            if isinstance(posic, str):
                try:
                    self._pos = [round(float(v), 1) for v in posic.replace(" ", "").split(",")[:3]]
                except ValueError:
                    pass
            if lay == "rounds":
                self._carregar_perfil()
                if ativo and vivo and self._perfil:
                    self._posicao_viva(agora)
            if (ativo or fim_aberto) and ativa is not None and municao is not None and (vivo or ativo or fim_aberto):
                if self._ultima_arma == ativa and self._ultima_municao is not None:
                    delta = self._ultima_municao - municao
                    if 0 < delta <= 12:
                        self._registrar_tiros(ativa, delta, agora)
                        self._t_acao = agora
            if ativa is not None:
                if ativa != self._ultima_arma:
                    self._fechar_rajada()
                self._ultima_arma, self._ultima_municao = ativa, municao

            # --- kills: o placar da partida e a fonte da verdade -------------------
            # Kills que chegam atrasados (no pacote do fim do round) continuam valendo para o round
            # que acabou, porque o resumo so fecha depois da carencia (ver _fase_round/_tick).
            k = _n(ms.get("kills"))
            if k is not None:
                if self._kills_ant is not None and k > self._kills_ant:
                    novas = k - self._kills_ant
                    arma_k = ativa or self._ultima_arma
                    hs_round = _n(estado.get("round_killhs")) or 0
                    hs_novos = max(0, hs_round - self._hs_round_ant)
                    tardia = lay == "rounds" and (not self._seg_aberto or (
                        self._t_abertura is not None and agora - self._t_abertura < JANELA_KILL_TARDIA_S))
                    if tardia and self.rounds:
                        # kill que o jogo so informou depois: pertence ao round que acabou
                        ult = self.rounds[-1]
                        ult["kills"] += novas
                        ult.setdefault("kills_det", []).append(
                            {"arma": arma_k, "hs": hs_novos > 0, "t": None, "pos": None})
                        self._log("kill", {"arma": arma_k, "tardia": True})
                    else:
                        self.r_kills += novas
                        self._t_acao = agora
                        t_r = round(agora - self._t_abertura, 1) if self._t_abertura else None
                        for i in range(novas):
                            self.r_kills_det.append({"arma": arma_k, "hs": i < hs_novos, "t": t_r,
                                                     "pos": list(self._pos) if self._pos else None})
                        self._log("kill", {"arma": arma_k})
                        if lay == "rounds":
                            self._contar_zona(self.pos_kills)
                    self._bucket()["kills"] += novas
                    if arma_k:
                        self.por_arma.setdefault(arma_k, {"tiros": 0, "kills": 0})["kills"] += novas
                    self.hs_kills += hs_novos
                self._kills_ant = k
                self.kills = k
                if self._seg_aberto and self._base_k is None:
                    self._base_k = k
            self._hs_round_ant = _n(estado.get("round_killhs")) or 0

            # --- mortes: o placar confirma, a vida zerada mede o instante --------------
            d = _n(ms.get("deaths"))
            if d is not None:
                if self._deaths_ant is not None and d > self._deaths_ant:
                    novas_m = d - self._deaths_ant
                    usadas = min(novas_m, self._d_adiant)
                    self._d_adiant -= usadas
                    self._d_pend += novas_m - usadas
                self._deaths_ant = d
                self.mortes = d
            self.assistencias = _n(ms.get("assists")) if _n(ms.get("assists")) is not None else self.assistencias
            if "round_totaldmg" in estado:
                dn = estado.get("round_totaldmg") or 0
                if self._seg_aberto and dn > self.r_dano_ant:
                    self._t_acao = agora
                    self.r_dano_ev.append({"t": round(agora - self._t_abertura, 1) if self._t_abertura else None,
                                           "dano": dn - self.r_dano_ant, "arma": ativa or self._ultima_arma})
                self.r_dano_ant = dn if self._seg_aberto or dn < self.r_dano_ant else self.r_dano_ant
                self.r_dano = max(self.r_dano or 0, dn) if self._seg_aberto else self.r_dano

            flash = _n(estado.get("flashed")) or 0
            if vida is not None:
                # mortes no fim do round (fase "over") tambem contam, desde que o round ainda esteja aberto
                pode = ativo or (lay == "rounds" and self._seg_aberto and self.fase_round in ("live", "over"))
                if pode and self._vida_ant is not None and self._vida_ant > 0 and vida == 0:
                    self._morte(agora)
                self._vida_ant = vida
                self._flash_ant = flash if vida > 0 else self._flash_ant

            # pacote seu depois do fim do round, ja no congelamento: placar e vida estao atualizados, pode fechar
            if lay == "rounds" and self._seg_aberto and self.fase_round == "freezetime":
                self._finalizar_round()
            self._checar_fim()

    def _checar_fim(self):
        if self.fase_mapa == "gameover":
            self._fechar_rajada()
            self._registrar_resultado()
            self._encerrar_partida()

    # ---- aviso de pausa ---------------------------------------------------
    PAUSA_MIN = (90, 150, 210)          # minutos de jogo continuo que disparam o 1o, 2o e 3o aviso
    PAUSA_QUEBRA_S = 20 * 60            # sem pacotes de partida por 20 min = voce ja descansou
    DERROTAS_AVISO = 3

    def _ritmo(self, agora, em_mapa):
        """Avisa quando a sessao esta muito longa. Pausa de 20+ minutos sem jogar zera a contagem."""
        if not em_mapa:
            return
        if self._t_ritmo_ult is None or agora - self._t_ritmo_ult > self.PAUSA_QUEBRA_S:
            self._t_ritmo_ini = agora
            self._nivel_pausa = 0
        self._t_ritmo_ult = agora
        mins = (agora - self._t_ritmo_ini) / 60.0
        if self._nivel_pausa < len(self.PAUSA_MIN) and mins >= self.PAUSA_MIN[self._nivel_pausa]:
            self._nivel_pausa += 1
            h, m = divmod(int(mins), 60)
            self.alerta("pausa", f"Você está jogando há {h}h{m:02d} sem parar. Levante, beba água e descanse 10 a 15 minutos: "
                                 "depois de muito tempo a mira e as decisões pioram.",
                        "aviso" if self._nivel_pausa == 1 else "ruim", 0)

    def minutos_sessao(self):
        if self._t_ritmo_ini is None or self._t_ritmo_ult is None:
            return 0
        return max(0.0, (self._t_ritmo_ult - self._t_ritmo_ini) / 60.0)

    def _registrar_resultado(self):
        """No fim de uma partida de rounds, conta vitoria/derrota. Varias derrotas seguidas viram aviso de pausa."""
        if self._resultado_contado or self.layout != "rounds" or self.modo not in ("competitivo", "wingman"):
            return
        if self.meu_time not in ("CT", "T") or not self._placar_num:
            return
        self._resultado_contado = True
        ct, t = self._placar_num
        meu, deles = (ct, t) if self.meu_time == "CT" else (t, ct)
        r = "V" if meu > deles else "D" if meu < deles else "E"
        self.resultados_sessao.append(r)
        if r == "D":
            self.derrotas_seguidas += 1
        elif r == "V":
            self.derrotas_seguidas = 0
        self._log("resultado", {"resultado": r, "placar": f"{meu} x {deles}"})
        if self.derrotas_seguidas >= self.DERROTAS_AVISO:
            self.alerta("derrotas", f"{self.derrotas_seguidas} derrotas seguidas. Faça uma pausa de 10 a 15 minutos antes da próxima: "
                                    "jogar irritado só afunda o rating.",
                        "aviso" if self.derrotas_seguidas == self.DERROTAS_AVISO else "ruim", 0)

    # ---- ciclo do round -------------------------------------------------
    def _fase_round(self, nova_fase, num_round, agora):
        """Abre o round quando comecar a valer ("live") e so fecha depois que kills/mortes finais chegaram."""
        antes = self.fase_round
        if nova_fase == "freezetime" and antes != "freezetime":
            self._eco_freeze_ini = None
        if nova_fase == "over" and antes != "over":
            self._fechar_rajada()
            self._t_over = agora
        if nova_fase == "live" and (antes != "live" or not self._seg_aberto) and self.fase_mapa != "gameover":
            self._finalizar_round()
            self._abrir_round(num_round, agora, entrou_no_meio=antes not in ("freezetime", "over"))
        self.fase_round = nova_fase
        self._tick(agora)

    def _abrir_round(self, num_round, agora, entrou_no_meio):
        self._zerar_round()
        if num_round is not None:
            self.round_num = num_round
        self._seg_aberto = True
        self._t_over = None
        self.t_vida = None if entrou_no_meio else agora    # sem inicio conhecido: nao julga "morte cedo"
        self._base_k = self._kills_ant
        self._t_abertura = agora
        self._win_team = None
        self._eco_live = dict(self._eco) if (self._eco and not entrou_no_meio) else None
        self._eco_saldo0 = self._eco_freeze_ini if not entrou_no_meio else None
        if self._eco_live:
            self._avisar_compra()
        self._d_pend = 0
        self._d_adiant = 0
        self._tiros_recentes.clear()
        self._rajada = None
        self._ultima_arma, self._ultima_municao = None, None
        self._vida_ant = None

    def _tick(self, agora):
        """Fecha o round se a carencia depois do fim terminou (chamado a cada pacote e a cada consulta do painel)."""
        if (self._seg_aberto and self.fase_round == "over" and self._t_over is not None
                and agora - self._t_over >= GRACA_FIM_ROUND_S):
            self._finalizar_round()

    # ---- eventos de alto nivel -------------------------------------------
    def _iniciar_vida(self, agora):
        self._zerar_round()
        self.t_vida = agora
        self.n_vida += 1
        self._tiros_recentes.clear()
        self._rajada = None
        self._ultima_arma, self._ultima_municao = None, None

    def _morte(self, agora, origem="vida", tardia=False):
        if self.layout == "treino":
            return
        self.r_morreu = True
        self._morte_origem = origem
        if not tardia:
            if self._d_pend > 0:
                self._d_pend -= 1        # o placar ja tinha mostrado esta morte
            else:
                self._d_adiant += 1      # o placar ainda vai mostrar
        if tardia:
            self._log("morte", {"tardia": True})
            if self.layout != "rounds":
                self._finalizar_vida(None)
            return
        ref = agora if origem == "vida" else (self._t_ult_proprio or agora)
        tiros = sum(n for t, n in self._tiros_recentes if ref - t <= JANELA_SEM_ATIRAR_S)
        if self._t_acao is not None and ref - self._t_acao <= JANELA_SEM_ATIRAR_S:
            tiros = max(tiros, 1)       # atirou, causou dano ou matou ha pouco
        self.r_pos_morte = list(self._pos) if self._pos else None
        if self.layout == "rounds":
            zm = self._contar_zona(self.pos_mortes)
            if zm and self.pos_mortes[zm] >= 2:
                self.alerta("zona_morte", f"Segunda morte na zona {zm} nesta partida. Os inimigos já sabem que você passa ali: "
                            "mude o ângulo, o horário da entrada ou jogue com um aliado perto.", "ruim", 0)
        self._fechar_rajada()
        desde = (agora - self.t_vida) if self.t_vida else None
        self.r_morreu_em = round(desde, 1) if desde is not None else None
        rounds = self.layout == "rounds"
        limite = MORTE_CEDO_S if rounds else MORTE_CEDO_VIDA_S
        self._log("morte", {"tiros_antes": tiros, "flash": self._flash_ant,
                            "desde_inicio_s": round(desde, 1) if desde is not None else None})
        if tiros == 0:
            if rounds:
                self._sem_atirar_pend = True   # confirma no fim do round, quando kills/dano ja chegaram
            else:
                self.mortes_sem_atirar += 1
                self.alerta("sem_atirar", "Você morreu sem atirar. Olhe para onde o inimigo pode vir e mantenha a mira na altura da cabeça.",
                            "ruim", 0)
        if self._flash_ant and self._flash_ant > 50:
            self.mortes_cego += 1
            self.alerta("cego", "Morte enquanto cego por flash: vire de costas ou saia da linha de visão.", "aviso", 0)
        if desde is not None and desde < limite:
            self.mortes_cedo += 1
            if rounds:
                self.alerta("cedo", f"Morte aos {desde:.0f}s do round. Evite ser o primeiro a se expor sem suporte.",
                            "aviso", 0)
            else:
                self.alerta("cedo", f"Morte {desde:.0f}s depois de nascer. Olhe os spawns e use o som antes de sair correndo.",
                            "aviso", 0)
        if not rounds:
            self._finalizar_vida(desde)

    def _finalizar_vida(self, desde):
        self.vidas.append({"vida": self.n_vida, "kills": self.r_kills,
                           "duracao": round(desde) if desde is not None else None,
                           "tiros": self.r_tiros, "rajadas_longas": self.r_rajadas_longas})
        if self.r_kills == 0:
            self.mortes_seguidas += 1
        else:
            self.mortes_seguidas = 0
        if self.mortes_seguidas >= 4:
            self.alerta("tilt", f"{self.mortes_seguidas} vidas seguidas sem kill. Respire, jogue mais devagar "
                                "e cheque os ângulos antes de peekar.", "ruim", 30)
        elif self.r_kills >= 4:
            self.alerta("vida_boa", f"Vida forte: {self.r_kills} kills sem morrer.", "bom", 10)

    def _finalizar_round(self):
        if not self._seg_aberto or self.round_num is None:
            return
        self._seg_aberto = False
        # reconcilia com o placar: kills do round = total agora - total no inicio do round (nunca diminui)
        if self._base_k is not None and self.kills is not None and self.kills - self._base_k > self.r_kills:
            self.r_kills = self.kills - self._base_k
        # o placar mostrou uma morte que a vida zerada nao pegou (pacotes juntos): voce morreu neste round
        if not self.r_morreu and self._d_pend > 0:
            self._d_pend -= 1
            self._morte(time.monotonic(), origem="placar", tardia=True)
        if self._sem_atirar_pend:
            self._sem_atirar_pend = False
            if self.r_kills == 0 and not (self.r_dano or 0) and self.r_tiros == 0:
                self.mortes_sem_atirar += 1
                self.alerta("sem_atirar", "Você morreu sem atirar. Antes de entrar, use som/utilitária e pré-mire o ângulo.",
                            "ruim", 0)
        if self.r_morreu:
            self.mortes_seguidas += 1
        else:
            self.mortes_seguidas = 0
        self._registrar_compra()
        self.rounds.append({"round": self.round_num, "kills": self.r_kills, "morreu": self.r_morreu,
                            "tiros": self.r_tiros, "rajadas": self.r_rajadas,
                            "rajadas_longas": self.r_rajadas_longas, "dano": self.r_dano,
                            "kills_det": self.r_kills_det, "dano_ev": self.r_dano_ev,
                            "pos_morte": self.r_pos_morte})
        if self.mortes_seguidas >= 3:
            self.alerta("tilt", f"{self.mortes_seguidas} rounds seguidos morrendo. Respire fundo, solte o mouse "
                                "e reinicie o foco no próximo round.", "ruim", 0)
        elif not self.r_morreu and self.r_kills >= 2:
            self.alerta("round_bom", f"Round sólido: {self.r_kills} kills e sobreviveu.", "bom", 0)
        if self.r_rajadas_longas >= 3:
            self.alerta("spray_round", f"{self.r_rajadas_longas} rajadas longas neste round. Tente tap/burst na distância.",
                        "aviso", 0)

    # ---- posicao ao vivo ----------------------------------------------------
    @staticmethod
    def _seguro(f):
        """Um bloco opcional do painel nunca pode derrubar o painel inteiro."""
        try:
            return f()
        except Exception:
            return None

    def _carregar_perfil(self):
        """Le o historico do mapa em segundo plano (replays podem demorar) sem travar os pacotes."""
        mapa = self.mapa
        if not mapa or self.historico_posicao is None:
            return
        agora = time.time()
        if self._perfil_mapa == mapa:
            # sem mapa ainda (radar sendo procurado, sem demos): tenta de novo a cada minuto
            if not (self._perfil is not None and not self._perfil.get("bounds") and agora - self._perfil_t > 60 and not self._perfil_busca):
                return
        self._perfil_mapa = mapa
        self._perfil_t = agora
        self._perfil_busca = True
        if self._perfil is None or self._perfil.get("bounds"):
            self._perfil = None

        def trabalho():
            try:
                r = self.historico_posicao(mapa)
            except Exception:
                r = None
            with self.lock:
                self._perfil_busca = False
                self._perfil_t = time.time()
                if self._perfil_mapa == mapa:
                    self._perfil = r or {"bounds": None, "perfil": None}
        threading.Thread(target=trabalho, daemon=True).start()

    def _zona_de(self, pos):
        b = (self._perfil or {}).get("bounds")
        if not b or not pos or len(pos) < 2:
            return None
        return pv_.nome_da_zona(pos[0], pos[1], b)

    def _lado_perfil(self):
        per = (self._perfil or {}).get("perfil")
        return per.get(self.meu_time) if per and self.meu_time in ("T", "CT") else None

    def _posicao_viva(self, agora):
        z = self._zona_de(self._pos)
        self.zona_atual = z
        if not z or z in self._zonas_avisadas or self.fase_round != "live":
            return
        t_r = (agora - self._t_abertura) if self._t_abertura else None
        av = pv_.aviso_de_zona(self._lado_perfil(), z, t_r, (self._perfil.get("sites") or {}).get(z))
        if av:
            self._zonas_avisadas.add(z)
            self.alerta("zona", av[1], av[0], 8)

    def _contar_zona(self, destino):
        z = self._zona_de(self._pos)
        if z:
            destino[z] = destino.get(z, 0) + 1
        return z

    def _posicao_resumo(self):
        if self.layout != "rounds":
            return None
        if self.historico_posicao is None:
            return None
        if self._perfil is None:
            return {"estado": "carregando"}
        if not self._perfil.get("bounds"):
            return {"estado": "sem_mapa"}
        d = pv_.painel(self._lado_perfil(), self.zona_atual, self.pos_mortes, self.pos_kills, self._perfil.get("sites"))
        d["sites_xy"] = self._perfil.get("sites_xy") or {}
        d["bases_xy"] = self._perfil.get("bases_xy") or {}
        d["radar"] = (f"http://127.0.0.1:{self.porta_hub}/img/mapa/{self.mapa}.png" if self._perfil.get("radar") and self.mapa else None)
        d["eu_xy"] = (pv_.na_grade(self._pos[0], self._pos[1], self._perfil["bounds"])
                      if self._pos and self.zona_atual and self.fase_round in ("live", "freezetime") else None)
        d["estado"] = "ok" if self._lado_perfil() else "sem_historico"
        d["n"] = pv_.N
        return d

    def _avisar_compra(self):
        """Ao comecar o round: avisa o que faltou na compra (so quando ainda sobrou dinheiro)."""
        e = self._eco_live
        c = eu_.conselho_de_compra(e, self.meu_time, sum(self._placar_num) if self._placar_num else None, self._seguidas)
        if c["tipo"] in ("cheia", "force") and c["dicas"]:
            self.alerta("compra", "Compra: " + c["dicas"][0], "aviso", 0)

    def _registrar_compra(self):
        e = self._eco_live
        self._eco_live = None
        if not e:
            return
        saldo0 = self._eco_saldo0 if self._eco_saldo0 is not None else e["saldo"]
        res = None
        if self._win_team in ("CT", "T") and self.meu_time in ("CT", "T"):
            res = "V" if self._win_team == self.meu_time else "D"
        self.eco_rounds.append({
            "round": self.round_num, "lado": self.meu_time or "?", "saldo_inicial": saldo0,
            "gasto": max(0, saldo0 - e["saldo"]), "saldo_final": e["saldo"], "equip": e["equip"],
            "tipo": eu_._tipo(e["equip"], saldo0), "time_media": None, "mates_eco": 0, "mates_cheia": 0,
            "resultado": res, "arma": e["arma"], "classe": e["classe"], "util": e["util"], "util_total": e["util_total"],
            "colete": e["colete"], "capacete": e["capacete"], "defuser": e["defuser"], "inim_media": None,
            "morreu_em": self.r_morreu_em, "kills": self.r_kills})

    def _dinheiro(self):
        """Bloco 'dinheiro e compra' do painel: estado atual, sugestoes e analise dos rounds ja jogados."""
        if self.layout != "rounds":
            return None
        e = self._eco
        jog = sum(self._placar_num) if self._placar_num else None
        c = eu_.conselho_de_compra(e, self.meu_time, jog, self._seguidas)
        eco = {"rounds": self.eco_rounds, "resumo": {}}
        din = eu_.analise_dinheiro(eco) if self.eco_rounds else None
        return {"atual": e, "tipo": c["tipo"], "conselhos": c["dicas"], "projecao": c["projecao"],
                "ideias": (din or {}).get("ideias", [])[-6:][::-1], "ganhaveis": (din or {}).get("ganhaveis", [])[:5],
                "rounds": self.eco_rounds[-30:]}

    def _encerrar_partida(self):
        self._finalizar_round()
        if self._salvo or not (self.rounds or self.vidas or self.minutos or self.eventos):
            return
        self._salvo = True
        try:
            self.salvar()
        except Exception as exc:  # nao derruba o servidor
            print("Aviso: não consegui salvar a sessão:", exc)

    # ---- resumo, cartoes, tabelas e dicas ------------------------------------
    def _minutos_jogo(self):
        return (time.monotonic() - self.t_jogo0) / 60.0 if self.t_jogo0 is not None else 0.0

    def municao_infinita(self) -> bool:
        return self.layout == "treino" and self.kills >= 3 and self.tiros_total == 0

    def _rifle(self):
        rifle = {"tap": 0, "curta": 0, "media": 0, "longa": 0, "tiros": 0, "tiros_longos": 0}
        for classe in AUTOMATICAS:
            c = self.rajadas_cont.get(classe)
            if c:
                for k in rifle:
                    rifle[k] += c[k]
        return rifle

    def _cards(self):
        kd = round(self.kills / self.mortes, 2) if self.mortes else float(self.kills)
        lay = self.layout
        if lay == "rounds":
            return [[f"{self.kills}/{self.mortes}", f"Kills / Mortes (K/D {kd})"],
                    [self.r_kills, "Kills no round"],
                    [self.mortes_sem_atirar, "Mortes sem atirar"],
                    [self.mortes_cedo, f"Mortes cedo (<{MORTE_CEDO_S:.0f}s)"],
                    [self.mortes_seguidas, "Rounds seguidos morrendo"],
                    [self.derrotas_seguidas, "Partidas perdidas seguidas"],
                    [f"{int(self.minutos_sessao())} min", "Tempo de jogo seguido"]]
        if lay == "vidas":
            mins = self._minutos_jogo()
            kpm = round(self.kills / mins, 1) if mins >= 1 else "—"
            return [[f"{self.kills}/{self.mortes}", f"Kills / Mortes (K/D {kd})"],
                    [kpm, "Kills por minuto"],
                    [self.r_kills, "Kills nesta vida"],
                    [self.mortes_sem_atirar, "Mortes sem atirar"],
                    [self.mortes_cedo, f"Mortes logo ao nascer (<{MORTE_CEDO_VIDA_S:.0f}s)"],
                    [self.mortes_seguidas, "Vidas seguidas sem kill"]]
        rifle = self._rifle()
        tpk = round(self.tiros_total / self.kills, 1) if self.kills and self.tiros_total else "—"
        pl = round(100.0 * rifle["tiros_longos"] / rifle["tiros"]) if rifle["tiros"] else "—"
        return [[self.kills, "Kills"], [self.tiros_total if not self.municao_infinita() else "—", "Tiros contados"],
                [tpk, "Tiros por kill"], [f"{pl}%" if pl != "—" else pl, "Balas em rajadas 7+"],
                [round(self._minutos_jogo()), "Minutos de treino"]]

    def _tabelas(self):
        lay = self.layout
        out = []
        if lay == "rounds":
            def como(x):
                partes = []
                for kd in x.get("kills_det") or []:
                    t = f" aos {kd['t']:.0f}s" if kd.get("t") is not None else ""
                    partes.append(f"{kd.get('arma') or '?'}{' (HS)' if kd.get('hs') else ''}{t}")
                return ", ".join(partes) or "—"
            linhas = [[x["round"], x["kills"], "sim" if x["morreu"] else "não", x["tiros"],
                       x["rajadas_longas"], "—" if x["dano"] is None else x["dano"], como(x)]
                      for x in reversed(self.rounds[-30:])]
            out.append({"titulo": "Rounds", "colunas": ["Round", "Kills", "Morreu", "Tiros", "Rajadas 7+", "Dano", "Como foram as kills"],
                        "linhas": linhas})
        elif lay == "vidas":
            linhas = [[x["vida"], x["kills"], "—" if x["duracao"] is None else f"{x['duracao']}s",
                       x["tiros"], x["rajadas_longas"]] for x in reversed(self.vidas[-20:])]
            out.append({"titulo": "Vidas (da mais recente para a mais antiga)",
                        "colunas": ["Vida", "Kills", "Duração", "Tiros", "Rajadas 7+"], "linhas": linhas})
        else:
            linhas = []
            for i in sorted(self.minutos, reverse=True)[:15]:
                m = self.minutos[i]
                tpk = f"{m['tiros'] / m['kills']:.1f}" if m["kills"] and m["tiros"] else "—"
                linhas.append([i + 1, m["kills"], m["tiros"] if not self.municao_infinita() else "—", tpk, m["longas"]])
            out.append({"titulo": "Por minuto de treino",
                        "colunas": ["Min", "Kills", "Tiros", "Tiros/kill", "Rajadas 7+"], "linhas": linhas})
        if self.modo in ("treino", "arms") and self.por_arma:
            armas = sorted(self.por_arma.items(), key=lambda kv: -(kv[1]["tiros"] + kv[1]["kills"]))[:8]
            out.append({"titulo": "Por arma", "colunas": ["Arma", "Tiros", "Kills", "Tiros/kill"],
                        "linhas": [[a, v["tiros"], v["kills"],
                                    f"{v['tiros'] / v['kills']:.1f}" if v["kills"] and v["tiros"] else "—"]
                                   for a, v in armas]})
        return out

    def resumo(self):
        with self.lock:
            self._tick(time.monotonic())
        rifle = self._rifle()
        n_raj = rifle["tap"] + rifle["curta"] + rifle["media"] + rifle["longa"]
        return {
            "modo": self.modo, "modo_nome": MODOS[self.modo][0], "layout": self.layout,
            "modo_forcado": self.modo_forcado, "foco": self.foco,
            "mapa": self.mapa, "placar": self.placar, "round": self.round_num, "fase_round": self.fase_round,
            "fase_mapa": self.fase_mapa, "jogador": self.nome,
            "kills": self.kills, "mortes": self.mortes, "assistencias": self.assistencias,
            "hs_kills": self.hs_kills,
            "kd": round(self.kills / self.mortes, 2) if self.mortes else float(self.kills),
            "mortes_sem_atirar": self.mortes_sem_atirar, "mortes_cego": self.mortes_cego,
            "mortes_cedo": self.mortes_cedo, "mortes_seguidas": self.mortes_seguidas,
            "derrotas_seguidas": self.derrotas_seguidas, "resultados_sessao": self.resultados_sessao,
            "minutos_sessao": round(self.minutos_sessao(), 1),
            "rajadas_auto": rifle, "n_rajadas_auto": n_raj,
            "pct_tiros_rajada_longa": round(100.0 * rifle["tiros_longos"] / rifle["tiros"], 1) if rifle["tiros"] else None,
            "por_arma": self.por_arma, "rounds": self.rounds[-30:], "vidas": self.vidas[-30:],
            "minutos": [{"min": i + 1, **self.minutos[i]} for i in sorted(self.minutos)],
            "duracao_min": round(self._minutos_jogo(), 1), "tiros_total": self.tiros_total,
            "round_atual": {"kills": self.r_kills, "tiros": self.r_tiros, "rajadas_longas": self.r_rajadas_longas,
                            "morreu": self.r_morreu, "dano": self.r_dano},
            "municao_infinita": self.municao_infinita(),
            "cards": self._cards(), "tabelas": self._tabelas(),
            "dicas": self.dicas(), "dinheiro": self._seguro(self._dinheiro), "posicao": self._seguro(self._posicao_resumo),
        }

    def dicas(self):
        d = []
        lay = self.layout
        r = self.resumo_basico()
        if lay == "treino":
            if self.municao_infinita():
                d.append("Este mapa parece ter munição infinita: o jogo não informa os tiros nesse caso, "
                         "então só consigo contar as kills.")
            elif self.tiros_total >= 60 and r["n_raj"] >= 5:
                pl = 100 * r["longa"] / r["n_raj"]
                if pl >= 50:
                    d.append(f"{pl:.0f}% das suas rajadas passam de 7 balas. Se o treino é de controle de spray, "
                             "ótimo; se é de precisão, pratique tap e bursts de 2-3 balas.")
                else:
                    d.append("Você está treinando principalmente tap/bursts, bom para duelos de média e longa distância.")
            if self.kills >= 10 and self.tiros_total:
                d.append(f"{self.tiros_total / self.kills:.1f} tiros por kill. Compare esse número minuto a minuto: "
                         "ele deve cair conforme sua mira melhora.")
            if not d:
                d.append("Continue treinando; a análise melhora com mais tiros e kills.")
            return d
        if r["n_raj"] >= 8 and r["longa"] / r["n_raj"] >= 0.3:
            d.append(f"{100 * r['longa'] / r['n_raj']:.0f}% das suas rajadas automáticas passam de 7 balas. "
                     "Treine tap/burst e solte o gatilho para resetar a mira.")
        piso = 4 if lay == "rounds" else 6
        if self.mortes >= piso and self.mortes_sem_atirar / self.mortes >= 0.3:
            d.append(f"{self.mortes_sem_atirar} de {self.mortes} mortes sem nenhum tiro. "
                     "Use o som e pré-mire os ângulos comuns antes de entrar.")
        if self.mortes >= piso and self.mortes_cedo / self.mortes >= 0.4:
            if lay == "rounds":
                d.append(f"{self.mortes_cedo} de {self.mortes} mortes nos primeiros {MORTE_CEDO_S:.0f}s do round. "
                         "Prefira segurar ângulos e deixar o inimigo vir.")
            else:
                d.append(f"{self.mortes_cedo} de {self.mortes} mortes logo depois de nascer. "
                         "Confira os spawns antes de sair correndo.")
        if self.mortes_cego >= 2:
            d.append(f"{self.mortes_cego} mortes enquanto cego por flash. Saia da linha de visão quando vier o flash.")
        if not d:
            d.append("Sem padrões fortes ainda. Continue jogando; a análise melhora com mais "
                     + ("rounds." if lay == "rounds" else "vidas."))
        return d

    def resumo_basico(self):
        n = longa = 0
        for classe in AUTOMATICAS:
            c = self.rajadas_cont.get(classe)
            if c:
                n += c["tap"] + c["curta"] + c["media"] + c["longa"]
                longa += c["longa"]
        return {"n_raj": n, "longa": longa}

    def estado(self):
        with self.lock:
            r = self.resumo()
            r["alertas"] = list(self.alertas)[:15]
            r["conectado"] = bool(self.ultimo_pacote and time.time() - self.ultimo_pacote < 15)
            r["pacotes"] = self.pacotes
            r["recusados"] = self.recusados
            r["modos"] = [{"id": k, "nome": v[0]} for k, v in MODOS.items()]
            r["segundos_desde_pacote"] = round(time.time() - self.ultimo_pacote, 1) if self.ultimo_pacote else None
            return r

    def salvar(self):
        PASTA_SESSOES.mkdir(parents=True, exist_ok=True)
        carimbo = self.sessao_inicio.strftime("%Y%m%d_%H%M%S")
        seguro = re.sub(r"[^A-Za-z0-9]+", "_", self.mapa or "partida")
        caminho = PASTA_SESSOES / f"sessao_{carimbo}_{seguro}.json"
        n = 2
        while caminho.exists():   # nunca sobrescreve a sessao de outra partida
            caminho = PASTA_SESSOES / f"sessao_{carimbo}_{seguro}_{n}.json"
            n += 1
        dados = self.resumo()
        dados["eventos"] = self.eventos
        caminho.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Sessão salva em {caminho}")
        return caminho


# --------------------------------------------------------------------------
# Servidor HTTP
# --------------------------------------------------------------------------
PAGINA = r"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>CS2 Coach ao vivo</title>
<style>
:root{--bg:#262626;--card:#2f2f2f;--card2:#353535;--stroke:#3b3b3b;--tx:#fff;--mut:#b4b4b4;--ac:#60cdff;--ok:#6ccb5f;--ruim:#ff99a4;--warn:#fcc84a;--hover:rgba(255,255,255,.06);--sombra:0 2px 8px rgba(0,0,0,.25)}
@media (prefers-color-scheme:light){:root:not([data-theme="dark"]){--bg:#f8f9fb;--card:#fff;--card2:#eef1f6;--stroke:#dde2ea;--tx:#1a1a1a;--mut:#5f5f5f;--ac:#005fb8;--ok:#0f7b0f;--ruim:#c42b1c;--warn:#9d5d00;--hover:rgba(0,0,0,.05);--sombra:0 2px 8px rgba(0,0,0,.08)}}
:root[data-theme="light"]{--bg:#f8f9fb;--card:#fff;--card2:#eef1f6;--stroke:#dde2ea;--tx:#1a1a1a;--mut:#5f5f5f;--ac:#005fb8;--ok:#0f7b0f;--ruim:#c42b1c;--warn:#9d5d00;--hover:rgba(0,0,0,.05);--sombra:0 2px 8px rgba(0,0,0,.08)}
*{box-sizing:border-box}html{color-scheme:dark light}:root[data-theme="light"]{color-scheme:light}:root[data-theme="dark"]{color-scheme:dark}
body{margin:0;background:var(--bg);color:var(--tx);font:14px/1.5 "Segoe UI Variable Text","Segoe UI",system-ui,Roboto,sans-serif}
.wrap{max-width:1180px;margin:0 auto;padding:6px 4px 40px}
h1{font:600 22px/1.2 "Segoe UI Variable Display","Segoe UI",sans-serif;margin:0 0 4px}
h2{font:600 17px/1.3 "Segoe UI Variable Display","Segoe UI",sans-serif;margin:26px 0 10px}
.sub{color:var(--mut)}.dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:8px;background:var(--ruim);box-shadow:0 0 0 3px rgba(255,153,164,.18)}
.dot.on{background:var(--ok);box-shadow:0 0 0 3px rgba(108,203,95,.2)}
.topo{display:flex;align-items:center;gap:10px;flex-wrap:wrap;background:var(--card);border:1px solid var(--stroke);border-radius:12px;padding:10px 14px;box-shadow:var(--sombra)}
.topo .sub{flex:1;min-width:200px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:14px 0}
.card{background:var(--card);border:1px solid var(--stroke);border-radius:12px;padding:12px 14px;box-shadow:var(--sombra)}
.card b{display:block;font:600 26px "Segoe UI Variable Display","Segoe UI",sans-serif}.card span{color:var(--mut);font-size:12px}
.al{background:var(--card);border:1px solid var(--stroke);border-left:4px solid var(--ac);border-radius:12px;padding:9px 14px;margin:8px 0;box-shadow:var(--sombra)}
.al.ruim{border-left-color:var(--ruim)}.al.aviso{border-left-color:var(--warn)}.al.bom{border-left-color:var(--ok)}.al small{color:var(--mut)}
table{width:100%;border-collapse:separate;border-spacing:0;background:var(--card);border:1px solid var(--stroke);border-radius:12px;overflow:hidden;box-shadow:var(--sombra);margin:8px 0}
th,td{padding:9px 12px;text-align:left;border-bottom:1px solid var(--stroke)}th{color:var(--mut);font-weight:600;font-size:12.5px;background:var(--card2)}tr:last-child td{border-bottom:0}
tr:hover td{background:var(--hover)}
ul{padding-left:20px}.vazio{color:var(--mut);padding:6px 0}
.ajuda{background:var(--card);border:1px solid var(--stroke);border-left:4px solid var(--warn);border-radius:12px;padding:10px 14px;margin:12px 0}.ajuda ol{margin:6px 0 0;padding-left:20px}
select{background:var(--card2);color:var(--tx);border:1px solid var(--stroke);border-bottom:2px solid var(--stroke);border-radius:4px;padding:5px 10px;font:inherit}
select:focus{outline:0;border-bottom-color:var(--ac)}
code{background:var(--card2);padding:1px 6px;border-radius:4px;font-family:ui-monospace,Consolas,monospace;font-size:12.5px}
::-webkit-scrollbar{display:none;width:0;height:0}*{scrollbar-width:none}html,body{overflow-x:hidden}
.foco{background:var(--card);border:1px solid var(--stroke);border-left:4px solid var(--ac);border-radius:12px;padding:10px 14px;margin:10px 0;font-size:13.5px}.foco b{color:var(--ac)}
</style></head><body><div class="wrap">
<div class="topo"><div class="sub"><span id="dot" class="dot"></span><b id="status" style="color:var(--tx);font-weight:600">aguardando o jogo...</b></div>
<div class="sub">Modo: <select id="modo"><option value="auto">Automático</option></select> <span id="modoinfo"></span></div></div>
<div id="ajuda"></div>
<div id="foco" class="foco" style="display:none"></div>
<div class="cards" id="cards"></div>
<div id="dinheiro"></div>
<div id="posicao"></div>
<h2>Avisos</h2><div id="alertas"><div class="vazio">Nenhum aviso ainda.</div></div>
<h2>Rajadas de rifle/SMG</h2><div id="rajadas"></div>
<h2>Dicas da sessão</h2><ul id="dicas"></ul>
<div id="tabelas"></div>
</div>
<script>
window.addEventListener('message',function(e){var t=e.data&&e.data.cs2tema;if(!t)return;var r=document.documentElement;if(t==='light'||t==='dark')r.setAttribute('data-theme',t);else r.removeAttribute('data-theme')});
function el(t,c,x){var e=document.createElement(t);if(c)e.className=c;if(x!==undefined)e.textContent=x;return e}
function card(v,l){var d=el('div','card');d.appendChild(el('b','',v));d.appendChild(el('span','',l));return d}
var sel=document.getElementById('modo'),opcoesOk=false;
sel.addEventListener('change',function(){fetch('/modo?m='+encodeURIComponent(sel.value),{cache:'no-store'}).then(tick)});
async function tick(){
  try{
    var r=await (await fetch('/estado',{cache:'no-store'})).json();
    if(!opcoesOk&&r.modos){r.modos.forEach(function(m){var o=el('option','',m.nome);o.value=m.id;sel.appendChild(o)});opcoesOk=true}
    if(document.activeElement!==sel)sel.value=r.modo_forcado||'auto';
    document.getElementById('modoinfo').textContent=r.modo_forcado?'(escolhido por você)':'(detectado: '+r.modo_nome+')';
    document.getElementById('dot').className='dot'+(r.conectado?' on':'');
    var st=(r.conectado?'conectado':'sem dados do jogo')+(r.mapa?' · '+r.mapa:'')+' · '+r.modo_nome;
    if(r.layout==='rounds'){st+=(r.round!=null?' · round '+r.round:'')+(r.placar?' · '+r.placar:'')+(r.fase_round?' · '+r.fase_round:'')}
    document.getElementById('status').textContent=st;
    var aj=document.getElementById('ajuda');aj.replaceChildren();
    if(!r.conectado){var bx=el('div','ajuda');
      if(r.recusados>0){bx.appendChild(el('b','','O jogo está enviando dados, mas com o token errado.'));
        var o1=el('ol');['Rode: python ao_vivo.py --instalar','Reinicie o CS2 e tente de novo.'].forEach(function(s){o1.appendChild(el('li','',s))});bx.appendChild(o1)}
      else if(r.pacotes>0){bx.appendChild(el('b','','Os dados pararam de chegar. Verifique se o CS2 continua aberto (ou aguarde alguns segundos).'))}
      else{bx.appendChild(el('b','','Nenhum dado do jogo chegou ainda. Confira:'));
        var o=el('ol');['No programa, abra Ao vivo no menu e use o botão "Instalar / reinstalar o arquivo" (seção Conexão com o jogo).',
          'Feche e abra o CS2 de novo depois de instalar (o jogo só lê o arquivo ao iniciar).',
          'Se o Windows perguntar sobre o Firewall, permita o acesso.',
          'Entre numa partida ou no modo offline com bots: o jogo só envia dados dentro de uma partida.',
          'Se continuar sem dados, confira em Ajustes (Avançado) se a pasta cfg do jogo está certa.'].forEach(function(s){o.appendChild(el('li','',s))});bx.appendChild(o)}
      aj.appendChild(bx)}
    var fo=document.getElementById('foco');if(r.foco){fo.style.display='block';fo.replaceChildren(el('b','','Seu foco hoje: '),document.createTextNode(r.foco))}else{fo.style.display='none'}
    var c=document.getElementById('cards');c.replaceChildren.apply(c,r.cards.map(function(x){return card(x[0],x[1])}));
    var dn=document.getElementById('dinheiro');dn.replaceChildren();
    var D=r.dinheiro;
    if(D&&D.atual){var A=D.atual;
      dn.appendChild(el('h2','','Dinheiro e compra'));
      var cs=el('div','cards');
      [['$'+A.saldo,'Dinheiro agora'],['$'+A.equip,'Equipamento'],[(A.colete==null?'—':A.colete+'%')+(A.capacete?' + capacete':''),'Colete'],
       [A.util_total,'Granadas'],[D.projecao?'≈$'+D.projecao.perdendo:'—','Se perder o round (saldo seguinte)']].forEach(function(x){cs.appendChild(card(x[0],x[1]))});
      dn.appendChild(cs);
      if(D.conselhos.length){var ul=el('ul');D.conselhos.forEach(function(s){ul.appendChild(el('li','',s))});dn.appendChild(ul)}
      if(D.ganhaveis.length){dn.appendChild(el('h2','','Rounds que poderiam ter sido seus'));
        var ug=el('ul');D.ganhaveis.forEach(function(g){ug.appendChild(el('li','','Round '+g.round+' ('+g.lado+'): '+g.fatores.join('; ')))});dn.appendChild(ug)}
      if(D.ideias.length){dn.appendChild(el('h2','','Compras para ajustar'));
        var ui=el('ul');D.ideias.forEach(function(g){ui.appendChild(el('li','',g.texto))});dn.appendChild(ui)}}
    var ps=document.getElementById('posicao');ps.replaceChildren();
    var P=r.posicao;
    if(P){ps.appendChild(el('h2','','Sua posição'));
      if(P.estado==='carregando')ps.appendChild(el('div','vazio','Lendo seu histórico neste mapa...'));
      else if(P.estado==='sem_mapa')ps.appendChild(el('div','vazio','Procurando o mapa no seu jogo (tento de novo a cada minuto). Se não aparecer, analise uma demo deste mapa ou informe a pasta do CS2 em Ajustes.'));
      else{
        if(P.estado==='sem_historico')ps.appendChild(el('div','vazio','Sem partidas suas neste mapa e lado: mostro só onde você está e o que acontece nesta partida.'));
        var n=P.n,S=el('div',''),C=52,G=n*C,O=24;var NS='http://www.w3.org/2000/svg';
        function mk(t,at){var e=document.createElementNS(NS,t);for(var k in at)e.setAttribute(k,at[k]);return e}
        var svg=mk('svg',{viewBox:'0 0 '+(G+O+4)+' '+(G+O+4),style:'width:100%;max-width:460px;display:block;margin:6px 0;background:var(--card2);border-radius:10px'});
        if(P.radar)svg.appendChild(mk('image',{href:P.radar,x:O,y:2,width:G,height:G,preserveAspectRatio:'none'}));
        for(var rr=0;rr<n;rr++)for(var cc=0;cc<n;cc++){
          var nome='ABCDEFGH'[cc]+(rr+1),cl=P.classes[nome],atual=(P.zona===nome),px=O+cc*C,py=2+(n-1-rr)*C;
          var cor=cl==='risco'?'var(--ruim)':cl==='forte'?'var(--ok)':atual?'var(--ac)':'';
          svg.appendChild(mk('rect',{x:px,y:py,width:C,height:C,fill:cor||(P.radar?'transparent':'var(--card)'),'fill-opacity':cor?(atual?0.5:0.42):1,stroke:atual?'var(--ac)':'rgba(128,128,128,.35)','stroke-width':atual?2.5:1}));
          var mm=P.mortes[nome]||0,kk=P.kills[nome]||0;
          if(mm||kk){var tx=mk('text',{x:px+C/2,y:py+C-6,'text-anchor':'middle','font-size':11,'font-weight':700,fill:'var(--tx)',stroke:'var(--bg)','stroke-width':3,'paint-order':'stroke'});tx.textContent=(kk?kk+'K':'')+(mm?(kk?' ':'')+mm+'M':'');svg.appendChild(tx)}}
        for(var q=0;q<n;q++){var l1=mk('text',{x:O+q*C+C/2,y:G+16,'text-anchor':'middle','font-size':11,fill:'var(--mut)'});l1.textContent='ABCDEFGH'[q];svg.appendChild(l1);
          var l2=mk('text',{x:11,y:2+(n-1-q)*C+C/2+4,'text-anchor':'middle','font-size':11,fill:'var(--mut)'});l2.textContent=q+1;svg.appendChild(l2)}
        Object.keys(P.bases_xy||{}).forEach(function(L){var f=P.bases_xy[L],cx=O+f[0]*G,cy=2+(1-f[1])*G,cor=L==='T'?'#f08a24':'#4b8bf5';
          svg.appendChild(mk('circle',{cx:cx,cy:cy,r:Math.max(10,f[2]*G),fill:cor,'fill-opacity':0.2,stroke:cor,'stroke-width':2,'stroke-dasharray':'6 4'}));
          var tb=mk('text',{x:cx,y:cy+4,'text-anchor':'middle','font-size':11,'font-weight':800,fill:'#fff',stroke:'#111','stroke-width':3,'paint-order':'stroke'});tb.textContent='Base '+L;svg.appendChild(tb)});
        Object.keys(P.sites_xy||{}).forEach(function(L){var f=P.sites_xy[L],cx=O+f[0]*G,cy=2+(1-f[1])*G;
          svg.appendChild(mk('circle',{cx:cx,cy:cy,r:14,fill:'#fcc84a','fill-opacity':0.92,stroke:'#1a1a1a','stroke-width':2}));
          var t=mk('text',{x:cx,y:cy+6,'text-anchor':'middle','font-size':17,'font-weight':800,fill:'#1a1a1a'});t.textContent=L;svg.appendChild(t)});
        if(P.eu_xy){var ex=O+P.eu_xy[0]*G,ey=2+(1-P.eu_xy[1])*G;
          svg.appendChild(mk('circle',{cx:ex,cy:ey,r:9,fill:'var(--ac)',stroke:'#fff','stroke-width':3}))}
        S.appendChild(svg);
        if(!P.radar)S.appendChild(el('div','sub','Sem a imagem do mapa: o programa ainda não achou o radar do seu CS2. Abra o Mapa de mortes e use “Procurar imagens dos mapas no jogo” (ou informe a pasta do jogo em Ajustes).'));
        S.appendChild(el('div','sub','Ponto azul: você · vermelho: zonas onde você mais morre · verde: onde mais mata · K/M: kills e mortes nesta partida · A e B (amarelo): bombsites · áreas tracejadas: onde T e CT nascem'));
        ps.appendChild(S);
        ps.appendChild(el('p','',P.zona?('Você está na zona '+P.zona+' ('+P.regiao+')'+(P.no_site?', no Bomb '+P.no_site:'')+'.'):'Sem posição no momento (morto ou no menu).'));
        var ul2=el('ul');
        P.risco.forEach(function(z){ul2.appendChild(el('li','','Risco em '+z.zona+' ('+z.regiao+'): '+z.m+' mortes e '+z.k+' kills'+(z.c?' · '+z.c+' mortes nos primeiros 20 s':'')+'.'))});
        P.fortes.forEach(function(z){ul2.appendChild(el('li','','Forte em '+z.zona+' ('+z.regiao+'): '+z.k+' kills e '+z.m+' mortes.'))});
        P.inicios.forEach(function(z){ul2.appendChild(el('li','','Começando o round em '+z.zona+' você ganhou '+z.pct+'% de '+z.n+' rounds.'))});
        if(ul2.childNodes.length){ps.appendChild(el('h3','','Seu histórico neste mapa e lado ('+P.partidas+(P.partidas===1?' partida':' partidas')+')'));ps.appendChild(ul2)}}}
    var a=document.getElementById('alertas');a.replaceChildren();
    if(!r.alertas.length)a.appendChild(el('div','vazio','Nenhum aviso ainda.'));
    r.alertas.forEach(function(x){var d=el('div','al '+x.sev);d.appendChild(el('small','',x.hora+(x.round!=null?' · round '+x.round:'')+'  '));d.appendChild(document.createTextNode(x.texto));a.appendChild(d)});
    var ra=r.rajadas_auto,rj=document.getElementById('rajadas');rj.replaceChildren();
    if(!r.n_rajadas_auto){rj.appendChild(el('div','vazio','Sem rajadas registradas.'))}else{
      var t=el('table');var h=el('tr');['1 bala','2-3','4-6','7+ (spray)','Total'].forEach(function(s){h.appendChild(el('th','',s))});t.appendChild(h);
      var l=el('tr');[ra.tap,ra.curta,ra.media,ra.longa,r.n_rajadas_auto].forEach(function(s){l.appendChild(el('td','',s))});t.appendChild(l);rj.appendChild(t)}
    var u=document.getElementById('dicas');u.replaceChildren();r.dicas.forEach(function(s){u.appendChild(el('li','',s))});
    var tb=document.getElementById('tabelas');tb.replaceChildren();
    r.tabelas.forEach(function(tab){
      tb.appendChild(el('h2','',tab.titulo));
      if(!tab.linhas.length){tb.appendChild(el('div','vazio','Ainda sem dados.'));return}
      var t2=el('table');var h2=el('tr');tab.colunas.forEach(function(s){h2.appendChild(el('th','',s))});t2.appendChild(h2);
      tab.linhas.forEach(function(row){var l2=el('tr');row.forEach(function(s){l2.appendChild(el('td','',s))});t2.appendChild(l2)});tb.appendChild(t2)});
  }catch(e){document.getElementById('dot').className='dot';document.getElementById('status').textContent='painel sem conexão com o programa'}
}
tick();setInterval(tick,1000);
setInterval(function(){try{parent.postMessage({cs2h:document.body.offsetHeight},'*')}catch(e){}},700);
</script></body></html>"""



class ThreadingHTTPServer(_ServidorPadrao):
    """Igual ao padrao, sem a consulta de nome (getfqdn) que no macOS e em redes com DNS lento atrasa a abertura em ate 30 s."""
    daemon_threads = True

    def server_bind(self):
        _TCPServer.server_bind(self)
        host, porta = self.server_address[:2]
        self.server_name = str(host)
        self.server_port = porta


def criar_handler(coach: Coach):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):  # silencioso
            pass

        def _responder(self, codigo, corpo=b"", tipo="text/plain; charset=utf-8"):
            self.send_response(codigo)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(corpo)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if corpo:
                self.wfile.write(corpo)

        def do_POST(self):
            try:
                n = int(self.headers.get("Content-Length", 0))
                if n > 4_000_000:       # um pacote do jogo tem poucos KB: isto so protege a memoria
                    return self._responder(413, b"grande demais")
                corpo = self.rfile.read(n) if n else b"{}"
                dados = json.loads(corpo.decode("utf-8"))
                if not isinstance(dados, dict):
                    raise ValueError("pacote nao e um objeto")
            except Exception:
                return self._responder(400, b"json invalido")
            auth = dados.get("auth")
            if (auth.get("token") if isinstance(auth, dict) else None) != coach.token:
                coach.recusados += 1
                if coach.recusados in (1, 50):
                    print("⚠ O jogo está enviando dados, mas com um token diferente. Rode de novo "
                          "'python ao_vivo.py --instalar' e reinicie o CS2.")
                return self._responder(401, b"token invalido")
            coach.registrar_pacote(dados)
            try:
                coach.processar(dados)
            except Exception as exc:
                print("Aviso: erro ao processar um pacote:", exc)
            self._responder(200)

        def do_GET(self):
            if self.path.split("?")[0] == "/estado":
                return self._responder(200, json.dumps(coach.estado(), ensure_ascii=False).encode("utf-8"),
                                       "application/json; charset=utf-8")
            if self.path.split("?")[0] == "/modo":
                from urllib.parse import urlparse, parse_qs
                m = (parse_qs(urlparse(self.path).query).get("m") or [""])[0]
                return self._responder(200 if coach.definir_modo(m) else 400, b"ok" if m else b"faltou m")
            if self.path.split("?")[0] == "/ultimo":
                with coach.lock:
                    bruto = coach.ultimo_raw
                return self._responder(200, json.dumps(bruto, ensure_ascii=False, indent=1).encode("utf-8"),
                                       "application/json; charset=utf-8")
            if self.path.split("?")[0] in ("/", "/index.html"):
                return self._responder(200, PAGINA.encode("utf-8"), "text/html; charset=utf-8")
            self._responder(404, b"nao encontrado")

    return Handler


# --------------------------------------------------------------------------
# Instalacao do arquivo de configuracao no CS2
# --------------------------------------------------------------------------
def conteudo_cfg(porta: int, token: str) -> str:
    return f'''"CS2Coach"
{{
    "uri" "http://127.0.0.1:{porta}"
    "timeout" "5.0"
    "buffer" "0.1"
    "throttle" "0.1"
    "heartbeat" "5.0"
    "auth"
    {{
        "token" "{token}"
    }}
    "data"
    {{
        "provider" "1"
        "map" "1"
        "round" "1"
        "player_id" "1"
        "player_state" "1"
        "player_weapons" "1"
        "player_match_stats" "1"
        "player_position" "1"
    }}
}}
'''


def bibliotecas_steam():
    """Pastas de biblioteca do Steam (Windows, Linux, Flatpak, Snap e macOS): a mesma busca do resto do programa."""
    try:
        import config_cs
        return config_cs.bibliotecas_steam()
    except Exception:
        return []


def achar_pasta_cfg():
    for lib in bibliotecas_steam():
        p = lib / "steamapps" / "common" / "Counter-Strike Global Offensive" / "game" / "csgo" / "cfg"
        if p.exists():
            return p
    return None


def instalar(porta: int, token: str):
    texto = conteudo_cfg(porta, token)
    nome = "gamestate_integration_cs2coach.cfg"
    pasta = achar_pasta_cfg()
    if pasta:
        destino = pasta / nome
        destino.write_text(texto, encoding="utf-8")
        print(f"Arquivo criado em: {destino}")
        print("Reinicie o CS2 se ele já estava aberto.")
    else:
        destino = caminhos.pasta_dados() / nome
        destino.write_text(texto, encoding="utf-8")
        print("Não encontrei a pasta do CS2 automaticamente.")
        print(f"Criei o arquivo aqui: {destino}")
        print("Copie-o para a pasta:  ...\\Steam\\steamapps\\common\\Counter-Strike Global Offensive\\game\\csgo\\cfg")
        print("(Steam > clique direito no CS2 > Gerenciar > Explorar arquivos locais > game > csgo > cfg)")


def migrar_cfg(porta: int, token: str) -> bool:
    """Se o arquivo de integracao ja instalado e de uma versao antiga (sem posicao do jogador), reescreve.
    Retorna True se alterou algum arquivo (o CS2 precisa ser reiniciado para valer)."""
    mudou = False
    for lib in bibliotecas_steam():
        arq = lib / "steamapps" / "common" / "Counter-Strike Global Offensive" / "game" / "csgo" / "cfg" / "gamestate_integration_cs2coach.cfg"
        try:
            if arq.exists() and '"player_position"' not in arq.read_text(encoding="utf-8", errors="ignore"):
                arq.write_text(conteudo_cfg(porta, token), encoding="utf-8")
                mudou = True
        except OSError:
            pass
    return mudou


def diagnostico(porta: int, token: str):
    import socket
    print("=== Diagnóstico do CS2 Coach ===\n")
    print(f"1) Python {sys.version.split()[0]} em {sys.platform}")
    # porta livre?
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", porta))
        print(f"2) Porta {porta}: livre (ok). Lembre de rodar 'python ao_vivo.py' antes de abrir o jogo.")
    except OSError:
        print(f"2) Porta {porta}: em uso. Se for o próprio ao_vivo.py rodando, tudo certo; senão use --porta 3001 "
              "(e rode --instalar com a mesma porta).")
    finally:
        s.close()
    libs = bibliotecas_steam()
    if not libs:
        print("3) Não achei a pasta do Steam automaticamente.")
    achou = False
    for lib in libs:
        cfgdir = lib / "steamapps" / "common" / "Counter-Strike Global Offensive" / "game" / "csgo" / "cfg"
        if not cfgdir.exists():
            continue
        achou = True
        arq = cfgdir / "gamestate_integration_cs2coach.cfg"
        print(f"3) Pasta do CS2 encontrada: {cfgdir}")
        if not arq.exists():
            print("   ✘ O arquivo gamestate_integration_cs2coach.cfg NÃO está lá. Rode: python ao_vivo.py --instalar")
        else:
            txt = arq.read_text(encoding="utf-8", errors="ignore")
            uri = re.search(r'"uri"\s+"([^"]+)"', txt)
            tok = re.search(r'"token"\s+"([^"]+)"', txt)
            print(f"   ✔ Arquivo existe (uri {uri.group(1) if uri else '?'}).")
            if uri and f":{porta}" not in uri.group(1):
                print(f"   ✘ A porta do arquivo é diferente da porta {porta} deste programa.")
            if tok and tok.group(1) != token:
                print("   ✘ O token do arquivo é diferente do token deste programa.")
            print("   Se mudou algo agora, feche e abra o CS2 de novo.")
        antigos = [p.name for p in cfgdir.glob("gamestate_integration_*.cfg")]
        if len(antigos) > 1:
            print(f"   Outros arquivos de integração presentes: {', '.join(antigos)} (não atrapalham).")
    if libs and not achou:
        print("3) Achei o Steam mas não a pasta do CS2. Copie o arquivo gerado por --instalar "
              "para: ...\\Counter-Strike Global Offensive\\game\\csgo\\cfg")
    print("\n4) Teste final: deixe 'python ao_vivo.py' rodando, abra o CS2 e entre numa partida.")
    print("   Quando o primeiro dado chegar, o terminal mostrará: ✔ Primeiro pacote do jogo recebido!")


# --------------------------------------------------------------------------
def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace", line_buffering=True)
        except Exception:
            pass
    ap = argparse.ArgumentParser(description="Painel ao vivo do CS2 Coach (Game State Integration).")
    ap.add_argument("--porta", type=int, default=3000)
    ap.add_argument("--host", default="127.0.0.1",
                    help="use 0.0.0.0 para abrir o painel em outro aparelho da sua rede (celular/tablet)")
    ap.add_argument("--token", default="cs2coach")
    ap.add_argument("--instalar", action="store_true", help="cria o arquivo de configuração na pasta do CS2")
    ap.add_argument("--diagnostico", action="store_true", help="verifica por que o jogo não está enviando dados")
    args = ap.parse_args()

    if args.instalar:
        instalar(args.porta, args.token)
        return
    if args.diagnostico:
        diagnostico(args.porta, args.token)
        return

    coach = Coach(args.token)

    def vigia():
        aviso = 0.0
        while True:
            time.sleep(0.2)
            coach.fechar_rajadas_inativas()
            agora = time.time()
            if coach.pacotes == 0 and agora - coach.iniciado_em > 45 and agora - aviso > 45:
                aviso = agora
                print("… ainda sem dados do jogo. Rode 'python ao_vivo.py --diagnostico' em outro terminal.")

    threading.Thread(target=vigia, daemon=True).start()
    servidor = ThreadingHTTPServer((args.host, args.porta), criar_handler(coach))
    print(f"CS2 Coach ao vivo rodando. Abra no navegador: http://127.0.0.1:{args.porta}")
    print("Deixe esta janela aberta enquanto joga. Ctrl+C para encerrar.")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nEncerrando...")
    finally:
        with coach.lock:
            coach._fechar_rajada()
            coach._encerrar_partida()
        servidor.server_close()


if __name__ == "__main__":
    main()
