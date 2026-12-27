# -*- coding: utf-8 -*-
"""Funcoes de apoio do Hub (formatacao, selos, blocos de HTML e calculos do mapa de calor). Saiu do hub.py para ele ficar menor."""
from __future__ import annotations

import html
import json
import re
from datetime import datetime
from pathlib import Path
import armas as armas_mod  # noqa: E402
import armazem  # noqa: E402
import config_cs  # noqa: E402
import metricas as metricas_mod  # noqa: E402
import posicionamento
import sites as sites_mod
import economia_util
import replay as replay_mod
from textos import AJUDA_PAGINAS, NAV, NAV_RODAPE  # noqa: E402


esc = html.escape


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


def _paleta_html():
    itens = [[h, n, AJUDA_PAGINAS.get(h, "")] for h, n in NAV + NAV_RODAPE]
    itens.append(["/glossario", "Glossário", "O que significa cada termo e número"])
    dados = json.dumps(itens, ensure_ascii=False).replace("</", "<\\/")
    return (f"<div id='pal' role='dialog' aria-modal='true' aria-label='Ir para...'><div class='cx'>"
            "<input type='text' placeholder='Ir para… (digite o nome de uma página)' aria-label='Buscar página'><ul></ul></div></div>"
            f"<script>PAL={dados}</script>")


def _semaforo(chave, v):
    """(classe, texto curto) para K/D, ADR e HS. Limites aproximados, so para orientar."""
    if v is None:
        return "", ""
    lim = {"kd": (1.1, 0.9, ""), "adr": (85, 70, ""), "hs": (45, 35, "")}[chave]
    cls = "bom" if v >= lim[0] else "ok" if v >= lim[1] else "ruim"
    return cls, {"bom": "bom", "ok": "na média", "ruim": "abaixo do ideal"}[cls]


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


def _bloco_dinheiro(eco):
    """Ideias de compra e rounds que o equipamento/posicao poderiam ter virado."""
    din = economia_util.analise_dinheiro(eco)
    if not din:
        return ""
    if not din["tem_dados"]:
        return ("<p class='nota'>Para ver ideias de compra e rounds que poderiam ser ganhos, use “Reanalisar” "
                "nesta partida (os dados de equipamento são novos).</p>")
    out = ""
    c = din["contra"]
    rot = {"cheia_vs_eco": "Sua compra cheia contra inimigos de eco", "cheia_vs_cheia": "Compra cheia dos dois lados",
           "force_vs_cheia": "Seu force contra compra cheia", "eco_vs_cheia": "Seu eco contra compra cheia"}
    cel = "".join(f"<div class='card'><b>{fmt(v['pct'])}</b><span>{rot[k]}</span><em>{v['vitorias']} de {v['rounds']} rounds</em></div>"
                  for k, v in c.items() if v["rounds"])
    if cel:
        out += f"<h3>Como cada tipo de compra rendeu</h3><div class='cards'>{cel}</div>"
    if din["ideias"]:
        itens = "".join(f"<li><b>{esc(i['titulo'])}</b> — {esc(i['texto'])}</li>" for i in din["ideias"][:10])
        out += f"<h3>Compras mais inteligentes</h3><ul class='alerta-lista'>{itens}</ul>"
    else:
        out += "<p class='nota'>Suas compras estiveram bem montadas: nenhuma sobra grande nem falta de colete ou granada.</p>"
    if din["ganhaveis"]:
        itens = "".join(f"<li><b>Round {g['round']} ({g['lado']})</b> — " + "; ".join(esc(f) for f in g["fatores"]) + ".</li>"
                        for g in din["ganhaveis"][:8])
        out += ("<h3>Rounds que poderiam ser seus</h3><ul class='alerta-lista'>" + itens + "</ul>"
                "<p class='nota'>São derrotas em que havia vantagem de equipamento, inimigos de eco ou você perdeu a arma cedo. "
                "Valores de compra são aproximados.</p>")
    return out


def sites_do_mapa(mapa, rs):
    """{'A': {x, y, n}, 'B': ...} dos plants nos replays dessas partidas (so o que ja foi jogado)."""
    ids = tuple(sorted(r["id"] for r in rs[-30:]))
    chave = (mapa, ids)
    if chave not in sites_mod._CACHE:
        if len(sites_mod._CACHE) > 40:
            sites_mod._CACHE.clear()
        try:
            reps = posicionamento.carregar(rs, 30)
            sites_mod._CACHE[chave] = {**sites_mod.locais(reps), **sites_mod.bases(reps)}
        except Exception:
            sites_mod._CACHE[chave] = {}
    return sites_mod._CACHE[chave]


def svg_sites(sts, X, Y, k=1.0):
    """Marcadores dos bombsites A e B no mapa (X e Y convertem coordenadas do jogo em pixels)."""
    out = ""
    for letra, d in sorted((sts or {}).items()):
        cx, cy = X(d["x"]), Y(d["y"])
        if letra in ("T", "CT"):
            cor = "#f08a24" if letra == "T" else "#4b8bf5"
            raio = abs(X(d["x"] + d["r"]) - cx)
            out += (f'<g><circle cx="{cx:.1f}" cy="{cy:.1f}" r="{raio:.0f}" fill="{cor}" fill-opacity=".18" stroke="{cor}" stroke-width="{3 * k:.0f}" '
                    f'stroke-dasharray="{10 * k:.0f} {6 * k:.0f}"/>'
                    f'<text x="{cx:.1f}" y="{cy + 6 * k:.1f}" text-anchor="middle" font-size="{18 * k:.0f}" font-weight="800" fill="#fff" '
                    f'stroke="#111" stroke-width="{4 * k:.0f}" paint-order="stroke">Base {letra}</text>'
                    f'<title>Onde o {letra} nasce ({d["n"]} posições iniciais nos seus replays)</title></g>')
            continue
        out += (f'<g><circle cx="{cx:.1f}" cy="{cy:.1f}" r="{20 * k:.0f}" fill="#fcc84a" fill-opacity=".85" stroke="#1a1a1a" stroke-width="{2 * k:.0f}"/>'
                f'<text x="{cx:.1f}" y="{cy + 7 * k:.1f}" text-anchor="middle" font-size="{22 * k:.0f}" font-weight="800" fill="#1a1a1a">{letra}</text>'
                f'<title>Bomb {letra} · {d["n"]} plant(s) nos seus replays</title></g>')
    return out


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
    din_html = _bloco_dinheiro(eco)
    return ("<h2>Economia</h2>" + cards + din_html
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


def _vel_txt(v):
    if v is None:
        return ""
    return "parado" if v < 40 else "andando" if v < 110 else "correndo"


def _nota_html(nota):
    if nota is None:
        return "<span class='sub'>—</span>"
    cor = "#3ddc97" if nota >= 66 else "#ff6b6b" if nota <= 33 else "#ffb84c"
    return f"<b>{nota}</b> {barra(nota, cor)}"


def _proj_radar(info):
    """Funcoes que levam coordenadas do jogo para pixels do radar (imagem quadrada)."""
    f = (info.get("largura") or 1024) / 1024.0
    return (lambda x: (x - info["pos_x"]) / info["scale"] * f), (lambda y: (info["pos_y"] - y) / info["scale"] * f)


def _nome_arma(a):
    return armas_mod.nome_arma(armas_mod.norm_arma(a))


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
            if modo == "eu":
                for t, lin in rd.get("f", []):
                    if not faixa[0] <= t < faixa[1]:
                        continue
                    for i, x, y, _yaw, hp in lin:
                        if hp > 0 and i == eu:
                            pts.append((x, y))
            else:
                for e in rd.get("ev", []):
                    if e.get("k") != "kill" or not faixa[0] <= e["t"] < faixa[1]:
                        continue
                    if modo == "minhas_mortes" and e.get("v") == eu and e.get("vx") is not None:
                        pts.append((e["vx"], e["vy"]))                  # onde voce estava ao morrer
                    elif modo == "inimigos_me_matam" and e.get("v") == eu and e.get("ax") is not None:
                        pts.append((e["ax"], e["ay"]))                  # onde estava quem te matou
                    elif modo == "minhas_kills" and e.get("a") == eu and e.get("v") != eu and e.get("ax") is not None:
                        pts.append((e["ax"], e["ay"]))                  # onde voce estava ao matar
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


def bloco_posicionamento(rs, n_max, lado_sel, bounds, titulo="Seu posicionamento, por lado"):
    """Achados de posicionamento (so voce e como os inimigos te afetam) para T e CT. Devolve (html, marcas).
    marcas = [(lado, x, y, rotulo)] para desenhar aneis no mapa. bounds = (minx, miny, cw, ch) da grade 8x8."""
    replays = posicionamento.carregar(rs, n_max)
    if not replays:
        return "", []
    fatos = posicionamento.coletar(replays, lado_sel)
    html, marcas = "", []
    for lado in posicionamento.LADOS:
        if not fatos[lado]["rounds"]:
            continue
        ach = posicionamento.achados(fatos, bounds, lado)
        itens = ""
        for a in ach:
            if a["tipo"] == "resumo":
                continue
            itens += f"<li><b>{esc(a['titulo'])}.</b> {a['texto']}</li>"
            if a["marca"] and a["marca"][0] is not None:
                marcas.append((lado, *a["marca"]))
        resumo = next((a["texto"] for a in ach if a["tipo"] == "resumo"), "")
        cor = "#ff9f1a" if lado == "T" else "#4da3ff"
        html += (f"<div class='card' style='margin:10px 0;border-left:4px solid {cor}'><h3 style='margin-top:0'>{posicionamento.ROTULO[lado]}</h3>"
                 f"<p class='sub'>{resumo}</p>" + (f"<ul class='alerta-lista'>{itens}</ul>" if itens else "") + "</div>")
    if not html:
        return "", []
    return (f"<h2>{esc(titulo)}</h2>" + html
            + "<p class='nota'>Só entram você e os inimigos que te enfrentam. As zonas são as da grade do mapa (letra = coluna, número = linha, "
              "1 embaixo). Com poucas partidas os padrões ainda podem ser coincidência: vale mais a partir de umas 10.</p>"), marcas


def _zona(x, y, minx, miny, cw, ch, n=8):
    c = min(n - 1, max(0, int((x - minx) / cw)))
    r = min(n - 1, max(0, int((y - miny) / ch)))
    return c, r


def tipo_de_duelo_hub(m):
    """Partidas analisadas antes do campo 'tipo' existir: calcula o rotulo aqui."""
    if m.get("abertura"):
        return "Abertura de round"
    if m.get("fora_visao"):
        return "Por trás/lado (fora da mira)"
    d = m.get("dist") or 0
    return "Longa distância" if d >= 25 else "Curta distância" if d < 8 else "Média distância"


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


def _brl(v):
    return "R$ " + f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _num_q(txt):
    try:
        return float(str(txt).replace(",", ".")) if str(txt).strip() else None
    except ValueError:
        return None


def _numeros(v):
    return tuple(int(x) for x in re.findall(r"\d+", str(v))[:4]) or (0,)


def _tpk(s):
    d = s["dados"]
    k = d.get("kills") or 0
    tiros = d.get("tiros_total") or sum((v.get("tiros") or 0) for v in (d.get("por_arma") or {}).values())
    return (tiros / k) if k >= 5 and tiros else None


def _cauda(arq, n):
    try:
        linhas = Path(arq).read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(linhas[-n:]) or "(vazio)"
    except OSError:
        return "(não existe)"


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




def escopo():
    """SteamID usado nos filtros (cai para 'todos' se o ID salvo nao tem partidas)."""
    sid = steam_do_usuario()
    if sid and armazem.listar_partidas(steamid=sid, limite=1):
        return sid
    return None


def steam_do_usuario():
    return armazem.ajuste_get("meu_steamid") or config_cs.detectar_steamid()


def _meta_carregar():
    try:
        m = json.loads(armazem.ajuste_get("meta_pessoal") or "null")
    except ValueError:
        return None
    return m if isinstance(m, dict) and m.get("metrica") in metricas_mod.METRICAS else None


