# Assinatura do instalador (para tirar o aviso do Windows)

Hoje o `CS2Coach-Setup.exe` não tem assinatura digital, então o Windows SmartScreen mostra "O Windows protegeu seu PC".
Para projetos de código aberto existe assinatura gratuita pelo **SignPath Foundation** (https://signpath.org/). Ela depende da
aprovação deles e só acontece depois que você envia o pedido, então este arquivo deixa tudo pronto.

## 1. Pedido (formulário em https://signpath.org/apply)
Preencha com estes dados (ajuste o que for diferente):

- **Projeto:** CS2 Coach
- **Repositório:** https://github.com/Pexoss/cs2coach
- **Licença:** MIT (arquivo LICENSE na raiz)
- **Descrição:** Programa local para Windows que lê as demos das partidas de Counter-Strike 2 e a integração oficial do jogo (GSI)
  e mostra no que o jogador pode melhorar. Roda só no computador do usuário, sem servidor, sem coletar dados e sem tocar na
  memória do jogo (sem risco de VAC).
- **Build:** GitHub Actions, workflow `.github/workflows/build.yml`, runner `windows-latest`, sem etapas manuais.
- **Privacidade:** veja `PRIVACIDADE.md`. Segurança: `SEGURANCA.md`.
- **Arquivos a assinar:** `CS2Coach-Setup.exe` (instalador Inno Setup) e, se pedirem, `CS2Coach.exe`.

Requisitos que eles costumam checar: licença aberta aprovada (MIT serve), repositório público com histórico, build reproduzível
no CI e nenhum componente malicioso/"hacktool". O programa não injeta código no jogo, não altera a memória e só lê arquivos de demo.

## 2. Depois da aprovação
O SignPath fornece: *organization id*, *project slug*, *signing policy slug* e um token de API (guarde-o em
**Settings > Secrets and variables > Actions** com o nome `SIGNPATH_API_TOKEN`). Com isso, acrescente ao `build.yml`, logo
**depois** de "Gerar o instalador" e antes de "Publicar em Releases":

```yaml
      - name: Enviar o instalador para assinar (SignPath)
        id: enviar
        uses: signpath/github-action-submit-signing-request@v1
        with:
          api-token: ${{ secrets.SIGNPATH_API_TOKEN }}
          organization-id: "<ID DA ORGANIZAÇÃO>"
          project-slug: "cs2coach"
          signing-policy-slug: "release-signing"
          github-artifact-id: "${{ steps.artefato.outputs.artifact-id }}"
          wait-for-completion: true
          output-artifact-directory: "installer/Assinado"
```

e troque o arquivo publicado para o assinado (o `latest.json` precisa do SHA-256 do arquivo **assinado**). O passo "Guardar o
instalador" precisa de `id: artefato` para fornecer o `artifact-id`. Teste primeiro com *Run workflow* (não publica).

## 3. Enquanto não há assinatura
O README já explica "Mais informações > Executar assim mesmo". O SmartScreen também aprende com o tempo: quanto mais gente
instala a mesma versão, menos o aviso aparece. O hash SHA-256 de cada instalador fica na página da Release.
