# Validação 1.0.6-r0

Base de integração opcional Energy 1.0.0. Alvo NethSecurity 8.9.0, ns-ui 2.33.2-r1, x86_64.

- 43 testes Python passaram, incluindo sintaxe, hashes dos originais, migração a partir de 1.0.2, 1.0.4 e 1.0.5, rollback, preservação dos limites e das regras e bloqueio do rollback térmico com energia ativa.
- Teste Node do formulário térmico passou. Primitivas Vue simuladas.
- APK v3 construído com apk-tools 3.0.15 e opção de compatibilidade 3.0.5. Pacotes não assinados de homologação.
- A validação dos scripts e instalação ocorreu offline, com fontes e arquivos originais fornecidos pelo operador. Coleta RAPL real, HTTP/RPC ao vivo e UI no navegador serão validados no equipamento alvo após instalação.
