# Histórico de versões / Changelog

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
