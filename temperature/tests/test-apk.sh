#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
APK=${APK:-apk}
testdir=$(mktemp -d)
trap 'rm -rf "$testdir"' EXIT
mkdir -p "$testdir/root" "$testdir/empty"
for token in ns-ui:2.33.2-r1 telegraf:1.0-r0 victoria-metrics:1.0-r0 lm-sensors:1.0-r0; do
 name=${token%:*}; version=${token#*:}
 "$APK" mkpkg --compat 3.0.5 --info "name:$name" --info "version:$version" --info arch:x86_64 --info "description:Dummy test dependency" --files "$testdir/empty" --output "$testdir/$name.apk"
done
p="$PWD/dist/projeto-root-nethsecurity-temperature-1.0.11-r0.apk"
"$APK" --allow-untrusted verify "$p"
if [ -n "${OLD_APK:-}" ]; then
 "$APK" --root "$testdir/root" --arch x86_64 --repositories-file /dev/null --no-network --allow-untrusted --force-non-repository --no-scripts add --initdb "$testdir/"*.apk "$OLD_APK"
 "$APK" --root "$testdir/root" --arch x86_64 --repositories-file /dev/null --no-network --allow-untrusted --force-non-repository --no-scripts add "$p"
else
 "$APK" --root "$testdir/root" --arch x86_64 --repositories-file /dev/null --no-network --allow-untrusted --force-non-repository --no-scripts add --initdb "$testdir/"*.apk "$p"
fi
"$APK" --root "$testdir/root" --repositories-file /dev/null --no-network info -L projeto-root-nethsecurity-temperature
test -x "$testdir/root/usr/bin/nethsecurity-temperature"
cmp "$testdir/root/usr/lib/projeto-root-nethsecurity-temperature/manifest.json" src/manifest.json
test "$(stat -c '%u:%g' "$testdir/root/usr/bin/nethsecurity-temperature")" = 0:0
"$APK" --root "$testdir/root" --repositories-file /dev/null --no-network --no-scripts del projeto-root-nethsecurity-temperature
test ! -e "$testdir/root/usr/bin/nethsecurity-temperature"
echo "PASS: APK v3 verify, add, payload/owner, info, del (scripts disabled; dummy dependencies)"
