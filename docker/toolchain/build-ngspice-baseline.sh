#!/bin/sh
# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
set -eu
script_dir=$(CDPATH= cd "$(dirname "$0")" && pwd)
lock=${script_dir}/../toolchain.lock.json
work=$(mktemp -d /tmp/amsforge-ngspice-baseline.XXXXXXXX)
trap 'rm -rf "${work}"' EXIT HUP INT TERM
url=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["ngspice"]["source_url"])' "${lock}")
checksum=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["ngspice"]["archive_sha256"])' "${lock}")
curl --fail --location --retry 3 "${url}" --output "${work}/source.tar.gz"
python3 "${script_dir}/../toolchain.py" verify-archive --path "${work}/source.tar.gz" --sha256 "${checksum}"
mkdir "${work}/source"
tar -xzf "${work}/source.tar.gz" --strip-components=1 -C "${work}/source"
cd "${work}/source"
./autogen.sh
prefix=/opt/amsforge/tools/ngspice-baseline
for mode in executable shared; do
    mkdir "${work}/${mode}"
    cd "${work}/${mode}"
    shared_flag=
    if [ "${mode}" = shared ]; then shared_flag=--with-ngshared; fi
    CFLAGS='-O2 -g0' "${work}/source/configure" --prefix="${prefix}" \
        --without-x --with-readline=no --enable-xspice --enable-osdi --enable-klu ${shared_flag}
    make -j2
    make install
 done
mkdir -p "${prefix}/share"
cp "${work}/source/COPYING" "${prefix}/share/COPYING"
