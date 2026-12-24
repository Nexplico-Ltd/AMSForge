#!/bin/sh
# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
set -eu
script_dir=$(CDPATH= cd "$(dirname "$0")" && pwd)
root=$(CDPATH= cd "${script_dir}/../.." && pwd)
lock=${script_dir}/../toolchain.lock.json
prefix=${AMSFORGE_FST_PREFIX:-/opt/amsforge/tools/fst}
work=$(mktemp -d /tmp/amsforge-fst.XXXXXXXX)
trap 'rm -rf "${work}"' EXIT HUP INT TERM
url=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["libfst"]["source_url"])' "${lock}")
checksum=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["libfst"]["archive_sha256"])' "${lock}")
if [ -n "${AMSFORGE_FST_SOURCE_ARCHIVE:-}" ]; then
    cp "${AMSFORGE_FST_SOURCE_ARCHIVE}" "${work}/source.tar.gz"
else
    curl --fail --location --retry 3 "${url}" --output "${work}/source.tar.gz"
fi
python3 "${script_dir}/../toolchain.py" verify-archive --path "${work}/source.tar.gz" --sha256 "${checksum}"
mkdir "${work}/source"
tar -xzf "${work}/source.tar.gz" --strip-components=1 -C "${work}/source"
mkdir -p "${prefix}/lib" "${prefix}/bin" "${prefix}/share"
cd "${work}/source/src"
cc -O2 -g0 -D_GNU_SOURCE -DHAVE_FSEEKO -DHAVE_REALPATH -fPIC -shared \
    "-ffile-prefix-map=${work}=." fstapi.c fastlz.c lz4.c -lz \
    -Wl,-soname,libfst.so.1 -o "${prefix}/lib/libfst.so.1"
ln -sfn libfst.so.1 "${prefix}/lib/libfst.so"
for role in writer reader; do
    if [ "${role}" = writer ]; then executable=amsforge-fst-writer; else executable=amsforge-fst-read; fi
    cc -O2 -g0 -D_GNU_SOURCE -I "${work}/source/src" "-ffile-prefix-map=${root}=." \
        "${root}/native/fst/${role}.c" -L "${prefix}/lib" '-Wl,-rpath,$ORIGIN/../lib' \
        -lfst -o "${prefix}/bin/${executable}"
done
cp "${work}/source/LICENSE" "${prefix}/share/LICENSE"
python3 - "${prefix}" "${lock}" "${root}/native/fst" <<'PY'
import hashlib
import json
from pathlib import Path
import sys
prefix, lock, helpers = map(Path, sys.argv[1:])
def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()
identity = {'schema_version': '1.0', 'source': json.loads(lock.read_text())['libfst'],
            'profile': 'single-thread-lz4-fixed-header-v1', 'flush_interval_values': 4096,
            'files': {name: digest(prefix/name) for name in ('lib/libfst.so.1', 'bin/amsforge-fst-writer', 'bin/amsforge-fst-read', 'share/LICENSE')},
            'helper_sources': {name: digest(helpers/name) for name in ('writer.c', 'reader.c')}}
(prefix/'share/fst-identity.json').write_text(json.dumps(identity, sort_keys=True, indent=2)+'\n')
PY
