#!/bin/sh
# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
set -eu

if [ "$#" -lt 4 ] || [ "$#" -gt 5 ]; then
    echo "usage: $0 WORKER_PACKAGE IMAGE REVISION TOOLCHAIN_RUNTIME_IMAGE [docker|podman]" >&2
    exit 2
fi
package=$(realpath "$1")
image=$2
revision=$3
toolchain_image=$4
launcher=${5:-docker}
case "$launcher" in docker|podman) ;; *) echo 'launcher must be docker or podman' >&2; exit 2 ;; esac
case "$revision" in
    *[!0-9a-f]*|'') echo 'revision must be a full lowercase commit hash' >&2; exit 2 ;;
esac
[ "${#revision}" -eq 40 ] || { echo 'revision must be a full lowercase commit hash' >&2; exit 2; }
[ -x "$package/amsforge-cosim-worker" ] || { echo 'worker package executable is missing' >&2; exit 2; }
[ -f "$package/identity.json" ] && [ -f "$package/package.json" ] || {
    echo 'worker package identity/inventory is missing' >&2; exit 2;
}
context=$(mktemp -d "${TMPDIR:-/tmp}/amsforge-native-image.XXXXXXXX")
trap 'rm -rf "$context"' EXIT HUP INT TERM
cp docker/Dockerfile.native-cosim-worker "$context/Dockerfile"
cp -a "$package" "$context/native-package"
"$launcher" build --file "$context/Dockerfile" --tag "$image" \
    --build-arg "AMSFORGE_NATIVE_COSIM_REVISION=$revision" \
    --build-arg "AMSFORGE_TOOLCHAIN_RUNTIME_IMAGE=$toolchain_image" "$context"
