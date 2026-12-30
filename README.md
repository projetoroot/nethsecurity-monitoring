# Projeto Root | NethSecurity Monitoring
Monitoramento de temperatura, energia do processador, saúde das interfaces de rede e conectividade WAN diretamente no Dashboard e em Monitoring > Metrics do NethSecurity.

![NethSecurity](https://img.shields.io/badge/NethSecurity-8.9.0-0891b2)
![Temperature](https://img.shields.io/badge/Temperature-1.0.11--r0-orange)
![Energy](https://img.shields.io/badge/Energy-1.0.6--r0-green)
![Network Health](https://img.shields.io/badge/Network%20Health-1.2.0--r0-purple)
![APK](https://img.shields.io/badge/APK-v3-blue)

**Português (Brasil)** | [English](README.en.md)

Monitoramento de temperatura, consumo energético do processador, saúde de interfaces de rede e conectividade WAN, integrado ao Dashboard e à página Metrics.

[Site oficial do NethSecurity](https://www.nethsecurity.org/) | [Projeto Root](https://github.com/projetoroot)

Extensão comunitária para NethSecurity 8.9.0 x86_64, ns-ui 2.33.2-r1 (build exato validado pelos hashes), apk-tools 3.0.5, Telegraf json_v2, VictoriaMetrics e vmalert. Distribuição comunitária de homologação: funcionamento confirmado pelo operador no ambiente de referência. Outros builds não foram homologados. Nenhuma alteração de firewall, UCI, rotas, VLANs, interfaces, bonds ou política MultiWAN.

## Interface

![Dashboard e gráficos das primeiras extensões](images/Dashbord-Monitoramento.png)

*Captura da publicação anterior, com Temperature e Energy. As novas abas, os alertas e os indicadores WAN da versão 1.2.0 são descritos abaixo.*

## Pacotes

| Pacote | Versão | APK | SHA-256 |
|---|---|---|---|
| Temperature | 1.0.11-r0 | [Download](packages/projeto-root-nethsecurity-temperature-1.0.11-r0.apk) | [Checksum](packages/projeto-root-nethsecurity-temperature-1.0.11-r0.apk.sha256) |
| Energy | 1.0.6-r0 | [Download](packages/projeto-root-nethsecurity-energy-1.0.6-r0.apk) | [Checksum](packages/projeto-root-nethsecurity-energy-1.0.6-r0.apk.sha256) |
| Network Health | 1.2.0-r0 | [Download](packages/projeto-root-nethsecurity-network-health-1.2.0-r0.apk) | [Checksum](packages/projeto-root-nethsecurity-network-health-1.2.0-r0.apk.sha256) |

[SHA256SUMS da distribuição atual](packages/SHA256SUMS) | [Releases](https://github.com/projetoroot/nethsecurity-monitoring/releases) | [Histórico de versões](CHANGELOG.md)

O repositório contém fontes separados por módulo, os APKs da distribuição atual e seus hashes. Energy e Network Health dependem exatamente de Temperature 1.0.11-r0; mantenha versões compatíveis.

## Instalação e atualização

### 1. Verificar os requisitos

Execute como root por SSH no NethSecurity:

    uname -m
    apk --version
    apk info -L ns-ui | head -1
    grep ' /mnt/data ' /proc/mounts
    apk add lm-sensors
    sensors

Hardware de referência: Intel Celeron J1900, x86_64, kernel 6.12.112, NethSecurity 8.9.0, ns-ui 2.33.2-r1, Telegraf 1.40.4 personalizado. A validação depende dos hashes exatos dos arquivos de interface. A base exige sensores válidos no VictoriaMetrics. O Energy exige Intel RAPL: confira com a CLI de diagnóstico ou em /sys/class/powercap. Outras CPUs, sensores e builds precisam de homologação.

### 2. Baixar e instalar as versões juntas

Faça backup pelo System > Backup and restore e mantenha SSH aberto. Não desative os complementos antes de atualizar da versão 1.1.0. Os limites existentes (incluindo os dois controles do gateway) são preservados. A versão 1.0.11 altera apenas os dois bundles de UI e ns.telegraf; ns.dashboard permanece inalterado. O novo RPC de leitura exige registrar novamente o rpcd uma vez. O instalador pode reiniciar somente Telegraf se a coleta não for confirmada no prazo. Uma sessão web poderá expirar.

Baixe os arquivos diretamente do branch main do GitHub. Os links desta versão só ficam disponíveis após a publicação.

    mkdir -p /mnt/data/projeto-root-monitoring-1.2.0 &&
    cd /mnt/data/projeto-root-monitoring-1.2.0 &&
    BASE="https://raw.githubusercontent.com/projetoroot/nethsecurity-monitoring/main/packages" &&
    wget -O SHA256SUMS "$BASE/SHA256SUMS" && \
    wget -O projeto-root-nethsecurity-temperature-1.0.11-r0.apk "$BASE/projeto-root-nethsecurity-temperature-1.0.11-r0.apk" && \
    wget -O projeto-root-nethsecurity-energy-1.0.6-r0.apk "$BASE/projeto-root-nethsecurity-energy-1.0.6-r0.apk" && \
    wget -O projeto-root-nethsecurity-network-health-1.2.0-r0.apk "$BASE/projeto-root-nethsecurity-network-health-1.2.0-r0.apk" && \
    sha256sum -c SHA256SUMS && \
    apk add --allow-untrusted \
      ./projeto-root-nethsecurity-temperature-1.0.11-r0.apk \
      ./projeto-root-nethsecurity-energy-1.0.6-r0.apk \
      ./projeto-root-nethsecurity-network-health-1.2.0-r0.apk

Instale os três juntos para manter dependências compatíveis. Para instalar somente Temperature e/ou Network Health, baixe os APKs desejados e seus checksums individuais da tabela; verifique cada arquivo com sha256sum -c e instale os módulos selecionados juntos. Não use SHA256SUMS para verificar uma seleção parcial. Se algum complemento já estiver instalado, atualize-o junto ou remova-o antes de atualizar a base. A base ainda exige lm-sensors e uma instalação térmica funcional; /mnt/data deve estar montado. Use --allow-untrusted apenas para arquivos locais verificados obtidos por canal confiável. Não desabilite a validação global do APK.

    sleep 35
    nethsecurity-temperature status
    nethsecurity-energy status
    nethsecurity-network-health status
    nethsecurity-network-health alerts

O apk pode registrar um pacote mesmo se um hook falhar. Em caso de erro, não force substituição nem dependências: confira os status. Ctrl+F5 e autentique-se novamente se necessário.

### 3. Verificar após a instalação

Confirme os status exibidos acima. O retorno de uma sonda WAN inconclusiva não significa que a Internet caiu; confira a origem e a rota.

## Onde encontrar

- **Dashboard:** resumo de NICs, LACP, VLAN, bridge e WAN: alcance externo, gateway, perda ICMP, RTT e DNS.
- **Monitoring > Metrics > Network Health:** detalhes por WAN, origem dos testes, último retorno observado e consulta sob demanda de disponibilidade em 24h, 7d e 30d.
- **Monitoring > Metrics > Charts:** histórico de disponibilidade, perda, latência, respostas DNS e retornos observados, além dos gráficos anteriores.
- **Monitoring > Metrics > Configuração de rede:** controles e limites, apenas superusuário pode gravar.
- **Monitoring > Metrics > Alerts:** alertas ativos em firing pelo vmalert. O envio externo depende do notifier já configurado; o pacote não cria notificações por e-mail/Telegram.

## Temperature e Energy

O Dashboard térmico apresenta CPU média, CPU máxima, SoC média e limite crítico informado pelo hardware; Charts contém os sensores individuais e o histórico. Em **Configuração térmica** o superusuário pode editar os limites preventivos (padrões 70/80/90 °C, respectivamente 5 minutos, 2 minutos e 30 segundos), sem alterar o limite físico da CPU.

Energy apresenta potência do pacote CPU/SoC e dos núcleos em watts, além do histórico em W e Wh. O Intel RAPL não mede o consumo total da placa, discos, NICs e fonte; os núcleos já estão incluídos no pacote e não devem ser somados ao valor do pacote. Não há cálculo de custo da tomada nesta versão.

Veja [Temperature](temperature/README.md) e [Energy](energy/README.md) para comandos de administração.

## Alertas de rede

| Condição | Padrão | Severidade |
|---|---|---|
| Link físico inativo | 60 s | critical |
| LACP degradado / sem membros | 60 s | warning / critical |
| CRC RX novo | 10 em 5 min, condição por 30 s | warning |
| Quedas físicas | 3 em 10 min, condição por 30 s | warning |
| Gateway sem resposta | 90 s, alerta inicialmente desativado; mantém configuração anterior | warning |
| Gateway ICMP inconclusivo | 90 s com teste habilitado | warning |
| WAN sem conectividade externa | 60 s | critical |
| Perda ICMP média > 20% | Condição por 120 s, média móvel 2 min, no mínimo 3 amostras | warning |
| Latência WAN > 100 ms | 120 s | warning |
| DNS externo sem resposta válida | 60 s | warning |
| Teste WAN inconclusivo / DNS inconclusivo com WAN acessível | 90 s | warning |
| Coletor sem dados | Ausência 2 min, condição por mais 30 s | warning |

As sondas IPv4 WAN vêm habilitadas, com alertas associados. O teste envia uma tentativa ICMP e uma consulta DNS A google.com UDP/53 a 1.1.1.1 e 8.8.8.8 por WAN elegível, aproximadamente a cada 30 s. Os destinos são fixos nesta versão. Se a política da organização proibir consultas externas, desative o monitoramento WAN na aba Configuração de rede ou por CLI:

    nethsecurity-network-health set-alerts --wan-enabled 0

Um teste usa o endereço IP de origem atribuído à interface, verifica o resultado de ip route get com origem explícita e nunca tenta outra interface sem origem explícita. A decisão de rota precisa corresponder à WAN; uma política marcada, sem rota confirmável, é inconclusiva (não se altera roteamento). Máximo quatro WANs e quatro gateways testados. Gateway IPv6 link-local requer suporte do ip/ping do equipamento; conectividade WAN externa nesta versão é IPv4.

A WAN é acessível se houver pelo menos uma resposta ICMP ou DNS válida. Ambos os destinos e os dois protocolos precisam falhar para concluir indisponibilidade externa, ou o carrier estar inativo. Falha isolada de ICMP com DNS funcional não é tratada como Internet totalmente indisponível. DNS UDP externo não mede o resolvedor local, DoH/DoT, TCP/HTTPS, nem todos os serviços; políticas de NAT/firewall podem interceptar consultas. A perda ICMP é calculada somente quando ambos os testes são conclusivos, em passos de 50% por ciclo; médias de múltiplos ciclos oferecem granularidade superior. Latência é a média dos destinos ICMP que responderam. Operações com erro, rota inconclusiva ou dados ausentes nunca são convertidas em zero.

Alertas são avaliados a cada 30 s. Após a detecção há duração configurada, atraso de coleta, gravação e avaliação; não são instantâneos. Um cabo desligado entre switch e modem não altera o carrier das NICs do firewall. A regra WAN e, quando habilitada, gateway são as relevantes nesse cenário. Não simule falhas em rede de produção sem janela de manutenção. A tela Alerts mostra os ativos, não o histórico de todos os alertas resolvidos.

## Disponibilidade e restabelecimento

Disponibilidade (%) é a proporção de observações válidas em que a WAN esteve acessível. Mostra também número de amostras válidas/tentativas e cobertura estimada do período completo (amostras válidas divididas pela quantidade esperada em ritmo de 30 s). É uma estimativa baseada nos testes, não SLA de precisão absoluta. Não presume disponibilidade antes da instalação, durante períodos sem dados ou após reboot. O último retorno no cache é observado apenas entre sondas consecutivas conhecidas (até 75 s, mesmo ifindex, mesmo boot); as transições observadas são gravadas no histórico. A hora exata da recuperação entre sondas é desconhecida.

## Diagnóstico

    nethsecurity-network-health status
    nethsecurity-network-health alerts
    curl -sG http://127.0.0.1:8428/api/v1/query --data-urlencode 'query=pr_network_gateway_fault'
    curl -sG http://127.0.0.1:8428/api/v1/query --data-urlencode 'query=pr_network_internet_fault'

Valores de falha: 0 = resposta/alcance confirmado; 1 = falha conhecida; -1 = inconclusivo. O status diferencia snapshot local indisponível de séries ausentes. A verificação exige revision 120, usa latency_offset=1ms somente na consulta de status e permite até 60 s de atraso no VictoriaMetrics, sem alterar o offset global ou forçar flush. O snapshot local ainda precisa ter idade máxima de 45 s.

## Remover e recuperar

    nethsecurity-network-health deactivate && apk del projeto-root-nethsecurity-network-health

Para remover todos, desative/remova Network Health e Energy antes de restaurar e remover Temperature:

    nethsecurity-network-health deactivate && apk del projeto-root-nethsecurity-network-health && \
    nethsecurity-energy deactivate && apk del projeto-root-nethsecurity-energy && \
    nethsecurity-temperature rollback && apk del projeto-root-nethsecurity-temperature

Pule módulos não instalados. Pare se algum comando falhar; não force a remoção.

O histórico permanece e os limites ficam em /mnt/data/nethsecurity-network-health/last-settings.json. Os outros complementos continuam ativos. Para firmware oficial, desative/remova os complementos antes do rollback/remoção da base. Se a ativação falhar após instalar, diagnostique primeiro; após corrigir, nethsecurity-temperature upgrade (base) e nethsecurity-network-health activate (rede) retomam as transações. Não force hashes. O grupo de alertas anterior é restaurado pela transação se vmalert recusar as regras novas.

## Fontes e homologação

- [Network Health](network-health/README.md)
- [Temperature](temperature/README.md)
- [Energy](energy/README.md)
- [Validação](docs/VALIDACAO.md)
- [Changelog](CHANGELOG.md)
- [Arquitetura](docs/ARQUITETURA.md)
- [Compilação e publicação](docs/PUBLICACAO.md)
- [Notas da Release](docs/RELEASE.md)
- [Contribuições](CONTRIBUTING.md)
- [Licenças](LICENSE.md)

Documentação do VictoriaMetrics sobre atraso de consulta: https://docs.victoriametrics.com/victoriametrics/keyconcepts/#query-latency

## Licença e autor

Diego Costa | Projeto Root. Projeto comunitário, não oficial e sem afiliação com a Nethesis. Código próprio GPL-3.0-or-later; fragmentos de integração do backend conforme GPL-2.0-only. Veja [LICENSE.md](LICENSE.md).
