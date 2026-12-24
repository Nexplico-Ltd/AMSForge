#!/bin/sh
# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
set -eu
[ "$(dpkg --print-architecture)" = amd64 ] || {
    echo 'error: minimal toolchain supports amd64 only' >&2; exit 2;
}
cat > /etc/apt/sources.list.d/ubuntu.sources <<'SOURCES'
Types: deb
URIs: https://snapshot.ubuntu.com/ubuntu/20250115T000000Z/
Suites: noble noble-updates noble-security
Components: main universe
Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg
SOURCES
printf '%s\n' 'Acquire::Check-Valid-Until "false";' > /etc/apt/apt.conf.d/99amsforge-snapshot
apt-get -o APT::Update::Error-Mode=any update
DEBIAN_FRONTEND=noninteractive apt-get install --yes --no-install-recommends python3=3.12.3-0ubuntu2 ca-certificates=20240203
