# Validação e limitações

## Evidência no equipamento de referência

O operador confirmou o funcionamento dos dois pacotes (Temperature 1.0.6-r0 e Energy 1.0.1-r0) no NethSecurity 8.9.0, ns-ui 2.33.2-r1, Intel Celeron J1900 x86_64, kernel 6.12.112. No caso de Energy, a rotina de instalação confirmou a leitura RAPL, o parser json_v2 e a presença das amostras no VictoriaMetrics. A validação no firewall foi realizada pelo operador, não por acesso remoto do gerador dos arquivos.

Um exemplo de saída observada, sem identificadores de rede:

```text
Parser: json_v2
Estado: ativo
Fonte: Intel RAPL, pacote CPU/SoC. Não é o consumo total na tomada.
package package-0 faixa do contador: 137438953440 µJ
core core faixa do contador: 137438953440 µJ
Pacote CPU/SoC: 0.577 W
Núcleos (incluídos): 0.383 W
```

Os valores acima são uma amostra específica, não uma expectativa de consumo para outros equipamentos. Não há medições de toda a fonte de alimentação.

## Testes offline

- Temperature 1.0.6: 43 testes Python executados com os originais do build fornecidos pelo operador e fontes anteriores necessárias aos testes de migração, além do teste Node do formulário térmico.
- Energy 1.0.1: 26 testes Python, inclusive fallback de parser, contrato JSON, TOML, leitura de contadores simulados, consultas, ativação e rollback.
- Pacotes APK v3: verificação, instalação, atualização e remoção em raiz isolada usando dependências fictícias, sem scripts de manutenção, para validar o formato e os arquivos. Não instale os pacotes fictícios no firewall.
- A cópia disponibilizada neste repositório preserva os APKs que foram homologados. Não foram alterados os fontes executáveis nem recompilados os binários para esta organização.

Para executar os testes públicos:

```sh
python3 temperature/tests/test_extension.py
node temperature/tests/test_ui.cjs
python3 energy/tests/test_energy.py
sh tools/verify-packages.sh
```

A integração térmica completa requer arquivos originais de um build autorizado e, para testes de migração, fontes históricas. Esses arquivos não são redistribuídos. Os testes que dependem de originais são ignorados quando eles não são informados.

Para testes de APK usando apenas os binários publicados em uma raiz temporária, copie-os para os diretórios de build esperados (sem instalar no host):

```sh
mkdir -p temperature/dist energy/dist
cp packages/projeto-root-nethsecurity-temperature-1.0.6-r0.apk* temperature/dist/
cp packages/projeto-root-nethsecurity-energy-1.0.1-r0.apk* energy/dist/
APK=/caminho/absoluto/para/apk unshare -Ur sh temperature/tests/test-apk.sh
APK=/caminho/absoluto/para/apk \
  THERMAL_APK="$PWD/packages/projeto-root-nethsecurity-temperature-1.0.6-r0.apk" \
  unshare -Ur sh energy/tests/test-apk.sh
```

## Limitações

- Patches específicos de uma compilação de ns-ui; firmware futuro exige nova análise. O instalador se recusa a alterar arquivos desconhecidos.
- Regras de sensores ausentes projetadas para quatro núcleos e dois sensores SoC do equipamento de referência.
- Energy validado em sistema de um único pacote RAPL. O core é opcional e não se soma ao pacote; outros domínios e múltiplos sockets não são suportados.
- O histórico segue a retenção do VictoriaMetrics, com consultas de até sete dias e lacunas sem preenchimento.
- Sem medição na tomada, tarifação elétrica, estimativa de consumo total ou alertas energéticos nesta versão.
- Sem assinatura de publicador nos APKs disponibilizados; o checksum não garante autenticidade do mantenedor. A assinatura deve ser preparada para distribuição pública conforme o guia de publicação.
