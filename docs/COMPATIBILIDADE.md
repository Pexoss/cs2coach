# Compatibilidade

| Sistema | Situação |
|---|---|
| **Windows 10/11 64 bits** | Suportado. Instalador `CS2Coach-Setup.exe`, janela própria (WebView2), ícone na bandeja, atualização automática. |
| **Windows 7/8/8.1, 32 bits** | Não suportado (o instalador recusa; o WebView2 e o Python usado não rodam). |
| **Linux** | Roda pelo código (`python app/hub.py`, Python 3.10+). Abre no navegador (modo aplicativo se houver Chrome/Chromium/Edge/Brave). Detecta o Steam normal, Flatpak e Snap. Sem instalador nem atualização automática. |
| **macOS** | Roda pelo código, igual ao Linux. Detecta `~/Library/Application Support/Steam`. O CS2 não existe para macOS, então só serve para analisar demos e ver o histórico. |

## Processadores
- **Sem AVX2** (ex.: Intel i7-3770, Core 2ª e 3ª geração, AMD FX): suportado. O programa usa o runtime "compat" do Polars (`polars[rtcompat]`); um teste automático garante isso.
- ARM (Mac M1+, Linux ARM): as bibliotecas usadas têm versões para ARM; testado só nos x86 do CI.

## Memória
- Analisar uma demo de teste (60 MB) usa cerca de 240 MB de RAM no pico. Demos completas maiores usam mais; 4 GB de RAM é o mínimo razoável.

## O que o CI confere a cada mudança
Os 36 testes rodam em Windows, Linux e macOS, e em Python 3.10, 3.12 e 3.13, com pasta de dados com acento, espaço e `ñ` no caminho.

## Ainda não verificado
- A janela própria no Linux/macOS (usa o navegador).
- Início junto com o sistema, ícone na bandeja e instalação automática fora do Windows.
- Demos de mais de 300 MB e PCs com menos de 4 GB de RAM.
