# NethSecurity Monitoring 1.2.0 | Temperature, Energy e Network Health

O Projeto Root disponibiliza a atualização conjunta dos três complementos do NethSecurity.

## Novidades

- Network Health 1.2.0: saúde de interfaces físicas, VLANs, bridges, LACP e WAN.
- Correção do ping usando o IP de origem e validação da rota antes da sonda.
- Conectividade WAN IPv4 via dois destinos ICMP e DNS; distinção entre falha, sucesso e teste inconclusivo.
- Histórico de latência, perda de pacotes, DNS, retorno observado e disponibilidade estimada nas últimas 24h, 7d e 30d, com cobertura.
- Configuração dos limites de alertas pela interface web, com autorização de superusuário.
- Correção da confirmação de métricas recentes considerando a visibilidade das amostras no VictoriaMetrics.
- Temperature 1.0.11: integrações e RPC de disponibilidade; mantém o histórico térmico, os limites e os backups.
- Energy 1.0.6: mantém a coleta Intel RAPL, atualiza o manifesto e a dependência da base.

## Downloads

- projeto-root-nethsecurity-temperature-1.0.11-r0.apk
- projeto-root-nethsecurity-energy-1.0.6-r0.apk
- projeto-root-nethsecurity-network-health-1.2.0-r0.apk
- Três checksums individuais e SHA256SUMS.

Atualize os três pacotes instalados na mesma transação. Siga o [README principal](https://github.com/projetoroot/nethsecurity-monitoring/blob/main/README.md) para baixar via wget, conferir os hashes e instalar. Mantenha backup e SSH disponível; a sessão de administração web pode expirar durante o registro dos RPCs.

## Compatibilidade e validação

NethSecurity 8.9.0 x86_64, ns-ui 2.33.2-r1 (hashes exatos do build), apk-tools 3.0.5, Python 3, Telegraf personalizado, VictoriaMetrics e vmalert. 124 testes Python, três suítes JavaScript e atualização conjunta simulada aprovados. O operador confirmou que a versão funciona no Homelab-FW. Não equivale à homologação de todos os firmwares, equipamentos e cenários MultiWAN. Os APKs não estão assinados por uma chave confiável no firmware.

Energy mede o processador, não o consumo total na tomada. A disponibilidade WAN é estimada a partir de testes válidos, não representa SLA absoluto. Os testes consultam alvos externos fixos e podem ser desativados pela configuração. Nenhuma alteração de regras de firewall, rotas ou interfaces.

Distribuição comunitária, não oficial. Diego Costa | Projeto Root.
