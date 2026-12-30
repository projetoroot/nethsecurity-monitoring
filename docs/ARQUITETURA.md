# Arquitetura e diagnóstico

## Fluxo de dados

```mermaid
flowchart LR
    A[lm-sensors] --> B[Telegraf nativo]
    R[Intel RAPL] --> C[Coletor Energy]
    C --> B
    B --> V[VictoriaMetrics]
    V --> RPC[ns.dashboard / ns.telegraf]
    RPC --> GUI[Dashboard / Metrics]
    V --> AL[vmalert]
    AL --> GUI
```

Temperature reutiliza o input de sensores e os dados já armazenados no VictoriaMetrics. Energy instala um input exec isolado, com intervalo de 10 s e parser selecionado por preflight real. A saída influxdb existente converte a medição `pr_energy` para séries na base `os-metrics`. Nenhum novo serviço de rede é criado.

A interface é estendida por patches pontuais aplicados aos dois RPCs e dois bundles de JavaScript específicos da versão validada. O manifesto lista os SHA-256 originais e modificados; ACLs e arquivos de referência também são verificados. Nenhum bundle completo do fornecedor está neste repositório. Temperature é a única base responsável pelos patches da interface. Energy usa a ponte opcional, evitando patches concorrentes.

## Localização dos componentes

| Local | Finalidade |
| --- | --- |
| `/usr/bin/nethsecurity-temperature` | CLI térmica |
| `/usr/lib/projeto-root-nethsecurity-temperature/` | Instalador, patches e manifestos |
| `/mnt/data/nethsecurity-temperature/apk-gerencia/` | Estado, backups e código de recuperação |
| `/etc/vmalert/rules/projeto-root-temperature.yaml` | Regras térmicas instaladas |
| `/usr/bin/nethsecurity-energy` | CLI de energia |
| `/usr/lib/projeto-root-nethsecurity-energy/` | Coletor, configuração e helpers |
| `/etc/telegraf.conf.d/projeto-root-energy.conf` | Input isolado |
| `/var/run/projeto-root-energy/` | Estado volátil do contador e locks |

Temperature usa a autorização nativa do NethSecurity para alterar limites via web; o setter exige identidade e verifica o superusuário com EUci. Energy usa os métodos de leitura já existentes. As ACLs nativas não são ampliadas.

## Métricas e unidades

| Série | Unidade | Finalidade |
| --- | --- | --- |
| `sensors_temp_input` | °C | Temperaturas disponíveis |
| `sensors_temp_crit` | °C | Limite crítico quando exposto |
| `sensors_temp_crit_alarm` | indicador | Alarme do hardware |
| `pr_energy_power_w` | W | Potência calculada entre duas amostras |
| `pr_energy_energy_j` | J | Energia medida no intervalo |
| `pr_energy_seconds` | s | Duração do intervalo medido |

As séries de energia usam a tag `domain` com `package` ou `core`. São lidos somente os domínios canônicos `intel-rapl:0` (pacote) e `intel-rapl:0:0` (opcional, núcleo). Não há busca recursiva em aliases do sysfs nem soma de domínios sobrepostos.

Potência = variação da energia (joule) dividida pelo tempo monotônico (segundo). Energia em Wh = soma dos joules medidos / 3600. As consultas agregam por intervalo concluído, ponderando a potência pela duração efetivamente medida. Dados ausentes não são completados; um intervalo parcialmente coletado tem valor parcial.

O coletor verifica o identificador do boot, o nome do domínio, a faixa do contador e o tempo entre leituras. Lacunas acima de 45 s e amostras fisicamente implausíveis para o perfil são descartadas. O limite de plausibilidade de 200 W não é um limite de potência aplicado ao hardware. A leitura RAPL é estimativa derivada dos contadores do processador, não medição calibrada na tomada.

## Comandos de diagnóstico (root)

```sh
apk info -L ns-ui | head -1
apk info -L projeto-root-nethsecurity-temperature | head -1
apk info -L projeto-root-nethsecurity-energy | head -1
telegraf --version
/etc/init.d/telegraf status
sensors
nethsecurity-temperature check
nethsecurity-temperature status
nethsecurity-energy probe
nethsecurity-energy diagnose
nethsecurity-energy status
ubus -v list ns.telegraf
ubus call ns.telegraf pr-temperature-get '{}'
ubus call ns.dashboard system-info '{}'
```

O getter de limites via ubus local não recebe identidade web e pode retornar `can_edit=false` mesmo quando uma sessão web de root tem autorização. O status do Temperature verifica separadamente a autorização com identidade root e sem identidade. Não contorne a validação de superusuário.

Consultar métricas locais sem expor portas do VictoriaMetrics:

```sh
python3 - <<'PY'
import json, urllib.parse, urllib.request
for query in [
    'last_over_time(sensors_temp_input{db="os-metrics"}[2m])',
    'last_over_time(pr_energy_power_w{db="os-metrics"}[35s])'
]:
    url = "http://127.0.0.1:8428/api/v1/query?" + urllib.parse.urlencode({"query": query})
    with urllib.request.urlopen(url, timeout=5) as response:
        print(query)
        print(json.dumps(json.load(response), indent=2))
PY
```

O teste acima usa o endereço padrão validado (127.0.0.1:8428); ajuste somente se seu serviço já estiver configurado em outro endereço. Antes de anexar resultados a uma Issue, remova nomes de hosts, IPs e outros dados sensíveis.

## Recuperação e atualização de firmware

Se o estado de Temperature estiver ativo mas houver falha no pacote, siga `nethsecurity-temperature status`, `check` e, conforme o caso, `upgrade` ou `rollback`. Não force o patch caso o manifesto encontre arquivo desconhecido. Faça toda a recuperação com Energy desativado/removido.

Em uma remoção interrompida do Temperature, se o pacote foi removido mas os patches continuam ativos, existe uma cópia do instalador em:

```sh
python3 /mnt/data/nethsecurity-temperature/apk-gerencia/recovery-1.0.6-r0/installer.py rollback
```

Execute apenas se o estado e o backup correspondem à instalação original gerenciada e a partição de dados estiver montada. Se houver divergência, pare e preserve o backup. Não edite os hashes para contornar bloqueios. Se a remoção do Energy falhar, verifique se o fragmento gerenciado permanece ativo; não remova configurações nativas.

O projeto não substitui o backup completo do firewall. Antes de qualquer atualização de firmware, remova Energy, restaure Temperature e remova o APK térmico.

## Network Health 1.2.0

A integração de rede reutiliza a ponte da base Temperature. O coletor separado roda via input exec Telegraf a cada 10 s e utiliza a revisão 120. Lê sysfs, /proc/net/bonding, endereçamento, topologia e contadores; não modifica a rede. Campos de estado e amostras de sondas são gravados em VictoriaMetrics no banco os-metrics. A sondagem é feita aproximadamente a cada 30 s; a repetição de estados em cache não gera amostras duplicadas de disponibilidade.

| Local | Finalidade |
|---|---|
| /usr/bin/nethsecurity-network-health | CLI |
| /usr/lib/projeto-root-nethsecurity-network-health/ | Código do coletor, regras e consultas |
| /etc/telegraf.conf.d/projeto-root-network-health.conf | Fragmento Telegraf |
| /etc/vmalert/rules/projeto-root-network-health.yaml | Regras e parâmetros gerenciados |
| /mnt/data/nethsecurity-network-health/ | Estado persistente e configurações |
| /tmp/projeto-root-network-health/ | Snapshot local |

A coleta WAN IPv4 seleciona endereço de origem, confirma decisão do kernel para a interface e faz ICMP/DNS por origem validada. Ausência de prova da rota ou erro de execução é inconclusivo; não altera tabelas, rotas, regras de firewall ou DNS nativo. Limites de 4 gateways e 4 WANs. O novo RPC de leitura permite consultar disponibilidade estimada em 24h/7d/30d com cobertura histórica; pr-network-get/set usa os mecanismos nativos de autorização de superusuário para escrita. A latência de visibilidade do VictoriaMetrics é tratada apenas na consulta de status sem modificar o banco. Ver [Network Health](../network-health/README.md) para todas as métricas, limitações e comandos.
