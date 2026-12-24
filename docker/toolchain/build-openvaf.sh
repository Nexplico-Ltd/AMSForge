#!/bin/sh
# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
set -eu
script_dir=$(CDPATH= cd "$(dirname "$0")" && pwd)
lock=${script_dir}/../toolchain.lock.json
work=$(mktemp -d /tmp/amsforge-openvaf.XXXXXXXX)
trap 'rm -rf "${work}"' EXIT HUP INT TERM
url=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["openvaf"]["source_url"])' "${lock}")
checksum=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["openvaf"]["archive_sha256"])' "${lock}")
curl --fail --location --retry 3 "${url}" --output "${work}/source.tar.gz"
python3 "${script_dir}/../toolchain.py" verify-archive --path "${work}/source.tar.gz" --sha256 "${checksum}"
mkdir "${work}/source"
tar -xzf "${work}/source.tar.gz" --strip-components=1 -C "${work}/source"
python3 - "${lock}" "${work}/source/Cargo.lock" "${script_dir}/openvaf-clang.patch" "${script_dir}/openvaf-gvn-call-equality.patch" "${script_dir}/openvaf-idt-initial-condition.patch" <<'PY'
import hashlib, json, sys
from pathlib import Path
lock=json.load(open(sys.argv[1]))['openvaf']
for filename, field in ((sys.argv[2], 'cargo_lock_sha256'), (sys.argv[3], 'patch_sha256'), (sys.argv[4], 'gvn_patch_sha256'), (sys.argv[5], 'idt_patch_sha256')):
    if hashlib.sha256(Path(filename).read_bytes()).hexdigest() != lock[field]:
        raise SystemExit(f'error: OpenVAF {field} mismatch')
PY
patch --batch --fuzz=0 --dry-run -p1 -d "${work}/source" -i "${script_dir}/openvaf-clang.patch"
patch --batch --fuzz=0 -p1 -d "${work}/source" -i "${script_dir}/openvaf-clang.patch"
patch --batch --fuzz=0 --dry-run -p1 -d "${work}/source" -i "${script_dir}/openvaf-gvn-call-equality.patch"
patch --batch --fuzz=0 -p1 -d "${work}/source" -i "${script_dir}/openvaf-gvn-call-equality.patch"
patch --batch --fuzz=0 --dry-run -p1 -d "${work}/source" -i "${script_dir}/openvaf-idt-initial-condition.patch"
patch --batch --fuzz=0 -p1 -d "${work}/source" -i "${script_dir}/openvaf-idt-initial-condition.patch"
cd "${work}/source"
export PATH=/usr/lib/llvm-16/bin:${PATH}
export LLVM_CONFIG=/usr/lib/llvm-16/bin/llvm-config CC=clang CXX=clang++
export CARGO_PROFILE_RELEASE_DEBUG=0 CARGO_PROFILE_RELEASE_INCREMENTAL=false
# Verify every LLVM system-library link before spending time compiling Rust.
printf '%s\n' 'int main(void) { return 0; }' > "${work}/link-probe.c"
cc "${work}/link-probe.c" -o "${work}/link-probe" $("${LLVM_CONFIG}" --link-static --system-libs)
cargo fetch --locked
if ! cargo test --offline --locked --release -p mir_opt call_equality -j2 > "${work}/gvn-tests.log" 2>&1; then
    cat "${work}/gvn-tests.log"
    exit 1
fi
cat "${work}/gvn-tests.log"
cargo build --offline --locked --release --bin openvaf -j2
prefix=/opt/amsforge/tools/openvaf
mkdir -p "${prefix}/bin" "${prefix}/share"
cp target/release/openvaf "${prefix}/bin/openvaf"
strip --strip-debug "${prefix}/bin/openvaf"
cp LICENSE "${prefix}/share/LICENSE"
cp -R copyright "${prefix}/share/"
cp Cargo.lock "${prefix}/share/Cargo.lock"
cp "${script_dir}/openvaf-clang.patch" "${prefix}/share/"
cp "${script_dir}/openvaf-gvn-call-equality.patch" "${script_dir}/openvaf-idt-initial-condition.patch" "${work}/gvn-tests.log" "${prefix}/share/"
[ "$("${prefix}/bin/openvaf" --version)" = 'openvaf 23.5.0' ]
