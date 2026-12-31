#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Verifica antes do resolvedor de dependências do APK.
set -eu
cd "$(dirname "$0")"
package=projeto-root-nethsecurity-monitoring-vm-1.2.0-r1.apk
echo "==============================================="
echo "Projeto Root | NethSecurity Monitoring VM 1.2.0-r1"
echo "Requisitos obrigatórios:"
echo "  NethSecurity: 8.9.0"
echo "  ns-ui:        2.33.2-r1"
echo "  Plataforma:   VM QEMU/KVM x86_64"
echo "==============================================="
[ "$(id -u)" = 0 ] || { echo "ERRO: execute como root." >&2; exit 1; }
release=$(awk '/^PRETTY_NAME=/{sub(/^PRETTY_NAME=/,"");gsub(/^"|"$/,"");print;exit}' /etc/os-release 2>/dev/null || :)
ui=$(apk info -L ns-ui 2>/dev/null | awk '/^ns-ui-.* contains:$/ {sub(/^ns-ui-/,"");sub(/ contains:$/,"");print;exit}')
echo "Firmware instalado: ${release:-não identificado}"
echo "ns-ui instalado: ${ui:-não identificado}"
case "$release" in
  "NethSecurity 8.9.0"|"NethSecurity-8.9.0") ;;
  *) echo "ERRO: atualize oficialmente o firmware para NethSecurity 8.9.0." >&2; exit 1 ;;
esac
if [ "$ui" != "2.33.2-r1" ]; then
  echo "ERRO: ns-ui incompatível. É obrigatório instalar ns-ui 2.33.2-r1 pelos canais oficiais." >&2
  exit 1
fi
if [ -f /mnt/data/nethsecurity-temperature/apk-gerencia/vm-package-owner.json ]; then
  echo "ERRO: desative a integração VM antes de instalar ou atualizar." >&2
  exit 1
fi
sha256sum -c "$package.sha256"
exec apk add --allow-untrusted "./$package"
