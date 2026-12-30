#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
APK=${APK:-apk}
THERMAL_APK=${THERMAL_APK:?Provide absolute path to the Temperature 1.0.11 APK}
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
mkdir -p "$d/empty" "$d/root"
for token in ns-ui:2.33.2-r1 telegraf:1.0-r0 victoria-metrics:1.0-r0 lm-sensors:1.0-r0; do
 name=${token%:*}; version=${token#*:}
 "$APK" mkpkg --compat 3.0.5 --info "name:$name" --info "version:$version" --info arch:x86_64 --info "description:Dummy test dependency" --files "$d/empty" --output "$d/$name.apk"
done
p="$PWD/dist/projeto-root-nethsecurity-energy-1.0.6-r0.apk"
"$APK" --allow-untrusted verify "$p"
run_apk() { "$APK" --root "$d/root" --arch x86_64 --repositories-file /dev/null --no-network --allow-untrusted --force-non-repository --no-scripts "$@"; }
run_apk add --initdb "$d/"*.apk "$THERMAL_APK"
if [ -n "${OLD_ENERGY_APK:-}" ]; then
    run_apk add "$OLD_ENERGY_APK"
fi
run_apk add "$p"
"$APK" --root "$d/root" --repositories-file /dev/null --no-network info -L projeto-root-nethsecurity-energy
test -x "$d/root/usr/bin/nethsecurity-energy"
test -x "$d/root/usr/lib/projeto-root-nethsecurity-energy/collector.py"
for conf in telegraf.conf telegraf-json-v2.conf telegraf-legacy.conf; do
    cmp "$d/root/usr/lib/projeto-root-nethsecurity-energy/$conf" "src/$conf"
done
cmp "$d/root/usr/lib/projeto-root-nethsecurity-energy/base-manifest.json" src/base-manifest.json
run_apk del projeto-root-nethsecurity-energy
test ! -e "$d/root/usr/bin/nethsecurity-energy"
test -x "$d/root/usr/bin/nethsecurity-temperature"
echo 'PASS: APK verify, dependencies, add, payload, del and temperature retained (hooks disabled)'
