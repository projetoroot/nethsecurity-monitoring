#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Verify release checksums and the shared compatibility manifest offline.
set -eu
cd "$(dirname "$0")/.."
(
    cd packages
    sha256sum -c SHA256SUMS
    sha256sum -c projeto-root-nethsecurity-temperature-1.0.6-r0.apk.sha256
    sha256sum -c projeto-root-nethsecurity-energy-1.0.1-r0.apk.sha256
)
cmp temperature/src/manifest.json energy/src/base-manifest.json
printf '%s\n' 'OK: checksums and shared compatibility manifest.'
