# Privacidade

O CS2 Coach foi feito para funcionar **no seu computador**. Esta página diz com clareza o que acontece com os seus dados.

## O que fica no seu PC
- Demos analisadas, partidas, estatísticas, metas, plano de treino e ajustes ficam em `%APPDATA%\CS2Coach`.
- Nada disso é enviado a lugar nenhum.

## Com quem o programa conversa
| Para quê | Com quem | O que vai |
|---|---|---|
| Ver se há versão nova | GitHub | só o pedido (sem dados seus) |
| Skins (inventário) | Steam (comunidade) | o SteamID que você consulta; o inventário precisa ser público |
| Preço das skins | Mercado da Steam | só o nome do item |
| Imagens das skins | servidores da Steam | o endereço da imagem |

O programa **não pede senha, cookie ou chave da Steam** e não envia trocas por você. Não lê a memória do jogo: usa só as demos e a integração oficial (GSI) do CS2.

## Perfil portátil
O arquivo exportado é cifrado no seu computador (scrypt + AES-256-GCM) com uma senha que só você sabe. Não há recuperação de senha. Ele não leva demos, pastas do PC nem links de troca.

## Seus direitos
Você pode ver (Ajustes → Exportar resumo), levar (Perfil portátil) e apagar tudo (apague a pasta `CS2Coach` em `%APPDATA%`).

Este programa não é afiliado à Valve nem à Steam.
