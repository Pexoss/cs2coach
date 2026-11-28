# -*- coding: utf-8 -*-
"""
Imagens dos mapas (radar) para o "Mapa de mortes".

O programa NAO traz imagem de mapa nenhuma. Ele procura no seu proprio jogo (arquivo pak01_dir.vpk, na pasta
...\\Counter-Strike Global Offensive\\game\\csgo) a imagem do radar de cada mapa e a posicao dela no mundo
(resource/overviews/<mapa>.txt), converte para PNG e guarda so no seu PC, na pasta de dados (radares).

Se voce preferir, pode colocar a sua propria imagem em  <pasta de dados>\\radares\\<mapa>.png  junto de
<mapa>.txt com as linhas  pos_x, pos_y e scale  (o mesmo formato do jogo).
Tudo aqui e "melhor esforco": se algo falhar, o mapa de pontos continua funcionando e o motivo aparece na pagina.
"""
from __future__ import annotations

import io
import json
import re
import struct
import threading
from pathlib import Path

_LOCK = threading.Lock()
STATUS = {"rodando": False, "diag": [], "quando": None}


def _diag(msg):
    STATUS["diag"].append(str(msg))


# --------------------------------------------------------------------------
# VPK (formato de pacote da Valve, versao 1 e 2)
# --------------------------------------------------------------------------
def _cstr(buf: bytes, pos: int):
    fim = buf.index(b"\0", pos)
    return buf[pos:fim].decode("utf-8", "replace"), fim + 1


def ler_indice_vpk(caminho: Path, filtro) -> dict:
    """{caminho_interno: dict(arquivo, offset, tamanho, preload)} so das entradas em que filtro(caminho) e verdadeiro."""
    with open(caminho, "rb") as f:
        cab = f.read(28)
        assinatura, versao = struct.unpack_from("<II", cab, 0)
        if assinatura != 0x55AA1234:
            raise ValueError("não é um arquivo VPK")
        if versao == 2:
            tam_arvore = struct.unpack_from("<I", cab, 8)[0]
            inicio_arvore, tam_cab = 28, 28
        elif versao == 1:
            tam_arvore = struct.unpack_from("<I", cab, 8)[0]
            inicio_arvore, tam_cab = 12, 12
        else:
            raise ValueError(f"versão de VPK não suportada: {versao}")
        f.seek(inicio_arvore)
        arvore = f.read(tam_arvore)
    base_dados = tam_cab + tam_arvore
    saida, pos = {}, 0
    while True:
        ext, pos = _cstr(arvore, pos)
        if not ext:
            break
        while True:
            pasta, pos = _cstr(arvore, pos)
            if not pasta:
                break
            while True:
                nome, pos = _cstr(arvore, pos)
                if not nome:
                    break
                crc, pre, idx, off, tam, term = struct.unpack_from("<IHHIIH", arvore, pos)
                pos += 18
                preload = arvore[pos:pos + pre]
                pos += pre
                p = (f"{pasta}/" if pasta != " " else "") + f"{nome}.{ext}" if ext != " " else (f"{pasta}/" if pasta != " " else "") + nome
                if filtro(p):
                    if idx == 0x7FFF:
                        arq, off = caminho, off + base_dados
                    else:
                        arq = caminho.with_name(caminho.name.replace("_dir.vpk", f"_{idx:03d}.vpk"))
                    saida[p] = {"arquivo": arq, "offset": off, "tamanho": tam, "preload": preload}
    return saida


def ler_entrada(ent: dict) -> bytes:
    with open(ent["arquivo"], "rb") as f:
        f.seek(ent["offset"])
        return ent["preload"] + f.read(ent["tamanho"])


# --------------------------------------------------------------------------
# LZ4 (bloco) em Python puro, para texturas com mipmaps comprimidos
# --------------------------------------------------------------------------
def lz4_bloco(dados: bytes, tam_saida: int) -> bytes:
    saida = bytearray()
    i, n = 0, len(dados)
    while i < n:
        token = dados[i]
        i += 1
        lit = token >> 4
        if lit == 15:
            while True:
                b = dados[i]
                i += 1
                lit += b
                if b != 255:
                    break
        saida += dados[i:i + lit]
        i += lit
        if i >= n:
            break
        desloc = dados[i] | (dados[i + 1] << 8)
        i += 2
        tam = token & 15
        if tam == 15:
            while True:
                b = dados[i]
                i += 1
                tam += b
                if b != 255:
                    break
        tam += 4
        ini = len(saida) - desloc
        if desloc <= 0 or ini < 0:
            raise ValueError("LZ4 inválido")
        for k in range(tam):          # pode se sobrepor, entao byte a byte
            saida.append(saida[ini + k])
    if len(saida) != tam_saida:
        raise ValueError(f"LZ4 deu {len(saida)} bytes em vez de {tam_saida}")
    return bytes(saida)


# --------------------------------------------------------------------------
# Textura do Source 2 (.vtex_c) -> imagem
# --------------------------------------------------------------------------
FORMATOS = {1: "DXT1", 2: "DXT5", 3: "I8", 4: "RGBA8888", 15: "JPEG", 16: "PNG", 17: "JPEG", 18: "PNG", 20: "BC7",
            21: "ATI2N", 22: "IA88", 27: "ATI1N", 28: "BGRA8888"}


def _tam_mip(fmt, w, h):
    bw, bh = (w + 3) // 4, (h + 3) // 4
    if fmt == "DXT1" or fmt == "ATI1N":
        return bw * bh * 8
    if fmt in ("DXT5", "BC7", "ATI2N"):
        return bw * bh * 16
    if fmt in ("RGBA8888", "BGRA8888"):
        return w * h * 4
    if fmt == "I8":
        return w * h
    if fmt == "IA88":
        return w * h * 2
    return None


def _dds(w, h, fmt, dados):
    """Embrulha os blocos comprimidos num cabecalho DDS para o Pillow decodificar."""
    flags = 0x1 | 0x2 | 0x4 | 0x1000 | 0x80000
    cab = bytearray(b"DDS " + struct.pack("<7I", 124, flags, h, w, len(dados), 0, 1) + b"\0" * 44)
    fourcc = {"DXT1": b"DXT1", "DXT5": b"DXT5", "ATI2N": b"ATI2", "ATI1N": b"ATI1"}.get(fmt, b"DX10")
    cab += struct.pack("<II4s5I", 32, 0x4, fourcc, 0, 0, 0, 0, 0) + struct.pack("<5I", 0x1000, 0, 0, 0, 0)
    if fourcc == b"DX10":
        cab += struct.pack("<5I", 98, 3, 0, 1, 0)         # DXGI_FORMAT_BC7_UNORM, texture 2D
    return bytes(cab) + dados


def decodificar_vtex(b: bytes):
    """Devolve (PIL.Image RGBA, texto-diagnostico)."""
    from PIL import Image
    if len(b) < 16:
        raise ValueError("arquivo de textura pequeno demais")
    tam_arq, ver_cab, ver, off_blocos, n_blocos = struct.unpack_from("<IHHII", b, 0)
    pos_tab = 8 + off_blocos
    data_off = data_tam = None
    for i in range(n_blocos):
        p = pos_tab + i * 12
        tipo = b[p:p + 4]
        off, tam = struct.unpack_from("<II", b, p + 4)
        if tipo == b"DATA":
            data_off, data_tam = p + 4 + off, tam
    if data_off is None:
        raise ValueError("bloco DATA não encontrado")
    d = data_off
    versao, flags = struct.unpack_from("<HH", b, d)
    w, h, prof = struct.unpack_from("<HHH", b, d + 20)
    fmt_id, n_mips = b[d + 26], b[d + 27]
    off_extra, n_extra = struct.unpack_from("<II", b, d + 32)
    fmt = FORMATOS.get(fmt_id)
    if fmt is None:
        raise ValueError(f"formato de textura {fmt_id} não suportado")
    comprimidos, tam_comp = False, []
    if n_extra:
        base = d + 32 + off_extra
        for i in range(n_extra):
            p = base + i * 12
            tipo, off, tam = struct.unpack_from("<III", b, p)
            if tipo == 4:                                  # tamanhos dos mipmaps comprimidos
                q = p + 4 + off
                flag, _, n = struct.unpack_from("<III", b, q)
                comprimidos = flag == 1
                tam_comp = list(struct.unpack_from(f"<{n}I", b, q + 12))
    diag = f"{fmt} {w}x{h}, {n_mips} mipmaps, comprimida={comprimidos}"
    # dados: do menor mipmap para o maior, logo depois do bloco DATA
    pos = data_off + data_tam
    tamanhos = []
    for j in range(n_mips):
        mw, mh = max(1, w >> j), max(1, h >> j)
        tamanhos.append(_tam_mip(fmt, mw, mh))
    bruto = None
    for j in range(n_mips - 1, -1, -1):
        mw, mh = max(1, w >> j), max(1, h >> j)
        un = tamanhos[j]
        if comprimidos and tam_comp:
            c = tam_comp[j]
            pedaco = b[pos:pos + c]
            pos += c
            if j == 0:
                bruto = pedaco if (un is None or c == un) else lz4_bloco(pedaco, un)
        else:
            if un is None:                                  # PNG/JPEG: o arquivo inteiro
                bruto = b[pos:]
                break
            pedaco = b[pos:pos + un]
            pos += un
            if j == 0:
                bruto = pedaco
    if bruto is None:
        raise ValueError("não consegui separar o maior mipmap")
    if fmt in ("PNG", "JPEG"):
        im = Image.open(io.BytesIO(bruto)).convert("RGBA")
    elif fmt == "RGBA8888":
        im = Image.frombytes("RGBA", (w, h), bruto)
    elif fmt == "BGRA8888":
        im = Image.frombytes("RGBA", (w, h), bruto, "raw", "BGRA")
    elif fmt == "I8":
        im = Image.frombytes("L", (w, h), bruto).convert("RGBA")
    else:
        im = Image.open(io.BytesIO(_dds(w, h, fmt, bruto))).convert("RGBA")
    return im, diag


# --------------------------------------------------------------------------
# Busca no jogo, cache e consulta
# --------------------------------------------------------------------------
def _ler_overview(txt: str):
    def num(chave):
        m = re.search(r'"?' + chave + r'"?\s+"?(-?\d+(?:\.\d+)?)"?', txt)
        return float(m.group(1)) if m else None
    px, py, sc = num("pos_x"), num("pos_y"), num("scale")
    if px is None or py is None or not sc:
        return None
    return {"pos_x": px, "pos_y": py, "scale": sc}


def achar_pak(pastas_jogo) -> Path | None:
    for p in pastas_jogo:
        if not p:
            continue
        p = Path(str(p))
        for cand in (p, p.parent, p.parent.parent, p / "csgo", p / "game" / "csgo"):
            arq = cand / "pak01_dir.vpk"
            if arq.is_file():
                return arq
    return None


def buscar(pasta_radares: Path, pastas_jogo, mapas=None) -> dict:
    """Procura no pak01_dir.vpk do jogo as imagens e posicoes dos mapas pedidos (ou de todos os que existirem)."""
    with _LOCK:
        STATUS["rodando"], STATUS["diag"] = True, []
    try:
        pasta_radares.mkdir(parents=True, exist_ok=True)
        pak = achar_pak(pastas_jogo)
        if not pak:
            _diag("Não achei o arquivo pak01_dir.vpk do jogo. Confira a pasta do jogo em Ajustes "
                  "(…\\Counter-Strike Global Offensive\\game\\csgo\\cfg).")
            return STATUS
        _diag(f"Pacote do jogo: {pak}")

        def filtro(p):
            p = p.lower()
            return ("overheadmaps/" in p and p.endswith("_radar_psd.vtex_c")) or ("resource/overviews/" in p and p.endswith(".txt"))
        indice = ler_indice_vpk(pak, filtro)
        imgs = {Path(k).name[:-len("_radar_psd.vtex_c")]: v for k, v in indice.items() if k.lower().endswith("_radar_psd.vtex_c")}
        txts = {Path(k).stem: v for k, v in indice.items() if k.lower().endswith(".txt")}
        _diag(f"Imagens de radar no pacote: {len(imgs)}; posições de mapa: {len(txts)}")
        feitos = 0
        for mapa, ent in sorted(imgs.items()):
            if mapas and mapa not in mapas:
                continue
            destino = pasta_radares / f"{mapa}.png"
            if destino.exists() and (pasta_radares / f"{mapa}.json").exists():
                feitos += 1
                continue
            try:
                im, info = decodificar_vtex(ler_entrada(ent))
                ov = _ler_overview(ler_entrada(txts[mapa]).decode("utf-8", "replace")) if mapa in txts else None
                if ov is None:
                    _diag(f"{mapa}: imagem ok ({info}), mas sem posição do mapa; pulei")
                    continue
                if im.getbbox() is None or len(set(im.convert("RGB").resize((8, 8)).getdata())) < 3:
                    _diag(f"{mapa}: imagem decodificada parece vazia ({info}); pulei")
                    continue
                im.save(destino)
                ov.update({"largura": im.width, "altura": im.height, "origem": "jogo"})
                (pasta_radares / f"{mapa}.json").write_text(json.dumps(ov), encoding="utf-8")
                feitos += 1
            except Exception as exc:
                _diag(f"{mapa}: não consegui converter ({exc})")
        _diag(f"Mapas prontos: {feitos}")
    except Exception as exc:
        _diag(f"Erro ao procurar os mapas: {exc}")
    finally:
        STATUS["rodando"] = False
    return STATUS


def obter(pasta_radares: Path, mapa: str):
    """{'png': Path, pos_x, pos_y, scale, largura, altura} ou None. Aceita imagem+txt colocados a mao na pasta."""
    if not re.fullmatch(r"[A-Za-z0-9_]+", mapa or ""):
        return None
    png = pasta_radares / f"{mapa}.png"
    if not png.is_file():
        return None
    info = None
    js = pasta_radares / f"{mapa}.json"
    try:
        if js.is_file():
            info = json.loads(js.read_text(encoding="utf-8"))
        elif (pasta_radares / f"{mapa}.txt").is_file():
            info = _ler_overview((pasta_radares / f"{mapa}.txt").read_text(encoding="utf-8", errors="replace"))
    except Exception:
        info = None
    if not info:
        return None
    try:
        from PIL import Image
        with Image.open(png) as im:
            info["largura"], info["altura"] = im.size
    except Exception:
        info.setdefault("largura", 1024)
        info.setdefault("altura", 1024)
    info["png"] = png
    return info
