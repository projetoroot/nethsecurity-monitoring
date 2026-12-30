# Contribuindo com o Projeto Root

Contribuições são bem-vindas por Issues e Pull Requests.

## Reportar um problema

Informe:
- versão do NethSecurity, ns-ui, apk-tools e Telegraf;
- versões dos três pacotes instalados;
- arquitetura, CPU, versão do kernel e disponibilidade dos sensores;
- saída do comando de status e, quando relevante, do diagnóstico de energia e rede;
- passos para reproduzir o problema e o comportamento esperado.

Remova credenciais, tokens, endereços públicos, nomes de clientes, dados de rede e backups sensíveis dos anexos.

## Propor mudanças

1. Crie uma branch e mantenha as alterações isoladas por pacote.
2. Execute os testes indicados em [docs/VALIDACAO.md](docs/VALIDACAO.md).
3. Para suportar outro build de ns-ui, obtenha os originais de forma autorizada, revise as âncoras dos patches e registre os hashes corretos. Não desative a validação.
4. Para novas CPUs, valide o perfil de sensores e domínios RAPL; não some domínios de energia sobrepostos.
5. Para Network Health valide interfaces físicas, VLAN, bridges, LACP e WAN sem alterar rotas; estados inconclusivos não equivalem a falhas.
6. Atualize documentação e changelog, gere novos APKs com incremento de versão e respectivos checksums, e teste em homologação antes de publicar.

Não inclua arquivos de firmware/UI completos, chaves privadas, credenciais, dados de monitoração do ambiente ou arquivos de backup no Git.
