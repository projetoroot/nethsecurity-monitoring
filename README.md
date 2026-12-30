# Projeto Root | NethSecurity Monitoring

Monitoramento de temperatura e energia do processador diretamente no Dashboard e em Monitoring > Metrics do NethSecurity.

[![NethSecurity 8.9.0](https://img.shields.io/badge/NethSecurity-8.9.0-008ba3)](https://www.nethsecurity.org/)
[![Temperature 1.0.6](https://img.shields.io/badge/Temperature-1.0.6--r0-orange)](packages/)
[![Energy 1.0.1](https://img.shields.io/badge/Energy-1.0.1--r0-green)](packages/)
[![APK v3](https://img.shields.io/badge/APK-v3-blue)](https://openwrt.org/docs/guide-user/additional-software/apk)

**Português (Brasil)** | [English](README.en.md)

## Sobre o projeto / About

O NethSecurity é um firewall de código aberto baseado no OpenWrt. Esta extensão do **Projeto Root** adiciona informações de hardware à interface web, aproveitando o Telegraf, o VictoriaMetrics e o vmalert que já existem no sistema, sem precisar instalar Grafana ou um servidor externo de monitoramento.

The project adds CPU temperature and Intel RAPL power/energy monitoring to the existing NethSecurity web interface using its native monitoring stack.

- Site oficial do NethSecurity: <https://www.nethsecurity.org/>
- Repositório oficial: <https://github.com/NethServer/nethsecurity>
- Projeto Root: <https://github.com/projetoroot>

> [!IMPORTANT]
> Extensão comunitária, não oficial e não vinculada à Nethesis. Os APKs disponíveis foram validados no ambiente de homologação NethSecurity 8.9.0 com Intel Celeron J1900. A compatibilidade depende da compilação exata da interface; não instale em outro build sem validação. Os pacotes desta publicação inicial são **não assinados**.

## Dashboard / Gráficos

<p align="center">
  <img src="images/Dashbord-Monitoramento.png" alt="Projeto Root - NethSecurity Monitoring" width="900">
</p>

## Recursos / Features

| Local | Temperature | Energy |
| --- | --- | --- |
| Dashboard | CPU média, CPU máxima, SoC média e limite crítico da CPU informado pelo hardware | Potência recente do pacote CPU/SoC e dos núcleos, em W |
| Monitoring > Metrics > Charts | Temperatura média/máxima e temperatura individual por sensor, em °C | Potência média por intervalo (W) e energia medida do pacote por intervalo (Wh) |
| Monitoring > Metrics > Alerts | Alertas térmicos e de sensores indisponíveis | Não adiciona alertas nesta versão |
| Monitoring > Metrics > Configuração térmica | Ajuste dos limites de alerta por superusuário | Não aplicável |
| Terminal | CLI de consulta, configuração, backup e rollback | CLI de consulta, diagnóstico, ativação e desativação |

O pacote **Temperature** também prepara a integração opcional com Energy. É possível utilizar apenas Temperature; Energy requer Temperature 1.0.6-r0 previamente ativo.

O Intel RAPL mede apenas os domínios energéticos do processador. Os núcleos estão incluídos no pacote CPU/SoC e **não devem ser somados** ao valor do pacote. O Energy não mede a energia total consumida pela placa-mãe, interfaces de rede, discos ou fonte de alimentação. Medição na tomada e cálculo de custo de eletricidade não fazem parte desta versão.

## Versões disponíveis / Downloads

| Pacote | Versão | APK | SHA-256 |
| --- | --- | --- | --- |
| NethSecurity Temperature | 1.0.6-r0 | [Download](packages/projeto-root-nethsecurity-temperature-1.0.6-r0.apk) | [Checksum](packages/projeto-root-nethsecurity-temperature-1.0.6-r0.apk.sha256) |
| NethSecurity Energy | 1.0.1-r0 | [Download](packages/projeto-root-nethsecurity-energy-1.0.1-r0.apk) | [Checksum](packages/projeto-root-nethsecurity-energy-1.0.1-r0.apk.sha256) |

[Histórico de versões](CHANGELOG.md) · [Todos os hashes](packages/SHA256SUMS)

## Requisitos / Requirements

| Componente | Ambiente validado |
| --- | --- |
| Firewall | NethSecurity 8.9.0 |
| Interface web | ns-ui 2.33.2-r1, com hashes de arquivos aprovados pelo instalador |
| Arquitetura | x86_64 |
| Gerenciador | apk-tools 3.0.5, formato APK v3 |
| Monitoramento nativo | Telegraf 1.40.4 personalizado, VictoriaMetrics, vmalert e ubus |
| Python | Python 3 disponível no sistema |
| Armazenamento | Partição persistente `/mnt/data` montada |
| Temperature | Sensores `lm-sensors` e métricas térmicas recentes em VictoriaMetrics |
| Energy | Intel RAPL, contador `package-0` e opcionalmente `core`, parser exec compatível |

O hardware de referência é um Intel Celeron J1900, kernel 6.12.112, com quatro sensores de núcleo e dois sensores de SoC. As regras de sensores indisponíveis correspondem a esse perfil. Outras CPUs, identificadores de sensores ou versões de firmware não foram homologados.

## Instalação / Installation

As instruções devem ser executadas como **root**, via SSH no NethSecurity.

Mantenha uma sessão SSH aberta e o backup da configuração do firewall atualizado. A instalação pode recarregar o rpcd, o vmalert e, quando necessário, o Telegraf. A sessão web pode sofrer uma interrupção temporária. Não é necessário modificar regras de firewall ou reiniciar o appliance.

### 1. Verificar o ambiente e os sensores

```sh
uname -m
apk --version
apk info -L ns-ui | head -1
grep ' /mnt/data ' /proc/mounts

apk add lm-sensors
sensors
```

Se `sensors` não apresentar temperaturas válidas, investigue os drivers e o hardware antes de instalar Temperature. Aguarde os sensores aparecerem nas métricas do Telegraf; a extensão exige amostras recentes no VictoriaMetrics.

Para verificar se a CPU oferece Intel RAPL:

```sh
for zone in /sys/class/powercap/intel-rapl:0 /sys/class/powercap/intel-rapl:0:0; do
    [ -r "$zone/energy_uj" ] || continue
    echo "$zone"
    cat "$zone/name" "$zone/energy_uj" "$zone/max_energy_range_uj"
done
```

Se o domínio do pacote não estiver disponível, instale apenas Temperature.

### 2. Baixar os arquivos

Baixe os APKs e os respectivos arquivos `.sha256` na [tabela de downloads](#versões-disponíveis--downloads) e envie-os via SCP, SFTP ou FileZilla para `/mnt/data` (ou outro diretório de sua preferência). Os comandos seguintes consideram os arquivos em `/mnt/data`.

```sh
cd /mnt/data
```

> [!WARNING]
> Verifique os hashes recebidos de uma fonte confiável. SHA-256 verifica a integridade do arquivo, mas não substitui uma assinatura autenticada. A opção `--allow-untrusted` é necessária **somente** para estes APKs locais não assinados. Não desabilite a validação de assinatura dos repositórios do sistema.

### 3. Instalar Temperature

```sh
sha256sum -c projeto-root-nethsecurity-temperature-1.0.6-r0.apk.sha256 && \
apk add --allow-untrusted ./projeto-root-nethsecurity-temperature-1.0.6-r0.apk && \
nethsecurity-temperature status
```

O pacote valida a compatibilidade da interface, cria backup dos arquivos originais, instala os patches e as regras térmicas, verifica os RPCs e ativa o monitoramento. Se o status indicar erro ou instalação incompleta, não prossiga com Energy.

Atualize a página do NethSecurity com **Ctrl + F5**. Se o objetivo for apenas monitorar temperaturas, a instalação está concluída.

### 4. Instalar Energy (opcional)

Com Temperature 1.0.6-r0 instalado e ativo:

```sh
sha256sum -c projeto-root-nethsecurity-energy-1.0.1-r0.apk.sha256 && \
apk add --allow-untrusted ./projeto-root-nethsecurity-energy-1.0.1-r0.apk && \
nethsecurity-energy status
```

Energy testa a leitura RAPL e os parsers disponíveis antes de ativar a coleta. No build validado do Telegraf, o parser selecionado foi `json_v2`. O instalador aguarda as amostras chegarem ao VictoriaMetrics e, se necessário, reinicia o Telegraf nativo. Essa confirmação pode levar alguns minutos.

Pressione **Ctrl + F5**. Aguarde a geração das amostras e selecione um período curto em Monitoring > Metrics > Charts para conferir o histórico.

## Utilização / Usage

### Dashboard

Na seção System são exibidos dois blocos compactos:

- **Monitoramento térmico**: CPU média, CPU máxima, SoC média e limite crítico da CPU.
- **Energia do processador**: pacote CPU/SoC e núcleos, em watts. Esse bloco aparece somente com Energy ativo.

O Dashboard não apresenta as temperaturas individuais, que ficam na página de métricas.

### Monitoring > Metrics

- **Charts**: use o período nativo para visualizar até sete dias de histórico. Os gráficos de temperatura e energia ocultam a legenda permanente e apresentam os nomes e valores pelo tooltip (passe o mouse sobre as linhas).
- **Alerts**: lista os alertas pendentes e ativos avaliados pelo vmalert.
- **Configuração térmica**: ajuste os limites de temperatura com uma conta de superusuário. Clique em **Salvar** para aplicar. A ação de usar padrões preenche o formulário, mas não grava até salvar.

O complemento Energy coleta a cada 10 segundos. Os valores históricos em Wh representam a energia efetivamente medida em cada intervalo concluído; lacunas não são preenchidas com zeros ou estimativas. A retenção dos dados segue a configuração nativa do VictoriaMetrics.

### Alertas térmicos

| Nível | Limite inicial | Tempo mínimo |
| --- | --- | --- |
| Atenção | 70 °C | 5 minutos |
| Crítico | 80 °C | 2 minutos |
| Emergência | 90 °C | 30 segundos |

A regra também identifica o alarme térmico físico (quando exposto pelo sensor) e a falta de amostras dos seis sensores do equipamento de referência. Os limites são preventivos e não substituem as especificações do processador; o valor de limite crítico exibido no Dashboard vem do hardware, quando informado.

Use valores inteiros em ordem crescente, entre 40 e 105 °C. A entrega de alertas externos depende do notificador configurado no NethSecurity; o pacote não configura serviços de notificação nem altera limites físicos do hardware.

### Comandos do Temperature

| Comando | Função |
| --- | --- |
| `nethsecurity-temperature` | Menu interativo |
| `nethsecurity-temperature status` | Estado, integridade e sensores |
| `nethsecurity-temperature check` | Verificar compatibilidade |
| `nethsecurity-temperature temperatures` | Temperaturas atuais |
| `nethsecurity-temperature history` | Resumo da última hora |
| `nethsecurity-temperature backup` | Backup adicional |
| `nethsecurity-temperature install` | Reativar instalação não aplicada |
| `nethsecurity-temperature upgrade` | Concluir migração da base |
| `nethsecurity-temperature rollback` | Restaurar arquivos originais |

Exemplo de configuração dos limites iniciais:

```sh
nethsecurity-temperature limits --warning 70 --critical 80 --emergency 90
```

### Comandos do Energy

| Comando | Função |
| --- | --- |
| `nethsecurity-energy status` | Estado, parser e potência recente |
| `nethsecurity-energy probe` | Leitura RAPL independente, sem gravar histórico |
| `nethsecurity-energy diagnose` | Testar parsers em configuração temporária |
| `nethsecurity-energy activate` | Ativar coleta |
| `nethsecurity-energy deactivate` | Desativar coleta, mantendo histórico |

## Atualização / Update

Para versões ativas e íntegras de Temperature 1.0.2 a 1.0.5, instale a versão 1.0.6-r0 usando os mesmos comandos do passo 3. Não execute rollback previamente nessas versões; a migração preserva os limites, backups e histórico. Para versões mais antigas ou instalações ZIP, restaure os arquivos com o instalador anterior antes de prosseguir.

Se Energy 1.0.0-r0 já estiver registrado, mesmo após erro no pós-instalação, execute os comandos do passo 4 com Energy 1.0.1-r0. Não é necessário reinstalar Temperature se a base 1.0.6-r0 estiver ativa. A versão 1.0.1 corrige a incompatibilidade do parser influx com o Telegraf personalizado, sem alterar a interface.

Após uma atualização, confira sempre o `status` dos pacotes.

## Desinstalação / Uninstallation

### Remover somente Energy

```sh
nethsecurity-energy deactivate && \
apk del projeto-root-nethsecurity-energy && \
nethsecurity-temperature status
```

Com isso, a coleta de energia é desativada e o bloco de energia desaparece após atualizar a página. O monitoramento térmico continua funcionando.

### Remover tudo

**Se Energy estiver instalado, remova-o primeiro**, usando o comando anterior. Depois, restaure os arquivos nativos e remova Temperature:

```sh
nethsecurity-temperature rollback && \
apk del projeto-root-nethsecurity-temperature
```

O rollback explícito é importante porque o APK pode prosseguir com a remoção mesmo se uma rotina de manutenção falhar. Se houver erro de integridade ou backup, pare e investigue; não force a remoção e não sobrescreva os arquivos nativos.

Se Temperature nunca foi ativado (por exemplo, preflight bloqueado), não há instalação para restaurar. Confirme o estado e a ausência de alterações antes de removê-lo diretamente.

O histórico do VictoriaMetrics permanece sujeito à retenção existente. Os backups térmicos continuam em:

```text
/mnt/data/nethsecurity-temperature/apk-gerencia/backups/
```

**Antes de atualizar NethSecurity ou ns-ui:** desinstale os complementos na ordem acima. Não force o upgrade contra a dependência de ns-ui.

## Diagnóstico / Troubleshooting

| Sintoma | Orientação |
| --- | --- |
| Hash divergente | Pare; baixe novamente de fonte confiável. Não force o patch. |
| `UNTRUSTED signature` | Confira os hashes e use a opção local indicada apenas para os APKs desta publicação não assinada. |
| Pacote registrado, mas inativo | Leia o erro de instalação e execute `nethsecurity-temperature status` ou `nethsecurity-energy status`. Depois de resolver a causa, use `install`, `upgrade` ou `activate`, conforme o estado. |
| RAPL indisponível | Execute `nethsecurity-energy probe`; não há medição de energia sem o contador do pacote. |
| Parser influx indisponível | Atualize Energy para 1.0.1-r0 e execute `nethsecurity-energy diagnose`. |
| Gráficos sem dados | Aguarde a coleta, selecione um período curto e confira o status e o relógio do sistema. |
| Interface antiga após instalação | Pressione Ctrl + F5. |
| Configuração térmica bloqueada | Verifique se a sessão pertence a um superusuário e se Temperature está atualizado. |

Confira o [guia técnico](docs/ARQUITETURA.md) para detalhes de métricas, validação dos arquivos, APIs locais e recuperação.

## Código-fonte e compilação / Source and build

Os dois pacotes, seus fontes, hashes de compatibilidade e testes estão incluídos. Os arquivos completos originais do NethSecurity não são redistribuídos.

```text
packages/          APKs homologados e checksums
temperature/       Fonte, regras, patches, hooks e testes do Temperature
energy/            Fonte, coletor, parsers, hooks e testes do Energy
docs/              Arquitetura, publicação e orientações técnicas
tools/             Validação dos artefatos publicados
.github/workflows/ Testes automatizados
```

- [Documentação detalhada do Temperature](temperature/README.md)
- [Documentação detalhada do Energy](energy/README.md)
- [Compilação, assinatura e publicação](docs/PUBLICACAO.md)
- [Notas para a GitHub Release](docs/RELEASE.md)
- [Compatibilidade e testes](docs/VALIDACAO.md)
- [Contribuições](CONTRIBUTING.md)

## Licença / License

Código próprio licenciado sob GPL-3.0-or-later; fragmentos de integração do backend térmico sob GPL-2.0-only, conforme indicado nos fontes. Veja o [arquivo de licenças](LICENSE.md). O NethSecurity e seus componentes mantêm as respectivas licenças e marcas.

## Autor / Author

**Diego Costa | Projeto Root**

Projeto comunitário desenvolvido para aprimorar o monitoramento de hardware no NethSecurity. Para sugestões, suporte e relatos de falhas, use a aba **Issues** do repositório, incluindo versão do firmware, versão do ns-ui e diagnóstico relevante, sem expor credenciais, endereços públicos ou dados sensíveis.
