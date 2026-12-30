# Network Health 1.2.0-r0

Complemento comunitário, somente leitura da configuração de rede. Compatibilidade: NethSecurity 8.9.0, x86_64, ns-ui 2.33.2-r1 exato, Temperature 1.0.11-r0, Telegraf json_v2, VictoriaMetrics, vmalert, Python 3, iproute2 JSON e ping. /mnt/data montado. Consulte o [README principal](../README.md) para instalação conjunta, uso e limitações.

## Implementação

- Mantém NICs físicas/virtuais, VLAN, bridges, LACP e Active-Backup, topologia, endereços, rotas, CRC, descartes, quedas e capacidade agregada.
- gateway.py: escolhe origem válida dentro do prefixo do gateway, exclui loopback, verifica decisão de rota, sonda por IP. Erro de execução não é ausência de resposta. Host Unreachable emitido pela origem verificada é falha.
- wan.py: até quatro WANs IPv4, dois alvos ICMP e dois DNS UDP por WAN a cada 30 s. Seleciona interfaces administrativamente ativas associadas a rotas padrão ou zona WAN, sem forçar tabelas de rota. Em caso de rota não verificável, informa inconclusivo.
- collector.py: coleta Telegraf nominal a cada 10 s, revision 120 e schema 2. Campos kind=wan, iface, internet_fault, dns_fault, wan_available, wan_attempt, wan_loss_pct, wan_rtt_ms, wan_dns_response, wan_recovered, wan_loss_current, wan_rtt_current. Cache só repete estados, não amostras de disponibilidade/perda/latência.
- metrics.py: histórico e disponibilidade sob demanda (24h/7d/30d). Preserva lacunas; não confunde falta de dados com falha ou sucesso. As séries anteriores mantêm os nomes e o banco os-metrics.
- alerts.py: arquivo de regras gerenciado canônico, validação vmalert, readback pela API, diário de atualização. Reconhece byte a byte as regras antigas da 1.1.0, preserva sete parâmetros e acrescenta os sete novos, recupera regra anterior em falha. Não altera os grupos oficiais ou térmicos.
- Limites de 128 interfaces, 32 bonds, 32 rotas/endereços/VLANs por interface, quatro gateways e quatro WANs. Gráficos com passo mínimo 30 s. Mesmo tráfego pode aparecer em NIC, bond, bridge e VLAN, não some as camadas.
- Não instala daemon independente, não abre portas, não modifica UCI. Configuração de alertas exige superusuário via helper nativo. Consulta de disponibilidade é somente leitura.

## Administração

    nethsecurity-network-health status
    nethsecurity-network-health alerts
    nethsecurity-network-health set-alerts --wan-enabled 1 --internet-seconds 60 --loss-pct 20 --loss-seconds 120 --latency-ms 100 --latency-seconds 120 --dns-seconds 60
    nethsecurity-network-health probe
    nethsecurity-network-health snapshot
    nethsecurity-network-health deactivate

Probe e snapshot são passivos; não executam as sondas externas. O comando status consulta o snapshot real, a revisão, os RPCs e o grupo de alertas. Sondas WAN IPv4 requerem rota e IP de origem confirmados.

## Build e testes

    python3 tests/test_network.py
    python3 tests/test_alerts.py
    python3 tests/test_wan.py
    python3 tests/test_rpc.py
    node tests/test_ui.cjs
    node tests/test_settings_ui.cjs
    APK=/caminho/para/apk unshare -Ur sh tools/build-apk.sh

APK tools 3.x com --compat 3.0.5. PyYAML é necessário apenas no teste offline. SIGN_KEY opcional, guarde chaves fora do repositório. GPL-3.0-or-later. Homologação real necessária.
