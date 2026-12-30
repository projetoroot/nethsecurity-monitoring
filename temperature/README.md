# Projeto Root | NethSecurity Temperature

Extensão não oficial para monitoração térmica na interface do NethSecurity. Para a versão 1.0.11-r0, **somente NethSecurity 8.9.0, ns-ui 2.33.2-r1, x86_64 e os hashes SHA-256 da compilação validada**.

O pacote é APK v3, não APK Android e não IPK. Ele adiciona gráficos e alertas à interface já instalada, preservando as ACLs e os mecanismos nativos. Não cria novos serviços, portas TCP ou regras de firewall. Mantém o dashboard compacto da versão 1.0.2 com CPU média/máxima, SoC média e limite crítico informado pelo hardware.

## Compatibilidade e precauções

- apk-tools 3.0.5 (alvo), com formato APK v3.
- ns-ui 2.33.2-r1; Telegraf, VictoriaMetrics e lm-sensors.
- Python 3, ubus, vmalert já disponíveis no sistema.
- Partição /mnt/data existente e montada.
- A extensão é específica para o build de ns-ui analisado. Mesmo que o número de versão seja igual, um hash diferente bloqueará o patch.
- Se instalou a versão ZIP anteriormente, faça rollback pelo menu original antes de instalar o APK. Não misture os dois instaladores.
- Remova a extensão antes de atualizar o firmware/ns-ui. A dependência fixa de ns-ui pode impedir sua atualização por apk.
- Não use em um firewall de produção sem testar primeiro em ambiente de homologação e manter uma sessão SSH aberta.

## Instalação local do artefato de teste

Copie o arquivo APK e o SHA-256 correspondente por SCP/FileZilla para /mnt/data. Valide o hash recebido por um canal confiável. A edição fornecida inicialmente não é assinada.

```sh
cd /mnt/data
sha256sum projeto-root-nethsecurity-temperature-1.0.11-r0.apk
# compare com o SHA-256 publicado
apk add --allow-untrusted ./projeto-root-nethsecurity-temperature-1.0.11-r0.apk
nethsecurity-temperature status
```

Use --allow-untrusted **apenas para o teste desse arquivo local e verificado**. Não desabilite a validação global dos repositórios.

O post-install tenta ativar automaticamente o monitoramento: valida hashes, faz backup, testa regras com vmalert, aplica alterações pontuais, registra os métodos no rpcd, consulta os RPCs e recarrega o vmalert. Se falhar, o instalador tenta rollback. O apk pode registrar o pacote apesar de um erro em script de manutenção. Verifique sempre o comando status, não apenas apk info.

Depois, use Ctrl+F5 na interface administrativa. Procure o cartão de temperaturas no Dashboard e a seção Temperaturas do hardware em Monitoring > Metrics > Charts. Os alertas ativos aparecem na aba Alerts.

## Atualizar das versões 1.0.2 a 1.0.9

A versão 1.0.11 migra instalações ativas e íntegras das versões reconhecidas de 1.0.2 a 1.0.10. Na migração da 1.0.10, altera ns.telegraf, MetricsView e StandaloneDashboardView, preservando ns.dashboard, os limites e os alertas térmicos. O novo RPC de disponibilidade é somente leitura; rpcd reinicia uma vez para registrar os métodos e pode exigir novo login. Não reinicia a rede. Se Energy ou Network Health estiver instalado, atualize junto para 1.0.6 e 1.2.0, respectivamente, pois ambos dependem exatamente de Temperature 1.0.11. Veja a instalação conjunta no README principal. O comando abaixo é somente para instalações sem complementos. Valide o checksum e execute:

```sh
sha256sum -c projeto-root-nethsecurity-temperature-1.0.11-r0.apk.sha256 &&
apk add --allow-untrusted ./projeto-root-nethsecurity-temperature-1.0.11-r0.apk &&
nethsecurity-temperature status
```

Não execute rollback previamente. A migração verifica os hashes e o backup original. Ao partir da 1.0.2, também instala a interface de Metrics e registra a assinatura dos novos métodos reiniciando o rpcd. A migração de autorização a partir da 1.0.3/1.0.4 não altera a assinatura. Desde a versão 1.0.4, quando o registro é necessário, o instalador valida o RPC candidato antes de qualquer alteração, reinicia o rpcd apenas uma vez e aguarda até 90 segundos pelo registro dos métodos nativos e térmicos, exibindo progresso. O registro de 50 objetos observado no equipamento Intel J1900 pode demorar mais que o prazo de 10 segundos da versão anterior. O diagnóstico confirmou que o candidato anuncia as assinaturas esperadas em 0,34 s; a causa exata da primeira falha ainda não foi comprovada. Isso pode interromper temporariamente a sessão administrativa web; não reinicia o firewall, VictoriaMetrics, nem Telegraf. Mantenha a sessão SSH aberta. O layout térmico compacto, a regra vmalert, os limites configurados e o histórico são preservados. Desative e remova Network Health e Energy antes de qualquer rollback térmico. Se interrompida, tente `nethsecurity-temperature upgrade`. O status consulta pr-temperature-get, compara os limites retornados com o estado salvo e testa somente o getter local com identidade root e sem identidade (root autorizado, sem identidade bloqueado). Caso o rpcd não confirme os métodos, a recuperação mantém o diário até confirmar o registro da versão restaurada. Para versões anteriores a 1.0.2 ou instalações ZIP, faça rollback usando o instalador antigo antes de atualizar.

## Interface web

Depois de Ctrl+F5, em **Monitoring > Metrics**:

- Charts: os dois gráficos térmicos não exibem legenda fixa; a legenda e os valores continuam no tooltip nativo ao apontar o mouse.
- Alerts: mantém a listagem nativa.
- Configuração térmica: carrega os três limites efetivamente armazenados. Edite os valores, em inteiros de 40 a 105 °C, na ordem atenção < crítico < emergência e clique em Salvar. Os tempos continuam 5 min, 2 min e 30 s. Usar padrões carrega 70/80/90 no formulário; só Salvar aplica. Recarregar descarta edições não salvas.

A alteração usa a autenticação existente de `ns.telegraf`. O backend exige identidade `NS_API_USER` e `nethsec.users.caller_is_superuser(EUci())` para escrever, mesmo se o RPC for chamado sem a interface. A documentação do projeto descreve esse mecanismo em https://github.com/NethServer/nethsecurity/blob/main/AGENTS.md. Sem identidade administrativa ou se o helper falhar, a edição fica bloqueada. A conta root pode continuar alterando via CLI; chamadas ubus locais ao getter não recebem identidade web e retornam can_edit=false nesse contexto. Não há uma nova ACL ampla. Na versão 1.0.5, a assinatura foi corrigida a partir do diagnóstico real do NethSecurity 8.9.0: o argumento UCI era obrigatório. A chamada agora é igual à usada por ns.account, ns.backup e ns.update. O backend rejeita campos inesperados e tipos inválidos, detecta edições concorrentes, valida o YAML com vmalert, verifica as expressões realmente carregadas pela API /api/v1/rules e só então registra novos limites. Diante de falha, restaura o arquivo anterior e tenta confirmar a restauração. Se houver diário pendente, use status/rollback e verifique os logs; não force a gravação. As regras de alarme físico e sensores indisponíveis permanecem.

```sh
ubus -v list ns.telegraf
ubus call ns.telegraf pr-temperature-get '{}'
nethsecurity-temperature status
```

## Administração

```sh
nethsecurity-temperature
nethsecurity-temperature check
nethsecurity-temperature status
nethsecurity-temperature upgrade
nethsecurity-temperature temperatures
nethsecurity-temperature history
nethsecurity-temperature limits --warning 70 --critical 80 --emergency 90
```

Limites preventivos iniciais 70/80/90 °C, não limites oficiais do fabricante. O sensor crítico informou 105 °C no hardware de referência. A regra vmalert é independente e os 6 sensores previstos são específicos do equipamento de referência (4 núcleos e 2 SoC). Notificações externas dependem da configuração existente; notifier.blackhole não envia notificações.

O backend reutiliza o histórico já armazenado pelo VictoriaMetrics; o gráfico usa o intervalo selecionado na UI nativa com limite de 7 dias. O teto de cada ponto de CPU é a máxima dos núcleos disponíveis naquele instante, não o pico de todo o intervalo. Dados ausentes não são substituídos por zero. A retenção permanece a configuração do sistema.

## Remoção / rollback

Execute primeiro o rollback explicitamente, **antes** do apk del, para garantir que a operação foi bem-sucedida:

```sh
nethsecurity-temperature rollback
apk del projeto-root-nethsecurity-temperature
```

O pre-deinstall tenta fazer rollback se houver instalação ainda ativa. O apk pode prosseguir mesmo se o script falhar, por isso o rollback explícito acima é recomendado. O backup permanece em /mnt/data/nethsecurity-temperature/apk-gerencia/backups e o instalador de recuperação em /mnt/data/nethsecurity-temperature/apk-gerencia/recovery-1.0.11-r0. Se houve remoção sem rollback e os arquivos permanecem modificados, monte /mnt/data e execute:

```sh
python3 /mnt/data/nethsecurity-temperature/apk-gerencia/recovery-1.0.11-r0/installer.py rollback
```

O instalador nunca restaura sobre arquivos com hashes desconhecidos. Em caso de divergência, não force a substituição: preserve os backups e investigue. A remoção não apaga métricas nativas. Se a extensão não foi ativada (ex. incompatibilidade), não há rollback a realizar, e o pacote pode ser removido diretamente.

## Build para GitHub

Este repositório tem somente os patches, hashes de compatibilidade, ferramentas, regras e testes, não contém bundles completos do fornecedor ou credenciais da instalação original. O único perfil de compatibilidade incluído é a compilação acima.

Em Linux com Docker:

```sh
docker run --rm -v "$PWD:/src" -w /src alpine:3.24 sh -c \
  'apk add --no-cache apk-tools-static python3 && APK=/sbin/apk.static sh tools/build-apk.sh'
```

Alternativamente, em Linux com apk-tools 3 que disponibilize mkpkg, execute como root em um ambiente de build isolado (ou namespace de usuário root):

```sh
APK=/caminho/para/apk COMPAT=3.0.5 unshare -Ur sh tools/build-apk.sh
```

O resultado fica em dist/. O workflow CI incluído gera um artefato com o APK e checksum.
O workflow não publica Releases automaticamente. Valide o pacote no firewall de homologação, assine sua versão e depois publique os arquivos em GitHub Releases.

### Assinatura recomendada para publicação

Crie uma chave própria **fora do repositório**, proteja-a e não publique a chave privada.
Exemplo usando OpenSSL:

```sh
umask 077
mkdir -p "$HOME/.config/projeto-root-keys"
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 \
  -out "$HOME/.config/projeto-root-keys/projeto-root.pem"
openssl pkey -in "$HOME/.config/projeto-root-keys/projeto-root.pem" \
  -pubout -out "$HOME/.config/projeto-root-keys/projeto-root.pub.pem"
```

Em um ambiente de build que possa ler a chave privada:

```sh
APK=/caminho/para/apk SIGN_KEY="$HOME/.config/projeto-root-keys/projeto-root.pem" \
  unshare -Ur sh tools/build-apk.sh
```

Publique apenas o APK assinado, o checksum, a chave pública e suas impressões digitais verificáveis. Na instalação, confira a identidade e a impressão digital da chave pública por um canal confiável. Instale somente a chave pública em /etc/apk/keys/ e teste:

```sh
apk verify ./projeto-root-nethsecurity-temperature-1.0.11-r0.apk
apk add ./projeto-root-nethsecurity-temperature-1.0.11-r0.apk
```

Não inclua a chave privada na Release, nos commits, nos artefatos ou nos logs. Para um repositório APK, gere e assine também o índice packages.adb com mkndx; isso é uma etapa separada da distribuição de arquivo local.

## Testes

```sh
python3 tests/test_extension.py
# Se você tem os originais do build, execute também os testes do patch/rollback:
PR_OLD_SOURCE=/caminho/para/fonte-1.0.2/src PR_AUTH_OLD_SOURCE=/caminho/para/fonte-1.0.4/src PR_ENERGY_OLD_SOURCE=/caminho/para/fonte-1.0.5/src python3 tests/test_extension.py /caminho/para/arquivos-originais-extraidos
```

O pacote foi gerado com apk-tools 3.x real; o formato é compatível com 3.0.5 pelo parâmetro de build. Os testes com os originais são offline e simulam a instalação e rollback. A versão 1.0.1 teve os gráficos confirmados pelo operador no NethSecurity 8.9.0. A versão 1.0.2 foi validada offline e seu layout e hooks de migração ainda devem ser testados no firewall real.

## Licença e contribuições

Fragmentos de backend em src/patches/*.py.txt: GPL-2.0-only, compatível com o backend original. Código de patch do frontend e ferramentas: GPL-3.0-or-later. Os arquivos originais NethSecurity mantêm seus respectivos avisos e licenças; seus bundles e backends completos não fazem parte da distribuição. Confira LICENSES/. Esta extensão não é mantida ou endossada pela Nethesis.

Contribuições: ao suportar outra versão, extraia os arquivos da compilação correspondente, revise as âncoras e gere um novo manifesto de compatibilidade. Não remova as verificações de hash para aceitar builds diferentes.

Para exercitar o APK em uma raiz temporária sem scripts de manutenção e com dependências fictícias (não instale os pacotes fictícios no firewall):

```sh
APK=/caminho/para/apk unshare -Ur sh tests/test-apk.sh
```

O teste local confirma o layout, proprietário root, dependências, extração, registro, consulta e remoção do pacote. Tests não verificam os hooks no ambiente de produção.
