# Changelog

## Network Health 1.2.0, Temperature 1.0.11, Energy 1.0.6

- Corrige ping por IP e validação de rota conforme o Homelab-FW.
- Consulta de status respeita atraso de visibilidade do VictoriaMetrics.
- Monitoramento WAN IPv4 por dois destinos ICMP e DNS, distinguindo falha e inconclusivo.
- Alertas de Internet, perda de pacotes, latência, DNS e sondas inconclusivas.
- Dashboard compacto, detalhes da WAN, histórico e disponibilidade estimada 24h/7d/30d com cobertura.
- Preserva limites anteriores; migra regras com restauração em falha.
- Novo RPC de leitura; registro rpcd único.
- Coleta térmica e RAPL preservada; atualiza dependência da base.
- Testes offline concluídos; funcionamento confirmado pelo operador no Homelab-FW. Outros builds e cenários de falha permanecem sujeitos a homologação.


## Network Health 1.1.0-r0
- Alertas nativos de perda de link, LACP degradado/inativo, CRC, flapping, ausência de coleta e ICMP opcional.
- Sondas ICMP vinculadas à interface, com histórico de RTT e respostas.
- Limites configuráveis, gravação atômica de regras, recuperação e confirmação vmalert.
- Coleta revision 110, espera de ativação mais longa.

## Temperature 1.0.10-r0
- Aba Configuração de rede e métodos autenticados pr-network-get/set.
- Migração conhecida da 1.0.9, preservando dashboard, regras térmicas e histórico.

## Energy 1.0.5-r0
- Dependência e manifesto base atualizados, RAPL inalterado.

## Network Health 1.0.2-r0
- Corrige Partner Key (oper key) e exclui pseudo-dispositivos sem ifindex.
- Históricos com buckets mínimos de 30 s, valores ausentes preservados.
- Revisão do snapshot validada na ativação.

## Temperature 1.0.9-r0
- Eixo não negativo e contagens inteiras nos gráficos de rede.
- Estados coloridos e seções opcionais ocultas.
- Migração 1.0.8 preserva RPCs, limites, alertas e backups.

## Energy 1.0.4-r0
- Manifesto e dependência da base atualizados, coleta RAPL inalterada.

## Network Health 1.0.1-r0
- Suporte a VLANs 802.1Q, bridges, interfaces convencionais e virtuais.
- Origem, master, zonas, endereços IPv4/IPv6, rotas default e vizinhança passiva.
- Bridge VLAN filtering, PVID e tagged/untagged quando disponíveis.
- Active-Backup com membro ativo e membros com link, sem agregação de banda.
- LACP ausente: Não configurado em vez de 0/0; quantidades de VLANs/bridges.
- Históricos RX/TX e descartes das interfaces lógicas; proteção contra reset e lacunas.
- Confirmação de amostras com schema 2 em todos os dispositivos coletados.
- Coleta preservada na atualização da 1.0.0, fragmento Telegraf idêntico.

## Temperature 1.0.8-r0
- UI ampliada sem alterar RPCs em relação a 1.0.7.
- Migração exata da 1.0.7, mantendo regras, limites e backups.
- Migração também disponível diretamente das versões anteriores reconhecidas.

## Energy 1.0.3-r0
- Manifesto e dependência atualizados para a base 1.0.8.
- Coleta RAPL, parsers e histórico preservados.

## Introdução do Network Health 1.0.0, Temperature 1.0.7 e Energy 1.0.2

- Primeiro coletor de interfaces físicas e LACP, indicadores de Dashboard, aba Network Health e histórico.
- Integração da base térmica e atualização da dependência Energy.

## Distribuição inicial do repositório – 30/12/2026

### Temperature 1.0.6-r0

- Dashboard térmico compacto com quatro indicadores.
- Dois gráficos históricos de temperatura, sem legenda permanente, com tooltip.
- Regras vmalert e tela Configuração térmica para edição de limites por superusuário.
- Ponte opcional de leitura para Energy, sem exigir novos RPCs.
- Migração validada a partir de versões térmicas anteriores conhecidas, preservando backups, limites e histórico.
- Mantém a correção de autorização da 1.0.5: chamada do helper nativo com instância EUci.

### Energy 1.0.1-r0

- Corrige falha de parser inexistente no Telegraf 1.40.4 personalizado.
- Seleção de JSON / JSON v2 por teste real, com compatibilidade influx quando disponível.
- Testes antes de ativar a configuração, verificação de amostras em VictoriaMetrics e rollback do fragmento em caso de falha.
- Dashboard com watts de pacote CPU/SoC e núcleos; histórico de potência média e energia em Wh.
- Comandos de diagnóstico e administração por CLI.
- Validação no equipamento de referência: instalação registrada com parser json_v2 e leituras RAPL, funcionamento confirmado pelo operador.

## Histórico resumido dos testes de desenvolvimento

| Pacote | Versão | Alteração |
| --- | --- | --- |
| Temperature | 1.0.5 | Corrige autorização web com EUci |
| Temperature | 1.0.4 | Melhora o registro e a espera dos RPCs |
| Temperature | 1.0.3 | Configuração térmica pela interface e tooltip sem legenda permanente |
| Temperature | 1.0.2 | Dashboard compacto e limite crítico do hardware |
| Temperature | 1.0.1 | Correção de alinhamento de timestamps do histórico |
| Temperature | 1.0.0 | Primeira integração e empacotamento APK v3 |
| Energy | 1.0.0 | Primeira coleta Intel RAPL; parser influx indisponível no alvo |

Os artefatos anteriores de desenvolvimento não fazem parte desta publicação. Os dois APKs incluídos correspondem às versões finais acima.
