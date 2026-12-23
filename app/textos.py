# -*- coding: utf-8 -*-
"""Textos fixos do Hub: menu lateral, glossario e ajuda de cada pagina (so constantes)."""

NAV = [("/", "Início"), ("/partidas", "Partidas"), ("/armas", "Armas"), ("/evolucao", "Evolução"), ("/radar", "Mapa de mortes"), ("/calor", "Mapa de calor"), ("/rever", "Momentos"), ("/treino", "Treino"), ("/meta", "Meta"), ("/inventario", "Skins"),
       ("/ao-vivo", "Ao vivo"), ("/configuracoes", "Config. do jogo"), ("/analisar", "Analisar demos")]

NAV_RODAPE = [("/feedback", "Feedback"), ("/ajustes", "Ajustes")]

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

