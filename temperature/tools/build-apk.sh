#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Build with apk-tools 3.x (mkpkg enabled). Run as root or in a root user namespace.
set -eu
cd "$(dirname "$0")/.."
BASE=$(pwd)
APK=${APK:-apk}
VERSION=${VERSION:-1.0.11-r0}
COMPAT=${COMPAT:-3.0.5}
NAME=projeto-root-nethsecurity-temperature
OUT="${OUT:-$BASE/dist}"
[ "$(id -u)" = 0 ] || { echo "Execute em container root ou unshare -Ur (arquivos devem pertencer a root)." >&2; exit 1; }
mkdir -p "$OUT"
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT HUP INT TERM
lib="$stage/usr/lib/$NAME"
install -d -m 755 "$lib/patches" "$stage/usr/bin" "$stage/usr/share/doc/$NAME" "$stage/usr/share/licenses/$NAME"
install -m 644 src/installer.py src/manifest.json src/manifest-1.0.2.json src/manifest-1.0.4.json src/manifest-1.0.5.json src/manifest-1.0.6.json src/manifest-1.0.7.json src/manifest-1.0.8.json src/manifest-1.0.9.json src/manifest-1.0.10.json src/temperature.yaml "$lib/"
install -m 644 src/patches/build.py src/patches/*.txt "$lib/patches/"
install -m 755 src/nethsecurity-temperature "$stage/usr/bin/nethsecurity-temperature"
install -m 644 README.md "$stage/usr/share/doc/$NAME/README.md"
install -m 644 LICENSES/*.txt "$stage/usr/share/licenses/$NAME/"
chown -R 0:0 "$stage"
chmod 755 "$stage"
# OpenWrt package files and package hooks, not replacements of package-manager-owned ns-ui files.
set -- mkpkg --compat "$COMPAT" --info "name:$NAME" --info "version:$VERSION" \
  --info "arch:x86_64" --info "description:Hardware temperature graphs, alerts and web settings for verified NethSecurity 8.9.0 build" \
  --info "license:GPL-2.0-only AND GPL-3.0-or-later" \
  --info "depends:ns-ui=2.33.2-r1 telegraf victoria-metrics lm-sensors" \
  --files "$stage" --output "$OUT/$NAME-$VERSION.apk" \
  --script "pre-install:$BASE/hooks/pre-install" --script "post-install:$BASE/hooks/post-install" \
  --script "pre-upgrade:$BASE/hooks/pre-upgrade" --script "post-upgrade:$BASE/hooks/post-install" \
  --script "pre-deinstall:$BASE/hooks/pre-deinstall"
if [ -n "${SIGN_KEY:-}" ]; then
  "$APK" --sign-key "$SIGN_KEY" "$@"
else
  "$APK" "$@"
fi
(cd "$OUT" && sha256sum "$NAME-$VERSION.apk" > "$NAME-$VERSION.apk.sha256")
echo "APK: $OUT/$NAME-$VERSION.apk"
