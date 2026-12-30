#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
BASE=$(pwd)
APK=${APK:-apk}
OUT=${OUT:-$BASE/dist}
NAME=projeto-root-nethsecurity-energy
VERSION=${VERSION:-1.0.6-r0}
[ "$(id -u)" = 0 ] || { echo "Use namespace de usuário root." >&2; exit 1; }
mkdir -p "$OUT"
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT HUP INT TERM
lib="$stage/usr/lib/$NAME"
install -d -m 755 "$lib" "$stage/usr/bin" "$stage/usr/share/doc/$NAME" "$stage/usr/share/licenses/$NAME"
install -m 755 src/collector.py "$lib/"
install -m 644 src/metrics.py src/energyctl.py src/telegraf.conf src/telegraf-json-v2.conf src/telegraf-legacy.conf src/base-manifest.json "$lib/"
install -m 755 src/nethsecurity-energy "$stage/usr/bin/"
install -m 644 README.md "$stage/usr/share/doc/$NAME/"
install -m 644 LICENSES/*.txt "$stage/usr/share/licenses/$NAME/"
chown -R 0:0 "$stage"
chmod 755 "$stage"
set -- mkpkg --compat 3.0.5 --info "name:$NAME" --info "version:$VERSION" \
  --info "arch:x86_64" --info "description:Intel RAPL energy monitoring for NethSecurity" \
  --info "license:GPL-3.0-or-later" \
  --info "depends:projeto-root-nethsecurity-temperature=1.0.11-r0 telegraf victoria-metrics" \
  --files "$stage" --output "$OUT/$NAME-$VERSION.apk" \
  --script "post-install:$BASE/hooks/post-install" --script "post-upgrade:$BASE/hooks/post-install" \
  --script "pre-deinstall:$BASE/hooks/pre-deinstall"
if [ -n "${SIGN_KEY:-}" ]; then "$APK" --sign-key "$SIGN_KEY" "$@"; else "$APK" "$@"; fi
(cd "$OUT" && sha256sum "$NAME-$VERSION.apk" > "$NAME-$VERSION.apk.sha256")
