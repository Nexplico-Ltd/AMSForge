#!/bin/sh
# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
# Build the locked toolchain image from the committed files and copy its tools
# to the host, so host tests use the same ngspice, OpenVAF and FST binaries as
# the profile images. The host must be compatible with the image (Ubuntu 24.04).
set -eu
launcher=${1:?usage: install_native_tools.sh LAUNCHER DESTINATION}
destination=${2:?usage: install_native_tools.sh LAUNCHER DESTINATION}
case "${launcher}" in docker|podman) ;; *) echo 'error: unsupported launcher' >&2; exit 2 ;; esac
if [ -e "${destination}/tools" ]; then
    echo "error: ${destination}/tools already exists" >&2
    exit 2
fi
root=$(CDPATH='' cd -- "$(dirname -- "$0")/../.." && pwd)
context=$(mktemp -d)
container=
cleanup() {
    if [ -n "${container}" ]; then "${launcher}" rm "${container}" >/dev/null; fi
    rm -rf -- "${context}"
}
trap cleanup EXIT
git -C "${root}" archive HEAD | tar -x -C "${context}"
inputs=$(python3 "${context}/docker/toolchain.py" input-digest --context "${context}")
image="localhost/amsforge-toolchain:${inputs}"
"${launcher}" build --file "${context}/docker/toolchain/Dockerfile" --tag "${image}" "${context}"
container=$("${launcher}" create "${image}")
mkdir -p "${destination}"
# The image path is /opt/amsforge/tools; several tests use it as their default.
"${launcher}" cp "${container}:/opt/amsforge/tools" "${destination}/tools"
