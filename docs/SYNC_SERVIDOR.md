# Sincronização opcional (desenho)

Objetivo: entrar em outro computador e continuar de onde parou, **guardando só o necessário** e sem que o servidor consiga ler nada.

## Princípio
O app já gera o **perfil portátil**: um arquivo cifrado no PC com uma senha que nunca sai dele. Um servidor futuro só guardaria esse arquivo cifrado ("zero-knowledge").

## Fluxo
1. **Login com a Steam (OpenID)**: o servidor só recebe o SteamID; não existe senha própria para vazar.
2. **Enviar**: o app cifra o perfil localmente e faz `PUT /perfil` com o arquivo + versão.
3. **Baixar**: em outro PC, o usuário faz login, baixa o arquivo e digita a senha do perfil; o app decifra e importa (só acrescenta).
4. Conflitos: a importação junta por `hash` da demo; ajustes já existentes não são trocados.

## O que o servidor guarda
`steamid`, `blob cifrado`, `tamanho`, `atualizado_em`. Nada mais. Não vê estatísticas, nomes nem inventário.

## Requisitos de segurança
- HTTPS obrigatório; cookies `HttpOnly`/`Secure`/`SameSite=Strict`; token anti-CSRF.
- Limite de tamanho (ex.: 20 MB) e de requisições por SteamID/IP.
- Segredos só em variáveis de ambiente; backups do banco cifrados; logs sem conteúdo.
- Apagar conta = apagar a linha (direito de exclusão da LGPD) + botão no app.
- Política de privacidade publicada (exigência dos termos da API da Steam) antes do primeiro usuário.

## Stack sugerida (pequena)
Um serviço (FastAPI ou Node) + Postgres gerenciado (Railway/Fly/Supabase). Cerca de 4 rotas: `/login/steam`, `/retorno`, `GET/PUT/DELETE /perfil`.

## Riscos a aceitar
- Esqueceu a senha do perfil = dados perdidos (por desenho).
- Servidor vira um alvo mesmo sem dados legíveis: manter simples, atualizado e monitorado.
