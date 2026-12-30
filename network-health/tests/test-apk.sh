#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
APK=${APK:-apk}
OLD_TEMPERATURE_APK=${OLD_TEMPERATURE_APK:?provide Temperature 1.0.6 to 1.0.10 APK path}
OLD_ENERGY_APK=${OLD_ENERGY_APK:?provide Energy 1.0.1 to 1.0.5 APK path}
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
mkdir -p "$d/empty" "$d/root"
for token in ns-ui:2.33.2-r1 telegraf:1.40.4-r0 victoria-metrics:1.0-r0 lm-sensors:1.0-r0; do
 name=${token%:*}; version=${token#*:}
 "$APK" mkpkg --compat 3.0.5 --info "name:$name" --info "version:$version" --info arch:x86_64 --info "description:Fixture dependency" --files "$d/empty" --output "$d/$name.apk"
done
run_apk(){ "$APK" --root "$d/root" --arch x86_64 --repositories-file /dev/null --no-network --allow-untrusted --force-non-repository --no-scripts "$@"; }
t="$PWD/temperature/dist/projeto-root-nethsecurity-temperature-1.0.11-r0.apk"
e="$PWD/energy/dist/projeto-root-nethsecurity-energy-1.0.6-r0.apk"
n="$PWD/network-health/dist/projeto-root-nethsecurity-network-health-1.2.0-r0.apk"
run_apk add --initdb "$d/"*.apk "$OLD_TEMPERATURE_APK" "$OLD_ENERGY_APK"
if [ -n "${OLD_NETWORK_APK:-}" ]; then run_apk add "$OLD_NETWORK_APK"; fi
run_apk add "$t" "$e" "$n"
for bin in nethsecurity-temperature nethsecurity-energy nethsecurity-network-health; do test -x "$d/root/usr/bin/$bin"; done
for module in energy network-health; do
 cmp "$d/root/usr/lib/projeto-root-nethsecurity-$module/base-manifest.json" temperature/src/manifest.json
done
cmp "$d/root/usr/lib/projeto-root-nethsecurity-temperature/manifest-1.0.6.json" temperature/src/manifest-1.0.6.json
test -f "$d/root/usr/lib/projeto-root-nethsecurity-network-health/topology.py"
cmp "$d/root/usr/lib/projeto-root-nethsecurity-temperature/manifest-1.0.7.json" temperature/src/manifest-1.0.7.json
cmp "$d/root/usr/lib/projeto-root-nethsecurity-temperature/manifest-1.0.8.json" temperature/src/manifest-1.0.8.json
cmp "$d/root/usr/lib/projeto-root-nethsecurity-temperature/manifest-1.0.9.json" temperature/src/manifest-1.0.9.json
test -f "$d/root/usr/lib/projeto-root-nethsecurity-network-health/alerts.py"
test -f "$d/root/usr/lib/projeto-root-nethsecurity-network-health/gateway.py"
test -f "$d/root/usr/lib/projeto-root-nethsecurity-network-health/wan.py"
cmp "$d/root/usr/lib/projeto-root-nethsecurity-temperature/manifest-1.0.10.json" temperature/src/manifest-1.0.10.json
run_apk del projeto-root-nethsecurity-network-health
test ! -e "$d/root/usr/bin/nethsecurity-network-health"
test -x "$d/root/usr/bin/nethsecurity-temperature"
test -x "$d/root/usr/bin/nethsecurity-energy"
echo 'PASS: joint upgrade/install of all modules, then independent removal (hooks disabled in sandbox)'
