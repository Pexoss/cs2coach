"""Perfil portatil: o minimo necessario para continuar de onde parou em outro computador.

O que vai no arquivo: ajustes pessoais (sem caminhos do PC), resumo de cada partida analisada, desempenho por arma,
sessoes ao vivo, meta, plano de treino e lista de amigos (sem links de troca).
O que NUNCA vai: demos, relatorios em HTML, pastas do computador, links de troca, cache de inventario/precos.

O arquivo e cifrado NO COMPUTADOR com a senha escolhida (scrypt + AES-256-GCM). Quem tiver o arquivo mas nao a senha nao le nada;
um servidor futuro guardaria so esse arquivo cifrado ("zero-knowledge"): a senha nunca sai daqui e nao tem recuperacao.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import zlib
from datetime import datetime

import armazem

MAGIA = b"CS2PERFIL1\n"
VERSAO_FORMATO = 1
MAX_DESCOMPRIMIDO = 300 * 1024 * 1024
SENHA_MIN = 8

# ajustes que acompanham o usuario (nada de caminhos, repositorio ou estado de atualizacao)
AJUSTES_PORTATEIS = ("meu_steamid", "dpi", "hz", "sens", "modos_contam", "auto_demos", "avisar_atualizacao", "baixar_auto",
                     "meta_pessoal", "plano_treino", "foco_dia")


class PerfilErro(Exception):
    pass


def _cripto():
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        return AESGCM
    except ImportError as exc:
        raise PerfilErro("Falta a biblioteca de criptografia (pip install cryptography). Atualize o programa.") from exc


def _chave(senha: str, sal: bytes) -> bytes:
    return hashlib.scrypt(senha.encode("utf-8"), salt=sal, n=2 ** 15, r=8, p=1, dklen=32, maxmem=96 * 1024 * 1024)


# --------------------------------------------------------------------------
# Montar
# --------------------------------------------------------------------------
def montar(steamid: str | None) -> dict:
    ajustes = {k: v for k, v in armazem.ajustes_todos().items() if k in AJUSTES_PORTATEIS and v not in (None, "")}
    try:
        amigos = [{"sid": a["sid"], "nome": str(a.get("nome", ""))[:40]} for a in json.loads(armazem.ajuste_get("amigos_inv") or "[]")
                  if isinstance(a, dict) and re.fullmatch(r"\d{17}", str(a.get("sid", "")))]
    except ValueError:
        amigos = []
    partidas, sessoes = [], []
    with armazem._db() as con:
        filtro, args = ("WHERE steamid=?", (str(steamid),)) if steamid else ("", ())
        for p in con.execute(
                "SELECT id, hash, steamid, demo, mapa, jogador, data_demo, analisado_em, rounds, kills, mortes, assistencias, kd, adr, hs,"
                " resultado_json, dicas_json, fortes_json, hist_json FROM partidas " + filtro, args).fetchall():
            d = dict(p)
            pid = d.pop("id")
            d["armas"] = [dict(a) for a in con.execute(
                "SELECT arma, nome, tipo, classe, tiros, tiros_com_acerto, acertos, dano, kills, hs_kills, hs_acertos, dist_media "
                "FROM armas_partida WHERE partida_id=?", (pid,)).fetchall()]
            partidas.append(d)
        for s in con.execute("SELECT arquivo, mapa, modo, modo_nome, iniciado, kills, mortes, json FROM sessoes").fetchall():
            sessoes.append(dict(s))
    return {"formato": VERSAO_FORMATO, "criado_em": datetime.now().isoformat(timespec="seconds"), "steamid": str(steamid or ""),
            "ajustes": ajustes, "amigos": amigos, "partidas": partidas, "sessoes": sessoes}


# --------------------------------------------------------------------------
# Cifrar / decifrar
# --------------------------------------------------------------------------
def cifrar(perfil: dict, senha: str) -> bytes:
    if len(senha or "") < SENHA_MIN:
        raise PerfilErro(f"Use uma senha de pelo menos {SENHA_MIN} caracteres.")
    AESGCM = _cripto()
    bruto = gzip.compress(json.dumps(perfil, ensure_ascii=False, default=float).encode("utf-8"), 6)
    sal, nonce = os.urandom(16), os.urandom(12)
    cab = MAGIA + sal + nonce
    return cab + AESGCM(_chave(senha, sal)).encrypt(nonce, bruto, cab)


def decifrar(blob: bytes, senha: str) -> dict:
    if not blob.startswith(MAGIA) or len(blob) < len(MAGIA) + 16 + 12 + 16:
        raise PerfilErro("Este arquivo não é um perfil do CS2 Coach.")
    AESGCM = _cripto()
    i = len(MAGIA)
    sal, nonce, cab = blob[i:i + 16], blob[i + 16:i + 28], blob[:i + 28]
    try:
        bruto = AESGCM(_chave(senha or "", sal)).decrypt(nonce, blob[i + 28:], cab)
    except Exception as exc:
        raise PerfilErro("Senha incorreta, ou o arquivo está danificado.") from exc
    try:
        d = zlib.decompressobj(31)
        texto = d.decompress(bruto, MAX_DESCOMPRIMIDO)
        if d.unconsumed_tail:
            raise PerfilErro("Arquivo grande demais.")
        perfil = json.loads(texto.decode("utf-8"))
    except PerfilErro:
        raise
    except Exception as exc:
        raise PerfilErro("O conteúdo do arquivo está danificado.") from exc
    if not isinstance(perfil, dict) or perfil.get("formato") != VERSAO_FORMATO:
        raise PerfilErro("Este perfil é de uma versão que este programa não entende. Atualize o CS2 Coach.")
    return perfil


# --------------------------------------------------------------------------
# Importar (junta, nunca apaga nem sobrescreve o que ja existe)
# --------------------------------------------------------------------------
def _num(v, padrao=None):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else padrao


def _txt(v, limite=200000):
    return v if isinstance(v, str) and len(v) <= limite else None


def _json_ok(v):
    t = _txt(v, 50_000_000)
    if t is None:
        return None
    try:
        json.loads(t)
    except ValueError:
        return None
    return t


PLACEHOLDER_HTML = ("<!doctype html><meta charset='utf-8'><body style='font-family:Segoe UI,sans-serif;padding:24px'>"
                    "<h2>Relatório completo indisponível</h2><p>Esta partida veio de um perfil portátil, que guarda só o resumo. "
                    "Para ver o relatório em HTML, analise a demo de novo neste computador.</p>")


def importar(perfil: dict) -> dict:
    novas = ja = ignoradas = 0
    with armazem._db() as con:
        for p in perfil.get("partidas") or []:
            if not isinstance(p, dict):
                continue
            h, sid = _txt(p.get("hash"), 128), _txt(p.get("steamid"), 20)
            res, dic, fort, hist = _json_ok(p.get("resultado_json")), _json_ok(p.get("dicas_json")), _json_ok(p.get("fortes_json")), _json_ok(p.get("hist_json"))
            if not h or not sid or not sid.isdigit() or res is None:
                ignoradas += 1
                continue
            if con.execute("SELECT 1 FROM partidas WHERE hash=? AND steamid=?", (h, sid)).fetchone():
                ja += 1
                continue
            cur = con.execute(
                "INSERT INTO partidas(hash, steamid, demo, mapa, jogador, data_demo, analisado_em, rounds, kills, mortes, assistencias,"
                " kd, adr, hs, resultado_json, dicas_json, fortes_json, hist_json, relatorio_html) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (h, sid, _txt(p.get("demo"), 300), _txt(p.get("mapa"), 80), _txt(p.get("jogador"), 80), _txt(p.get("data_demo"), 40),
                 _txt(p.get("analisado_em"), 40), _num(p.get("rounds")), _num(p.get("kills")), _num(p.get("mortes")),
                 _num(p.get("assistencias")), _num(p.get("kd")), _num(p.get("adr")), _num(p.get("hs")),
                 res, dic or "[]", fort or "[]", hist or "{}", PLACEHOLDER_HTML))
            for a in (p.get("armas") or [])[:200]:
                if isinstance(a, dict) and _txt(a.get("arma"), 80):
                    con.execute(
                        "INSERT OR IGNORE INTO armas_partida(partida_id, arma, nome, tipo, classe, tiros, tiros_com_acerto, acertos, dano,"
                        " kills, hs_kills, hs_acertos, dist_media) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (cur.lastrowid, a["arma"], _txt(a.get("nome"), 80), _txt(a.get("tipo"), 40), _txt(a.get("classe"), 40),
                         _num(a.get("tiros"), 0), _num(a.get("tiros_com_acerto"), 0), _num(a.get("acertos"), 0), _num(a.get("dano"), 0),
                         _num(a.get("kills"), 0), _num(a.get("hs_kills"), 0), _num(a.get("hs_acertos"), 0), _num(a.get("dist_media"))))
            novas += 1
        sess = 0
        for s in perfil.get("sessoes") or []:
            if not isinstance(s, dict) or not _txt(s.get("arquivo"), 300) or _json_ok(s.get("json")) is None:
                continue
            cur = con.execute(
                "INSERT OR IGNORE INTO sessoes(arquivo, mapa, modo, modo_nome, iniciado, kills, mortes, json) VALUES(?,?,?,?,?,?,?,?)",
                (s["arquivo"], _txt(s.get("mapa"), 80), _txt(s.get("modo"), 40), _txt(s.get("modo_nome"), 80), _txt(s.get("iniciado"), 40),
                 _num(s.get("kills")), _num(s.get("mortes")), s["json"]))
            sess += cur.rowcount
    # ajustes: so preenche o que ainda nao existe neste PC
    atuais = armazem.ajustes_todos()
    aj = 0
    for k, v in (perfil.get("ajustes") or {}).items():
        if k in AJUSTES_PORTATEIS and isinstance(v, str) and len(v) < 200000 and not atuais.get(k):
            armazem.ajuste_set(k, v)
            aj += 1
    # amigos: uniao (o link de troca nunca viaja)
    try:
        locais = json.loads(armazem.ajuste_get("amigos_inv") or "[]")
        locais = locais if isinstance(locais, list) else []
    except ValueError:
        locais = []
    ids = {a.get("sid") for a in locais if isinstance(a, dict)}
    am = 0
    for a in perfil.get("amigos") or []:
        if isinstance(a, dict) and re.fullmatch(r"\d{17}", str(a.get("sid", ""))) and a["sid"] not in ids:
            locais.append({"sid": a["sid"], "nome": str(a.get("nome", ""))[:40], "troca": ""})
            am += 1
    if am:
        armazem.ajuste_set("amigos_inv", json.dumps(locais, ensure_ascii=False))
    try:
        armazem.vincular_sessoes()
    except Exception:
        pass
    return {"partidas_novas": novas, "partidas_ja_existiam": ja, "partidas_ignoradas": ignoradas, "sessoes": sess,
            "ajustes": aj, "amigos": am}
