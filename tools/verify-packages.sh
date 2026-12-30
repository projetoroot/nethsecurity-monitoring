#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Verify the current release and preserved per-package historical checksums.
set -eu
cd "$(dirname "$0")/.."
(
    cd packages
    sha256sum -c SHA256SUMS
    for file in *.apk.sha256; do
        sha256sum -c "$file"
    done
    for file in projeto-root-nethsecurity-temperature-1.0.11-r0.apk projeto-root-nethsecurity-energy-1.0.6-r0.apk projeto-root-nethsecurity-network-health-1.2.0-r0.apk; do
        test -f "$file"
        test -f "$file.sha256"
        grep -F "  $file" SHA256SUMS >/dev/null
    done
)
cmp temperature/src/manifest.json energy/src/base-manifest.json
cmp temperature/src/manifest.json network-health/src/base-manifest.json
printf '%s\n' 'OK: checksums and common compatibility manifests.'
