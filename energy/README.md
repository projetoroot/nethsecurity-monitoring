# Projeto Root | NethSecurity Energy 1.0.1

Complemento não oficial para apresentar o consumo energético do processador Intel RAPL no Dashboard e em Monitoring > Metrics > Charts. É independente da configuração térmica, mas usa a ponte de interface instalada pelo pacote Temperature 1.0.6-r0. Não abre portas, não modifica o firewall, não altera limites térmicos ou regras de alerta.

## Correção 1.0.1-r0

O Telegraf 1.40.4 personalizado observado no Homelab-FW não contém o parser de entrada influx, embora tenha o plugin de saída influxdb. O instalador agora testa JSON (`json`, depois `json_v2`) usando o sensor RAPL real, antes de instalar qualquer fragmento de configuração. Mantém o parser influx apenas como compatibilidade para builds que o incluam. A saída continua sendo enviada pelo output influxdb já existente, com mesma medição, campos, tags e histórico. As amostras vazias são representadas como uma lista vazia, nunca como zero. Nenhum arquivo nativo, interface, ou extensão térmica foi modificado nesta revisão.

Se a instalação 1.0.0 falhou no pós-instalação, use o APK 1.0.1 diretamente; o gestor APK pode já ter registrado 1.0.0, mesmo que a coleta não esteja ativa. Não é preciso remover o pacote térmico ou executar rollback.

```sh
sha256sum -c projeto-root-nethsecurity-energy-1.0.1-r0.apk.sha256 && \
apk add --allow-untrusted ./projeto-root-nethsecurity-energy-1.0.1-r0.apk && \
nethsecurity-energy status
```

Se necessário, `nethsecurity-energy diagnose` testa os parsers em um arquivo temporário, de forma independente do serviço de produção. Nenhum dado é enviado ao VictoriaMetrics por esse diagnóstico. Para reativar um pacote já registrado, execute `nethsecurity-energy activate`.

## O que mede

- Dashboard: potência recente do pacote CPU/SoC e dos núcleos (W). Intervalo de coleta de 10 segundos, atualização pelo mecanismo nativo do Dashboard.
- Metrics: potência média ponderada por intervalo (W) do pacote e dos núcleos; energia medida do pacote em cada intervalo concluído (Wh). Usa o filtro de período nativo (até 7 dias), sem legendas permanentes, com tooltip.
- Os núcleos já fazem parte do pacote. Não somar as duas séries. RAPL não mede o consumo total da placa-mãe, dos discos, das interfaces de rede ou da fonte, nem o gasto total na tomada. Não há cálculo de tarifa nesta versão.
- A energia deriva da diferença entre os contadores `energy_uj` dividida pelo tempo monotônico. A faixa `max_energy_range_uj` permite lidar com um wrap. Amostras inválidas, reinícios, lacunas acima de 45 segundos e wraps ambíguos são omitidos. O valor de 200 W é apenas um teto de plausibilidade para a plataforma de teste, não configura limites de potência do hardware.
- As barras temporais de energia somam somente os intervalos efetivamente medidos, não extrapolam lacunas. Os valores de um bucket parcialmente coletado são parciais; não são estimativas de energia ausente.

## Requisitos

NethSecurity 8.9.0, ns-ui 2.33.2-r1, x86_64, Telegraf (exec e influxdb), VictoriaMetrics, Python 3, base Temperature 1.0.6-r0 ativa e íntegra. O build alvo foi identificado pelo diagnóstico de Diego Costa no Celeron J1900, kernel 6.12.112. Apenas `/sys/class/powercap/intel-rapl:0` (package) e opcionalmente `intel-rapl:0:0` (core) são lidos; a energia de múltiplos sockets não é suportada. O instalador recusa arquivos da interface com SHA-256 divergente.

## Instalação

A partir do pacote térmico 1.0.5 ativo, copie ambos os APKs e seus hashes para o firewall. Mantenha SSH aberto. Os artefatos de homologação não são assinados; use um canal confiável para comparar os hashes. Não desative a verificação de assinatura dos repositórios.

```sh
sha256sum -c projeto-root-nethsecurity-temperature-1.0.6-r0.apk.sha256
apk add --allow-untrusted ./projeto-root-nethsecurity-temperature-1.0.6-r0.apk
nethsecurity-temperature status
sha256sum -c projeto-root-nethsecurity-energy-1.0.1-r0.apk.sha256
apk add --allow-untrusted ./projeto-root-nethsecurity-energy-1.0.1-r0.apk
nethsecurity-energy status
```

A atualização de Temperature mantém o backup original, limites, alertas, histórico e métodos RPC existentes. O complemento verifica a base, testa a leitura RAPL real com Telegraf e instala o fragmento `/etc/telegraf.conf.d/projeto-root-energy.conf`. Aguarda novas amostras do VictoriaMetrics; caso o monitor de configuração não recarregue automaticamente, reinicia apenas o Telegraf. Se falhar numa primeira ativação, remove somente seu próprio fragmento e tenta restaurar o coletor. Um erro no hook de APK pode deixar o pacote registrado, mas inativo. Após corrigir o problema, execute `nethsecurity-energy activate`.

Atualize a interface com Ctrl+F5; aguarde pelo menos dois ciclos de coleta. O histórico começa com a instalação do coletor, e as consultas históricas só exibem buckets concluídos.

## Gerenciamento

```sh
nethsecurity-energy probe       # leitura independente, sem alterar o estado
nethsecurity-energy status      # verifica compatibilidade e amostras recentes
nethsecurity-energy deactivate  # retira somente a coleta de energia
nethsecurity-energy activate    # reativa o complemento
```

Para remover:
```sh
nethsecurity-energy deactivate
apk del projeto-root-nethsecurity-energy
nethsecurity-temperature status
```

O histórico existente permanece no VictoriaMetrics, respeitada sua retenção. A seção de energia é ocultada quando o complemento está inativo. A versão de temperatura não é revertida. Para atualizar o firmware/ns-ui ou remover Temperature, remova primeiro Energy, depois faça o rollback térmico e desinstale Temperature conforme a documentação dele. Não force a remoção das dependências. 
Se a remoção por APK falhar em algum hook, verifique a presença do próprio fragmento de configuração e o status do Telegraf antes de continuar; não apague configurações nativas.

## Métricas

Medição Influx `pr_energy`, tag `domain=package|core`, database `os-metrics`. Séries no VictoriaMetrics: `pr_energy_power_w`, `pr_energy_energy_j`, `pr_energy_seconds`. Estado volátil de coleta: `/var/run/projeto-root-energy`, sem arquivos de histórico externos. A integração é somente leitura usando os RPCs existentes `ns.dashboard system-info` e `ns.telegraf metrics-history`.

## Build e testes

```sh
python3 tests/test_energy.py
APK=/caminho/para/apk unshare -Ur sh tools/build-apk.sh
```

O build é APK v3, compatível com apk-tools 3.0.5 pelo parâmetro --compat. Use apk-tools que disponibilize mkpkg. Para publicar assinado, passe SIGN_KEY com a chave privada do mantenedor (fora do repositório) e instale a chave pública por canal confiável. Nenhuma chave é incluída nesta distribuição.

26 testes Python offline, incluindo escolha e fallback de parser, schema JSON, TOML e rollback; contadores, execução do Telegraf e API simulados, patch verificado sobre os arquivos fornecidos e instalação/remoção em raiz de teste sem executar scripts de manutenção. O teste final da coleta real e da renderização na interface é feito no Homelab-FW, pelo operador. Não há garantia de suporte a outros builds ou processadores.

Código fonte GPL-3.0-or-later, veja LICENSES. Os fragmentos de integração com o backend NethSecurity na base térmica seguem GPL-2.0-only. Projeto comunitário, não endossado pela Nethesis.
