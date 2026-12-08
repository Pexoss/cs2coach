"""Inventario de skins do CS2 (somente leitura, sem login).

Le o inventario PUBLICO pelo endereco da comunidade Steam e estima o valor com os precos do Mercado da Steam.
Nunca pede senha, cookie ou chave: se o inventario estiver privado, avisa e pronto.
Tudo fica em cache local (pasta de dados) para respeitar os limites da Steam.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import armazem

TTL_INVENTARIO = 15 * 60          # segundos: nao refaz a consulta antes disso (a Steam limita bastante)
TTL_PRECO = 12 * 3600
PAUSA_PRECO = 3.4                 # a Steam aceita ~20 consultas de preco por minuto
MOEDA = 7                         # 7 = real brasileiro

_lock = threading.RLock()
_estado: dict = {}                # steamid -> {"itens", "quando", "erro", "total_bruto"}
_precos: dict | None = None
_preco_ativo = False
_preco_aviso = ""


def _base() -> str:
    return (os.environ.get("CS2COACH_STEAM") or "https://steamcommunity.com").rstrip("/")


def _cdn() -> str:
    return (os.environ.get("CS2COACH_STEAM_IMG") or "https://community.cloudflare.steamstatic.com").rstrip("/")


def _get(url: str, timeout=15) -> tuple[int, bytes]:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 CS2Coach", "Accept-Language": "pt-BR,pt;q=0.9"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, b""
    except Exception:
        return 0, b""


# --------------------------------------------------------------------------
# SteamID a partir do que o usuario colar (ID, link do perfil, nome personalizado)
# --------------------------------------------------------------------------
def achar_steamid(texto: str) -> str | None:
    t = (texto or "").strip()
    m = re.search(r"\b(7656119\d{10})\b", t)
    if m:
        return m.group(1)
    m = re.search(r"steamcommunity\.com/id/([A-Za-z0-9_\-]{2,64})", t) or (re.fullmatch(r"([A-Za-z0-9_\-]{2,64})", t) if t else None)
    if m:
        cod, corpo = _get(f"{_base()}/id/{urllib.parse.quote(m.group(1))}/?xml=1")
        mm = re.search(rb"<steamID64>(\d{17})</steamID64>", corpo or b"")
        if cod == 200 and mm:
            return mm.group(1).decode()
    return None


def link_de_troca_valido(url: str) -> str:
    """Aceita so o link oficial de troca da Steam (partner + token)."""
    u = (url or "").strip()
    return u if re.fullmatch(r"https://steamcommunity\.com/tradeoffer/new/\?partner=\d+&token=[A-Za-z0-9_\-]+", u) else ""


# --------------------------------------------------------------------------
# Inventario
# --------------------------------------------------------------------------
def _arquivo(sid: str) -> Path:
    return armazem.PASTA_DADOS / f"inventario_{sid}.json"


def _ler_cache(sid: str) -> dict | None:
    try:
        return json.loads(_arquivo(sid).read_text("utf-8"))
    except (OSError, ValueError):
        return None


def _converter(bruto: dict) -> list[dict]:
    desc = {}
    for d in bruto.get("descriptions") or []:
        desc[(str(d.get("classid")), str(d.get("instanceid", "0")))] = d
    agrupado: dict = {}
    for a in bruto.get("assets") or []:
        d = desc.get((str(a.get("classid")), str(a.get("instanceid", "0"))))
        if not d:
            continue
        nome = str(d.get("market_hash_name") or d.get("name") or "?")
        qtd = int(str(a.get("amount", "1")) or 1)
        g = agrupado.get(nome)
        if g:
            g["qtd"] += qtd
            continue
        tags = {t.get("category"): t.get("localized_tag_name") for t in d.get("tags") or [] if isinstance(t, dict)}
        agrupado[nome] = {
            "nome": nome, "exibir": str(d.get("name") or nome), "tipo": str(d.get("type") or ""),
            "cor": re.sub(r"[^0-9A-Fa-f]", "", str(d.get("name_color") or ""))[:6],
            "icone": str(d.get("icon_url") or ""), "qtd": qtd,
            "negociavel": bool(d.get("tradable")), "vendavel": bool(d.get("marketable")),
            "raridade": tags.get("Rarity") or "", "categoria": tags.get("Type") or "", "desgaste": tags.get("Exterior") or "",
        }
    return list(agrupado.values())


def consultar(sid: str, forcar=False) -> dict:
    """Retorna {"itens", "quando", "erro", "total_bruto", "do_cache"}. Respeita o tempo minimo entre consultas."""
    with _lock:
        est = _estado.get(sid)
        if est is None:
            c = _ler_cache(sid)
            est = _estado[sid] = ({"itens": c.get("itens", []), "quando": c.get("quando", 0), "erro": None,
                                   "total_bruto": c.get("total_bruto", 0)} if c else
                                  {"itens": [], "quando": 0, "erro": None, "total_bruto": 0})
        if est["quando"] and not forcar and time.time() - est["quando"] < TTL_INVENTARIO:
            return dict(est, do_cache=True)
        if forcar and est.get("tentativa") and time.time() - est["tentativa"] < 20:
            return dict(est, do_cache=True)
        est["tentativa"] = time.time()

    bruto = {"assets": [], "descriptions": []}
    inicio, erro, paginas = None, None, 0
    while paginas < 12:
        url = f"{_base()}/inventory/{sid}/730/2?l=brazilian&count=1000" + (f"&start_assetid={inicio}" if inicio else "")
        cod, corpo = _get(url, 25)
        if cod == 403 or cod == 401:
            erro = "Este inventário está privado. Em Steam → Perfil → Editar perfil → Configurações de privacidade, deixe o inventário como Público."
            break
        if cod == 429:
            erro = "A Steam pediu para esperar um pouco (muitas consultas). Tente de novo em alguns minutos."
            break
        if cod == 0:
            erro = "Não consegui falar com a Steam. Confira a internet e tente de novo."
            break
        try:
            d = json.loads(corpo.decode("utf-8", "replace"))
        except ValueError:
            d = None
        if not isinstance(d, dict) or not d.get("success", True) and not d.get("assets"):
            erro = ("Este inventário está vazio ou privado." if cod in (200, 500) else f"A Steam respondeu com erro {cod}.")
            break
        bruto["assets"] += d.get("assets") or []
        bruto["descriptions"] += d.get("descriptions") or []
        paginas += 1
        if d.get("more_items") and d.get("last_assetid"):
            inicio = d["last_assetid"]
            time.sleep(1.2)
        else:
            break

    with _lock:
        est = _estado[sid]
        if erro and not bruto["assets"]:
            est["erro"] = erro
            return dict(est, do_cache=False)
        est["erro"] = erro if erro else None     # erro no meio: mostra o que deu para ler
        est["itens"] = _converter(bruto)
        est["total_bruto"] = len(bruto["assets"])
        est["quando"] = time.time()
        try:
            _arquivo(sid).write_text(json.dumps({"itens": est["itens"], "quando": est["quando"],
                                                  "total_bruto": est["total_bruto"]}, ensure_ascii=False), "utf-8")
        except OSError:
            pass
        return dict(est, do_cache=False)


# --------------------------------------------------------------------------
# Precos
# --------------------------------------------------------------------------
def _carregar_precos() -> dict:
    global _precos
    with _lock:
        if _precos is None:
            try:
                _precos = json.loads((armazem.PASTA_DADOS / "precos_skins.json").read_text("utf-8"))
                if not isinstance(_precos, dict):
                    _precos = {}
            except (OSError, ValueError):
                _precos = {}
        return _precos


def _salvar_precos() -> None:
    try:
        (armazem.PASTA_DADOS / "precos_skins.json").write_text(json.dumps(_carregar_precos(), ensure_ascii=False), "utf-8")
    except OSError:
        pass


def _numero_brl(txt: str) -> float | None:
    s = re.sub(r"[^\d,.]", "", txt or "")
    if not s:
        return None
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def preco_de(nome: str) -> float | None:
    p = _carregar_precos().get(nome)
    return p[0] if p and p[0] is not None else None


def _buscar_precos(nomes: list[str]) -> None:
    global _preco_ativo, _preco_aviso
    try:
        for nome in nomes:
            url = (f"{_base()}/market/priceoverview/?appid=730&currency={MOEDA}&market_hash_name={urllib.parse.quote(nome)}")
            cod, corpo = _get(url, 15)
            if cod == 429:
                _preco_aviso = "A Steam limitou as consultas de preço; continuo mais tarde."
                return
            if cod == 0:
                _preco_aviso = "Sem conexão com a Steam para buscar preços."
                return
            valor = None
            try:
                d = json.loads(corpo.decode("utf-8", "replace")) if cod == 200 else {}
                valor = _numero_brl(d.get("lowest_price") or d.get("median_price") or "") if isinstance(d, dict) else None
            except ValueError:
                pass
            with _lock:
                _carregar_precos()[nome] = [valor, time.time()]
                _salvar_precos()
            time.sleep(PAUSA_PRECO)
        _preco_aviso = ""
    finally:
        with _lock:
            _preco_ativo = False


def completar_precos(itens: list[dict]) -> int:
    """Dispara (se preciso) a busca de precos que faltam. Retorna quantos ainda faltam."""
    global _preco_ativo
    agora = time.time()
    precos = _carregar_precos()
    faltam = [i["nome"] for i in itens if i["vendavel"] and (i["nome"] not in precos or agora - precos[i["nome"]][1] > TTL_PRECO)]
    with _lock:
        if faltam and not _preco_ativo:
            _preco_ativo = True
            threading.Thread(target=_buscar_precos, args=(faltam[:300],), daemon=True).start()
    return len(faltam)


def buscando_precos() -> tuple[bool, str]:
    with _lock:
        return _preco_ativo, _preco_aviso


def url_icone(icone: str, tam=96) -> str:
    return f"{_cdn()}/economy/image/{urllib.parse.quote(icone, safe='-_')}/{tam}fx{tam}f" if icone else ""


# --------------------------------------------------------------------------
# Amigos (so o SteamID, um apelido e, se quiser, o link de troca dele)
# --------------------------------------------------------------------------
def amigos() -> list[dict]:
    try:
        l = json.loads(armazem.ajuste_get("amigos_inv") or "[]")
        return [a for a in l if isinstance(a, dict) and re.fullmatch(r"\d{17}", str(a.get("sid", "")))]
    except ValueError:
        return []


def salvar_amigos(lista: list[dict]) -> None:
    armazem.ajuste_set("amigos_inv", json.dumps(lista, ensure_ascii=False))


# --------------------------------------------------------------------------
# Historico do valor (um ponto por dia, so quando todos os precos ja foram consultados)
# --------------------------------------------------------------------------
def registrar_valor(sid: str, total: float) -> None:
    arq = armazem.PASTA_DADOS / f"inventario_hist_{sid}.json"
    hoje = time.strftime("%Y-%m-%d")
    try:
        h = json.loads(arq.read_text("utf-8"))
        h = h if isinstance(h, list) else []
    except (OSError, ValueError):
        h = []
    h = [p for p in h if isinstance(p, list) and len(p) == 2 and p[0] != hoje] + [[hoje, round(total, 2)]]
    try:
        arq.write_text(json.dumps(h[-400:]), "utf-8")
    except OSError:
        pass


def historico(sid: str) -> list:
    try:
        h = json.loads((armazem.PASTA_DADOS / f"inventario_hist_{sid}.json").read_text("utf-8"))
        return [(str(a), float(b)) for a, b in h if isinstance(h, list)]
    except (OSError, ValueError, TypeError):
        return []


# Ordem de raridade pela cor do item (independe do idioma)
RANK_COR = {"b0c3d9": 1, "5e98d9": 2, "4b69ff": 3, "8847ff": 4, "d32ce6": 5, "eb4b4b": 6, "e4ae39": 7}


def e_stattrak(nome: str) -> bool:
    return "StatTrak" in nome


def e_souvenir(nome: str) -> bool:
    return nome.startswith("Souvenir ")
