# NethSecurity Monitoring | Temperature 1.0.6 + Energy 1.0.1

Texto sugerido para a primeira GitHub Release (tag `v2026.12.30`).

O Projeto Root disponibiliza dois pacotes APK v3 para integrar o monitoramento de hardware ao Dashboard e à página Metrics do NethSecurity.

## Recursos

- Monitoramento térmico com temperatura média/máxima da CPU, SoC, limite crítico, gráficos individuais, alertas e configuração dos limites pela interface.
- Monitoramento energético do processador via Intel RAPL, com potência recente em W e histórico em W/Wh.
- Integração com Telegraf, VictoriaMetrics e vmalert nativos.
- Energy 1.0.1 seleciona automaticamente um parser compatível; o build de referência usa json_v2.

## Compatibilidade

Homologado no NethSecurity 8.9.0 com ns-ui 2.33.2-r1 (build específico), apk-tools 3.0.5, arquitetura x86_64 e Intel Celeron J1900. A instalação é bloqueada em builds com hashes desconhecidos. Energy mede o processador, não o consumo total na tomada.

## Arquivos

- `projeto-root-nethsecurity-temperature-1.0.6-r0.apk` e seu SHA-256.
- `projeto-root-nethsecurity-energy-1.0.1-r0.apk` e seu SHA-256.
- `SHA256SUMS`.

Instale primeiro Temperature, valide o status e depois instale Energy, se desejado. Siga os passos de instalação, uso e remoção no README do repositório. Os APKs de homologação são **não assinados**; verifique seus hashes por canal confiável e use a opção de instalação local indicada na documentação. Faça backup e mantenha o acesso SSH durante o procedimento.

Para desinstalar os dois, desative/remova Energy antes de executar o rollback e remover Temperature. Antes de atualizar o firmware, remova os complementos.

Projeto comunitário, não oficial, mantido por Diego Costa / Projeto Root.
