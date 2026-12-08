# Segurança

## Como reportar uma falha
Não abra uma issue pública para falhas de segurança. Use **Security → Report a vulnerability** neste repositório (aviso privado) ou o contato do mantenedor.

## O que já existe
- Servidor local só em `127.0.0.1`, recusa `Host`/`Origin` de outros sites e exige um token em todo POST (anti-CSRF).
- Painel ao vivo (GSI) exige token, aceita só JSON objeto e limita o tamanho.
- Atualização só do repositório gravado no programa, com conferência do SHA-256 publicado pelo GitHub antes de executar.
- Perfil portátil cifrado (scrypt + AES-256-GCM); a importação valida tudo, só acrescenta e nunca executa nada.
- Banco corrompido é separado e recriado, nunca apagado.

## Lista antes de divulgar
- [ ] Assinar o instalador (reduz o aviso do SmartScreen) e publicar o SHA-256 no README.
- [ ] Definir a licença do projeto.
- [ ] Ativar *Dependabot* e *Secret scanning* no repositório.
- [ ] Proteger a branch `main` (revisão obrigatória, sem push forçado).
- [ ] Revisar a política de privacidade com alguém de confiança (LGPD).
