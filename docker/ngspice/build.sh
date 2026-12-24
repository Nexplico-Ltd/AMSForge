#!/bin/sh
# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
set -eu

prefix=${1:?usage: build.sh PREFIX}
script_dir=$(CDPATH= cd "$(dirname "$0")" && pwd)
source_lock=${script_dir}/source.json
patch_file=${script_dir}/reset-save-none.patch
discontinuity_patch=${script_dir}/external-discontinuity.patch
crossing_patch=${script_dir}/crossing-refinement.patch
source_cross_patch=${script_dir}/source-cross.patch
expected_prefix=/opt/amsforge/tools/ngspice-storage
[ "${prefix}" = "${expected_prefix}" ] || {
    printf 'error: configured ngspice prefix must be %s\n' "${expected_prefix}" >&2
    exit 2
}

python3 - "${source_lock}" "${patch_file}" "${discontinuity_patch}" "${crossing_patch}" "${source_cross_patch}" <<'PY'
import hashlib
import json
import sys
from pathlib import Path
lock = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
patch_hash = hashlib.sha256(Path(sys.argv[2]).read_bytes()).hexdigest()
if lock["patch_sha256"] != patch_hash:
    raise SystemExit("error: ngspice patch digest does not match source lock")
if lock['discontinuity_patch_sha256'] != hashlib.sha256(Path(sys.argv[3]).read_bytes()).hexdigest():
    raise SystemExit('error: ngspice discontinuity patch digest does not match source lock')
if lock['crossing_patch_sha256'] != hashlib.sha256(Path(sys.argv[4]).read_bytes()).hexdigest():
    raise SystemExit('error: ngspice crossing patch digest does not match source lock')
if lock['source_cross_patch_sha256'] != hashlib.sha256(Path(sys.argv[5]).read_bytes()).hexdigest():
    raise SystemExit('error: ngspice source cross patch digest does not match source lock')
if lock["upstream_revision"] != "80d22fc802557f8068d83637be905e1536e1c2a4":
    raise SystemExit("error: unsupported ngspice source revision")
PY

work=$(mktemp -d "${TMPDIR:-/tmp}/amsforge-ngspice-build.XXXXXXXX")
trap 'rm -rf "${work}"' EXIT HUP INT TERM
archive=${work}/ngspice.tar.gz
curl --fail --location --silent --show-error \
    https://codeload.github.com/imr/ngspice/tar.gz/80d22fc802557f8068d83637be905e1536e1c2a4 \
    --output "${archive}"
expected_archive=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["source_archive_sha256"])' "${source_lock}")
actual_archive=$(sha256sum "${archive}" | cut -d ' ' -f 1)
[ "${actual_archive}" = "${expected_archive}" ] || {
    printf '%s\n' 'error: ngspice source archive digest mismatch' >&2
    exit 1
}
mkdir "${work}/source"
tar -xzf "${archive}" --strip-components=1 -C "${work}/source"
patch --batch --fuzz=0 --dry-run -p1 -d "${work}/source" -i "${patch_file}"
patch --batch --fuzz=0 -p1 -d "${work}/source" -i "${patch_file}"
patch --batch --fuzz=0 --dry-run -p1 -d "${work}/source" -i "${discontinuity_patch}"
patch --batch --fuzz=0 -p1 -d "${work}/source" -i "${discontinuity_patch}"
patch --batch --fuzz=0 --dry-run -p1 -d "${work}/source" -i "${crossing_patch}"
patch --batch --fuzz=0 -p1 -d "${work}/source" -i "${crossing_patch}"
patch --batch --fuzz=0 -p1 -d "${work}/source" -i "${source_cross_patch}"
mkdir "${work}/build"
cd "${work}/source"
./autogen.sh
cd "${work}/build"
configure_args=$(python3 - "${source_lock}" <<'PY'
import json
import shlex
import sys
print(shlex.join(json.load(open(sys.argv[1]))["configure_args"]))
PY
)
CFLAGS='-O2 -g0' "${work}/source/configure" ${configure_args}
make -j2
make install

library_link=${prefix}/lib/libngspice.so
[ -f "${library_link}" ] || {
    printf 'error: shared ngspice library was not installed at %s\n' "${library_link}" >&2
    exit 1
}
library=$(readlink -f "${library_link}")
patch_sha256=$(sha256sum "${patch_file}" | cut -d ' ' -f 1)
library_sha256=$(sha256sum "${library}" | cut -d ' ' -f 1)
python3 - "${source_lock}" "${library}" "${patch_sha256}" "${library_sha256}" <<'PY'
import json
import sys
from pathlib import Path
lock = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
manifest = {
    "schema_version": lock["schema_version"],
    "capability": lock["capability"],
    "upstream_revision": lock["upstream_revision"],
    "source_archive_sha256": lock["source_archive_sha256"],
    "patch_sha256": sys.argv[3],
    "configure_args": lock["configure_args"],
    "library_sha256": sys.argv[4],
}
Path(sys.argv[2] + ".storage.json").write_text(
    json.dumps(manifest, sort_keys=True, indent=2) + "\n", encoding="utf-8"
)
discontinuity = {
    'schema_version': 1, 'capability': 'external-discontinuity-v1',
    'upstream_revision': lock['upstream_revision'],
    'source_archive_sha256': lock['source_archive_sha256'],
    'storage_patch_sha256': lock['patch_sha256'],
    'discontinuity_patch_sha256': lock['discontinuity_patch_sha256'],
    'configure_args': lock['configure_args'], 'library_sha256': sys.argv[4],
}
Path(sys.argv[2] + '.discontinuity.json').write_text(
    json.dumps(discontinuity, sort_keys=True, indent=2) + '\n', encoding='utf-8')
crossing = {**discontinuity, 'capability': 'accepted-crossing-refinement-v1',
            'crossing_patch_sha256': lock['crossing_patch_sha256']}
Path(sys.argv[2] + '.crossing.json').write_text(
    json.dumps(crossing, sort_keys=True, indent=2) + '\n', encoding='utf-8')
PY
python3 "${script_dir}/qualify-source-cross.py" "${library}" "${source_lock}"
cp "${work}/source/COPYING" "${prefix}/share/ngspice-COPYING"
printf '%s\n' "Installed patched ngspice shared library: ${library}" \
    "Library SHA-256: ${library_sha256}" \
    "Patch SHA-256: ${patch_sha256}"
