# Compilação e publicação

## Repositório existente

O projeto está em https://github.com/projetoroot/nethsecurity-monitoring, branch main. Não crie outro repositório. Clone ou atualize o clone existente, copie os arquivos da atualização para a raiz, preservando .git, images/, capturas anteriores e APKs históricos. SHA256SUMS passa a listar os três APKs atuais; checksums individuais antigos permanecem disponíveis.

Use GitHub Desktop (File > Clone repository, escolha o repositório; Repository > Show in Explorer; copie os arquivos; revise Changes; Commit to main; Push origin), ou Git com autenticação configurada:

    git clone https://github.com/projetoroot/nethsecurity-monitoring.git
    cd nethsecurity-monitoring
    # Copie para esta raiz os arquivos da atualização, sem substituir .git.
    git status
    git diff --stat
    git add .
    git diff --cached --stat
    git commit -m "Atualiza monitoramento para Network Health 1.2.0"
    git push origin main

Não use git init em uma pasta extraída sem o histórico do repositório. Não use force push. Se já houver clone, confira o estado local e faça pull antes de copiar.

## Criar uma Release conjunta

Após o commit, abra https://github.com/projetoroot/nethsecurity-monitoring/releases/new. Crie uma tag nova (sugerida: monitoring-v1.2.0) apontando para o commit atualizado no branch main. Título: NethSecurity Monitoring 1.2.0 | Temperature, Energy e Network Health. Use [RELEASE.md](RELEASE.md) como texto. Anexe apenas os três APKs atuais, seus três .sha256 e SHA256SUMS (sete arquivos de packages/). Não remova releases anteriores. Recomenda-se marcar pre-release por enquanto: pacote sem assinatura confiável e compatibilidade restrita ao ambiente homologado. Não deixe as versões incompatíveis dispersas em releases independentes para esta atualização.

A tag da distribuição não substitui as versões dos três pacotes. Não recompile apenas para publicar; publique os mesmos APKs que passaram pelo teste no firewall. Links wget do README funcionam depois de publicar os arquivos em main.

## Build local (somente para desenvolver ou assinar futuras versões)

Em Linux isolado, use apk-tools 3.x com mkpkg e compatibilidade 3.0.5. A partir da raiz:

    APK=/caminho/absoluto/para/apk unshare -Ur sh temperature/tools/build-apk.sh
    APK=/caminho/absoluto/para/apk unshare -Ur sh energy/tools/build-apk.sh
    APK=/caminho/absoluto/para/apk unshare -Ur sh network-health/tools/build-apk.sh

Cada módulo gera os APKs em dist/ (ignorado pelo Git). Se unshare não estiver disponível, execute em container/VM de build com privilégios apropriados. Os módulos não redistribuem os bundles completos do NethSecurity.

Para assinar uma compilação futura, cada script aceita SIGN_KEY, apontando para a chave privada de uma máquina de build dedicada. Nunca publique a chave privada. Valide a chave pública por canal independente e a compatibilidade do formato/chave com apk-tools do ambiente, usando apk verify e apk add sem --allow-untrusted em homologação. Não mude as chaves ou a política global dos repositórios do firewall. Uma nova assinatura ou compilação altera os hashes; revalide e gere novos checksums. Não substitua silenciosamente o binário de uma release já publicada.

## CI

O workflow verifica os checksums e manifestos dos três pacotes, executa os testes Python públicos e os três testes de interface JavaScript. Os testes dependentes de arquivos originais do firmware e versões anteriores são omitidos na CI pública. A homologação real e os hooks de instalação não são substituídos pelos testes offline. Não há segredos nem publicação automática.
