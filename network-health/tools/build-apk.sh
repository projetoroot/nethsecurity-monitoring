#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
set -eu
cd "$(dirname "$0")/.."
BASE=$(pwd)
APK=${APK:-apk}
OUT=${OUT:-$BASE/dist}
NAME=projeto-root-nethsecurity-network-health
VERSION=${VERSION:-1.2.0-r0}
[ "$(id -u)" = 0 ] || { echo "Execute em namespace de usuário root ou container root." >&2; exit 1; }
mkdir -p "$OUT"
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT HUP INT TERM
lib="$stage/usr/lib/$NAME"
install -d -m 755 "$lib" "$stage/usr/bin" "$stage/usr/share/doc/$NAME" "$stage/usr/share/licenses/$NAME"
install -m 755 src/collector.py "$lib/"
install -m 644 src/alerts.py src/gateway.py src/wan.py src/metrics.py src/topology.py src/networkctl.py src/telegraf.conf src/base-manifest.json "$lib/"
install -m 755 src/nethsecurity-network-health "$stage/usr/bin/"
install -m 644 README.md "$stage/usr/share/doc/$NAME/"
install -m 644 LICENSES/*.txt "$stage/usr/share/licenses/$NAME/"
chown -R 0:0 "$stage"
chmod 755 "$stage"
set -- mkpkg --compat 3.0.5 --info "name:$NAME" --info "version:$VERSION" \
  --info "arch:x86_64" --info "description:Read-only NIC, LACP and WAN health metrics for NethSecurity" \
  --info "license:GPL-3.0-or-later" \
  --info "depends:projeto-root-nethsecurity-temperature=1.0.11-r0 telegraf victoria-metrics" \
  --files "$stage" --output "$OUT/$NAME-$VERSION.apk" \
  --script "post-install:$BASE/hooks/post-install" --script "post-upgrade:$BASE/hooks/post-install" \
  --script "pre-deinstall:$BASE/hooks/pre-deinstall"
if [ -n "${SIGN_KEY:-}" ]; then "$APK" --sign-key "$SIGN_KEY" "$@"; else "$APK" "$@"; fi
(cd "$OUT" && sha256sum "$NAME-$VERSION.apk" > "$NAME-$VERSION.apk.sha256")
