# Compilação, assinatura e publicação no GitHub

## Publicar a distribuição entregue

Nome sugerido do repositório: **nethsecurity-monitoring**.

A pasta raiz possui o README que o GitHub exibe automaticamente, documentação em português e inglês, código-fonte dos dois pacotes e os APKs homologados em `packages/`. Não há necessidade de habilitar GitHub Pages. A documentação específica dos pacotes foi preservada como no build fornecido; o README principal e VALIDACAO.md registram a situação mais recente da homologação. Os links do README são relativos e funcionam mesmo que o nome do repositório seja diferente.

1. Extraia o ZIP de publicação.
2. Crie um repositório vazio na conta Projeto Root (sem gerar outro README ou licença).
3. Envie **o conteúdo** da pasta `nethsecurity-monitoring/`, incluindo `.github/` e `.gitignore`, para a raiz do repositório.
4. Confirme se os quatro arquivos (dois APKs e dois checksums) e `SHA256SUMS` estão em `packages/`.
5. Confira o README renderizado, valide os links e publique uma Release.

Por linha de comando, após criar o repositório vazio e configurar sua autenticação GitHub:

```sh
cd nethsecurity-monitoring
git init -b main
git add .
git status
git commit -m "Publica monitoramento termico e energetico para NethSecurity"
git remote add origin https://github.com/projetoroot/nethsecurity-monitoring.git
git push -u origin main
```

O URL é um exemplo para o nome sugerido; substitua pelo URL real se usar outro nome. Nenhum commit, repositório remoto ou Release foi publicado automaticamente nesta entrega.

### Release sugerida

- Tag: `v2026.12.30`
- Título: `NethSecurity Monitoring | Temperature 1.0.6 + Energy 1.0.1`
- Descrição: use o [texto de Release pronto para copiar](RELEASE.md) e, se desejar, as notas do [CHANGELOG.md](../CHANGELOG.md).
- Anexe os dois APKs e seus arquivos `.sha256`, mais `SHA256SUMS` (todos em `packages/`).
- Marque como **pre-release** enquanto os binários estiverem não assinados ou a homologação estiver restrita ao equipamento de referência.

A versão da distribuição (tag sugerida) não substitui as versões individuais dos APKs. Publique os mesmos arquivos que passaram pela homologação, sem reconstruí-los meramente para publicar. Se assinar/recompilar, gere hashes novos e revalide a instalação antes de substituir os artefatos públicos. Não confunda o hash de um APK não assinado com o do APK assinado.

### Download direto (opcional, depois de publicar)

Se for adotado o nome sugerido e os arquivos estiverem no branch main:

```sh
cd /mnt/data
BASE="https://raw.githubusercontent.com/projetoroot/nethsecurity-monitoring/main/packages"
wget "$BASE/projeto-root-nethsecurity-temperature-1.0.6-r0.apk" &&
wget "$BASE/projeto-root-nethsecurity-temperature-1.0.6-r0.apk.sha256" &&
wget "$BASE/projeto-root-nethsecurity-energy-1.0.1-r0.apk" &&
wget "$BASE/projeto-root-nethsecurity-energy-1.0.1-r0.apk.sha256"
```

Os links passam a funcionar somente após a publicação nesse local; confirme o URL real. Valide os hashes por canal confiável antes da instalação, conforme README. Não execute scripts remotos diretamente no firewall.

## Build local

Utilize um ambiente Linux de build isolado, com apk-tools 3.x que tenha o subcomando `mkpkg`. O alvo das versões incluídas é APK v3 compatível com apk-tools 3.0.5. Os pacotes entregues foram gerados com apk-tools 3.0.15 e opção `--compat 3.0.5`.

A partir da raiz:

```sh
APK=/caminho/absoluto/para/apk unshare -Ur sh temperature/tools/build-apk.sh
APK=/caminho/absoluto/para/apk unshare -Ur sh energy/tools/build-apk.sh
```

Os arquivos gerados ficam em `temperature/dist/` e `energy/dist/`, ignorados pelo Git. Caso o seu ambiente não suporte namespaces de usuário, rode os scripts dentro de um container/VM isolado com privilégios de root apropriados. Os APKs não precisam redistribuir uma imagem do NethSecurity.

Para usar simultaneamente os dois scripts com Docker (em um ambiente de build com uma imagem Alpine que disponibilize apk-tools-static 3.x e mkpkg):

```sh
docker run --rm -v "$PWD:/src" -w /src alpine:3.24 sh -c \
  'apk add --no-cache apk-tools-static &&
   APK=/sbin/apk.static sh temperature/tools/build-apk.sh &&
   APK=/sbin/apk.static sh energy/tools/build-apk.sh'
```

A disponibilidade dessa imagem e ferramenta depende do ambiente. O build em container não foi reexecutado nesta preparação do repositório; a geração local e os testes de APK foram feitos com a ferramenta estática compatível.

## Assinar uma publicação

Os arquivos atuais são não assinados e destinados à homologação. Para distribuição pública, recomenda-se assinar as próximas compilações com uma chave do mantenedor e disponibilizar a chave pública por canal confiável.

Em uma máquina de build dedicada:

```sh
umask 077
mkdir -p "$HOME/.config/projeto-root-keys"
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 \
  -out "$HOME/.config/projeto-root-keys/projeto-root.pem"
openssl pkey -in "$HOME/.config/projeto-root-keys/projeto-root.pem" \
  -pubout -out "$HOME/.config/projeto-root-keys/projeto-root.pub.pem"
```

Os scripts `tools/build-apk.sh` de ambos os projetos aceitam `SIGN_KEY`:

```sh
APK=/caminho/absoluto/para/apk SIGN_KEY="$HOME/.config/projeto-root-keys/projeto-root.pem" \
  unshare -Ur sh temperature/tools/build-apk.sh

APK=/caminho/absoluto/para/apk SIGN_KEY="$HOME/.config/projeto-root-keys/projeto-root.pem" \
  unshare -Ur sh energy/tools/build-apk.sh
```

Nunca publique a chave privada. Valide a chave pública e fingerprints por canal independente; instale apenas a chave pública na área de confiança do APK conforme documentação e valide `apk verify` e `apk add` sem `--allow-untrusted` em uma instância de teste antes de adotar o método para distribuição. Não altere globalmente as chaves ou políticas dos repositórios do NethSecurity.

Depois de validar a nova versão, copie os APKs e checksums gerados para `packages/` e atualize `SHA256SUMS`, as versões no README e na documentação. Verifique os arquivos com `sh tools/verify-packages.sh`.

## CI

O workflow de validação do GitHub verifica os hashes publicados, a coerência do manifesto e os testes offline que não dependem de originais privados. Não há segredos, chaves ou publicação automática de Releases.
