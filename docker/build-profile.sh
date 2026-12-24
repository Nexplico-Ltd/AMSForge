#!/bin/sh
# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
# Build one profile from a clean exported context and shared native inputs.
set -eu
launcher=${1:?usage: build-profile.sh LAUNCHER DOCKERFILE IMAGE CONTEXT REVISION}
dockerfile=${2:?}; image=${3:?}; context=${4:?}; revision=${5:?}
case "${launcher}" in docker|podman) ;; *) echo 'error: unsupported launcher' >&2; exit 2 ;; esac
python3 "${context}/docker/toolchain.py" validate --lock "${context}/docker/toolchain.lock.json" --architecture amd64
inputs=$(python3 "${context}/docker/toolchain.py" input-digest --context "${context}")
native_image="localhost/amsforge-toolchain:${inputs}"
evidence_base=${AMSFORGE_BUILD_EVIDENCE_DIR:-$(pwd)/artifacts/native-builds}
mkdir -p "${evidence_base}"
evidence=$(mktemp -d "${evidence_base}/${launcher}-${inputs}.XXXXXXXX")
base=$(python3 -c 'import json,sys; lock=json.load(open(sys.argv[1])); print(lock["base_image"]+"@"+lock["base_digest"])' "${context}/docker/toolchain.lock.json")
# Include the engine storage filesystem when it is locally observable.
if [ "${launcher}" = docker ]; then
    storage=$(docker info --format '{{.DockerRootDir}}')
else
    storage=$(podman info --format '{{.Store.GraphRoot}}')
fi
measure() {
    name=$1; shift
    if [ -d "${storage}" ]; then
        python3 "${context}/scripts/release/runner_measure.py" --output "${evidence}/${name}.json" \
            --storage-path "${context}" --storage-path "${storage}" -- "$@"
    else
        python3 "${context}/scripts/release/runner_measure.py" --output "${evidence}/${name}.json" \
            --storage-path "${context}" -- "$@"
    fi
}
measure pull "${launcher}" pull "${base}"
# Verify an existing native image even if its intermediate build cache was evicted.
if "${launcher}" image inspect "${native_image}" >/dev/null 2>&1; then
    measure native-build "${launcher}" run --rm --network none \
        --volume "${context}/docker/toolchain.lock.json:/tmp/amsforge-current-lock.json:ro" \
        --entrypoint sh "${native_image}" -eu -c \
        'test "$(cat /opt/amsforge/toolchain/input-sha256.txt)" = "$1"
         python3 /opt/amsforge/toolchain.py verify-record --root /opt/amsforge --lock /tmp/amsforge-current-lock.json --record /opt/amsforge/toolchain-record.json' \
        sh "${inputs}"
else
    measure native-build "${launcher}" build --file "${context}/docker/toolchain/Dockerfile" --tag "${native_image}" "${context}"
fi
measure profile-build "${launcher}" build --build-arg "AMSFORGE_TOOLCHAIN_IMAGE=${native_image}" \
    --build-arg "AMSFORGE_REVISION=${revision}" --build-arg AMSFORGE_SOURCE_DIRTY_STATE=clean \
    --file "${context}/${dockerfile}" --tag "${image}" "${context}"
"${launcher}" image inspect --format '{{.Size}}' "${image}" > "${evidence}/image-size-bytes.txt"
"${launcher}" image inspect --format '{{.Id}}' "${image}" > "${evidence}/image-id.txt"
"${launcher}" version > "${evidence}/launcher-version.txt"
