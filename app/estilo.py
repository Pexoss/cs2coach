# -*- coding: utf-8 -*-
"""Visual do Hub: CSS, icones, logo e scripts da pagina (so constantes; saiu do hub.py para ele ficar menor)."""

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

