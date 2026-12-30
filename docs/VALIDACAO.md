# Validação 1.2.0

Testes offline realizados nos arquivos originais fornecidos do build ns-ui 2.33.2-r1. Não houve acesso SSH ao Homelab-FW, nem teste real de falha no firewall. Ao instalar, o pacote testa o parser json_v2, confirma séries da revisão nova, valida regras com vmalert -dryRun e confirma o grupo e autorização RPC. Após essa compilação, o operador confirmou que a versão 1.2.0 funcionou no Homelab-FW. Isso confirma a instalação e o funcionamento reportado, não uma homologação completa de todos os cenários ou equipamentos.

Execute os testes de cada módulo e a migração dos APKs com apk-tools 3.x, incluindo os arquivos anteriores de Temperature 1.0.10, Energy 1.0.5 e Network Health 1.1.0. O teste de instalação de pacotes offline usa dependências simuladas e scripts desativados; não substitui o teste dos hooks no firewall.

Casos principais: origem WAN por IP e rota por interface, erro Invalid argument, Host Unreachable, métrica atrasada 39 s e série realmente antiga, não uso indevido de outra rota, falha dupla ICMP/DNS, ICMP parcial, DNS alcançável com ICMP bloqueado, DNS timeout/erro, link inativo sem sonda, estado indeterminado, cache sem duplicar amostras, retorno observado, cobertura histórica, migração de regras e restauração, integração térmica e RAPL, RPC superusuário, configurações do frontend.

## Homologação sugerida

1. Backup e SSH acessível pela LAN; instale os três APKs juntos.
2. Confira status dos três complementos, limites existentes e Gateway com o endereço de origem da WAN e estado reply.
3. Confirme a WAN com respostas e RTT coerentes, gráficos nativos e novos, disponibilidade inicial com baixa cobertura (esperado).
4. Apenas em janela de manutenção, teste interrupção entre switch e modem; mantenha o gerenciamento pela LAN. A WAN deve ficar sem resposta externa e o alerta crítico deve entrar em firing após a duração configurada e atraso de avaliação/ingestão. O carrier LACP pode continuar ativo. Teste a volta e confirme que o alerta sai após avaliação e gráfico registra retorno quando as observações forem consecutivas.
5. Se alguma sonda ficar inconclusiva, verifique origem, rota e mensagens; não desabilite independência da WAN para mascarar falha.

## Resultado local

- 124 testes Python aprovados: 48 Temperature, 26 Energy, 25 Network Health, 10 alertas/gateway, 3 RPC, 12 WAN.
- Três suítes JavaScript aprovadas e sintaxe dos bundles gerados verificada.
- Três APKs verificados com apk-tools 3.x e compatibilidade de formato 3.0.5.
- Simulação de atualização conjunta de 1.0.10 / 1.0.5 / 1.1.0 para 1.0.11 / 1.0.6 / 1.2.0 e remoção independente de Network Health: aprovada (hooks desabilitados, dependências simuladas).
