#!/bin/sh
# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
set -eu

SCRIPT_DIR=$(CDPATH= cd "$(dirname "$0")" && pwd)
if [ -n "${AMSFORGE_HOME:-}" ]; then
    SOURCE_DIR=${AMSFORGE_HOME}/source
else
    SOURCE_DIR=$(dirname "${SCRIPT_DIR}")
fi

yaml_quote() {
    printf '%s' "$1" | sed 's/\\/\\\\/g; s/"/\\"/g'
}

emit() {
    key=$1
    value=$2
    printf '%s: "%s"\n' "${key}" "$(yaml_quote "${value}")"
}

first_nonempty_line() {
    sed -n '/[^[:space:]]/ {
        s/^[[:space:]]*//
        s/[[:space:]]*$//
        p
        q
    }'
}

probe_identity() {
    label=$1
    pattern=$2
    shift 2
    executable=$1

    if ! command -v "${executable}" >/dev/null 2>&1; then
        printf 'unavailable: %s command not found' "${label}"
        return
    fi

    if probe_output=$("$@" 2>&1); then
        probe_line=$(printf '%s\n' "${probe_output}" | sed -nE "${pattern}" | first_nonempty_line)
        if [ -n "${probe_line}" ]; then
            printf '%s' "${probe_line}"
        else
            printf 'unavailable: %s command returned no recognized version' "${label}"
        fi
    else
        probe_status=$?
        printf 'unavailable: %s command failed with status %s' "${label}" "${probe_status}"
    fi
}

checksum_file() {
    label=$1
    path=$2

    if [ ! -f "${path}" ]; then
        printf 'unavailable: %s file not found' "${label}"
        return
    fi
    if ! command -v sha256sum >/dev/null 2>&1; then
        printf 'unavailable: sha256sum command not found for %s' "${label}"
        return
    fi
    if checksum_output=$(sha256sum "${path}" 2>&1); then
        checksum=${checksum_output%% *}
        if [ -n "${checksum}" ]; then
            printf '%s' "${checksum}"
        else
            printf 'unavailable: %s checksum command returned no output' "${label}"
        fi
    else
        checksum_status=$?
        printf 'unavailable: %s checksum command failed with status %s' \
            "${label}" "${checksum_status}"
    fi
}

python_version=$(probe_identity "python3 version" 's/^[[:space:]]*(Python [0-9]+\.[0-9]+\.[0-9]+[^[:space:]]*)[[:space:]]*$/\1/p' python3 --version)
ngspice_version=$(probe_identity "ngspice version" 's/^[*[:space:]]*(ngspice[- ][0-9]+(\.[0-9]+)*)([[:space:]:].*)?$/\1/p' ngspice --version)
openvaf_version=$(probe_identity "openvaf version" 's/^[[:space:]]*([Oo]pen[Vv][Aa][Ff] [0-9]+\.[0-9]+\.[0-9]+[^[:space:]]*)([[:space:]].*)?$/\1/p' openvaf --version)

ngspice_shared_library=${AMSFORGE_NGSPICE_SHARED_LIBRARY:-}
if [ -z "${ngspice_shared_library}" ]; then
    for candidate in /opt/amsforge/tools/ngspice-storage/lib/libngspice.so* /foss/tools/ngspice/lib/libngspice.so*; do
        if [ -f "${candidate}" ]; then
            ngspice_shared_library=${candidate}
            break
        fi
    done
fi
ngspice_shared_library_sha256="unavailable: ngspice shared library not found"
if [ -n "${ngspice_shared_library}" ]; then
    if [ ! -f "${ngspice_shared_library}" ]; then
        ngspice_shared_library="unavailable: configured ngspice shared library not found"
        ngspice_shared_library_sha256="unavailable: ngspice shared library not found"
    elif ! command -v nm >/dev/null 2>&1; then
        ngspice_shared_library="unavailable: nm command not found for ngspice ABI probe"
        ngspice_shared_library_sha256="unavailable: ngspice ABI probe unavailable"
    elif symbol_output=$(nm -D --defined-only "${ngspice_shared_library}" 2>&1); then
        missing_symbol=
        for symbol in ngSpice_Init ngSpice_Init_Sync ngSpice_Command ngSpice_Circ ngSpice_running; do
            if ! printf '%s\n' "${symbol_output}" | awk '{print $NF}' | grep -Fxq "${symbol}"; then
                missing_symbol=${symbol}
                break
            fi
        done
        if [ -n "${missing_symbol}" ]; then
            ngspice_shared_library="unavailable: ngspice shared library is missing ${missing_symbol}"
            ngspice_shared_library_sha256="unavailable: ngspice ABI probe failed"
        else
            ngspice_shared_library=$(readlink -f "${ngspice_shared_library}")
            ngspice_shared_library_sha256=$(checksum_file "ngspice shared library" "${ngspice_shared_library}")
        fi
    else
        ngspice_shared_library="unavailable: ngspice shared library symbol probe failed"
        ngspice_shared_library_sha256="unavailable: ngspice ABI probe failed"
    fi
else
    ngspice_shared_library="unavailable: ngspice shared library not found"
fi

amsforge_python=python3
venv_python=${AMSFORGE_HOME:-/opt/amsforge}/venv/bin/python
if [ -x "${venv_python}" ]; then
    amsforge_python=${venv_python}
fi


# Ordinary-history libraries need no bounded-storage capability. A present
# capability manifest must pass the same verifier used by project execution.
ngspice_storage_capability="not enabled: bounded storage unverified"
ngspice_storage_manifest_sha256="not enabled: bounded storage unverified"
if [ -f "${ngspice_shared_library}.storage.json" ]; then
    if storage_identity=$("${amsforge_python}" -c '
from pathlib import Path
import sys
from amsforge.backends.ngspice.storage import verify_storage_capability
metadata = verify_storage_capability(Path(sys.argv[1]))
print(metadata["capability"])
print(metadata["manifest_sha256"])
' "${ngspice_shared_library}" 2>&1); then
        storage_name=$(printf '%s\n' "${storage_identity}" | sed -n '1p')
        storage_digest=$(printf '%s\n' "${storage_identity}" | sed -n '2p')
        if [ "${storage_name}" = circuit-scoped-save-none-v2 ] && \
            printf '%s\n' "${storage_digest}" | grep -Eq '^[0-9a-f]{64}$'; then
            ngspice_storage_capability=${storage_name}
            ngspice_storage_manifest_sha256=${storage_digest}
        else
            ngspice_storage_capability="unavailable: invalid bounded-storage probe output"
            ngspice_storage_manifest_sha256="unavailable: bounded-storage verification failed"
        fi
    else
        ngspice_storage_capability="unavailable: ngspice bounded-storage verification failed"
        ngspice_storage_manifest_sha256="unavailable: bounded-storage verification failed"
    fi
fi

amsforge_probe=$(
    probe_identity \
        "AMSForge package version" \
        '/^[0-9]+\.[0-9]+(\.[0-9]+)?([a-zA-Z0-9.+-]*)$/p' \
        "${amsforge_python}" \
        -c 'from importlib.metadata import version; print(version("amsforge"))'
)
case "${amsforge_probe}" in
    unavailable:*) amsforge_version=${amsforge_probe} ;;
    *) amsforge_version="AMSForge ${amsforge_probe}" ;;
esac

project_revision=${AMSFORGE_REVISION:-unresolved: source revision not supplied}
if [ -z "${AMSFORGE_HOME:-}" ]; then
    if ! command -v git >/dev/null 2>&1; then
        project_revision="unresolved: git command not found"
    elif revision_output=$(git -C "${SOURCE_DIR}" rev-parse HEAD 2>&1); then
        revision=$(printf '%s\n' "${revision_output}" | first_nonempty_line)
        if [ -n "${revision}" ]; then
            project_revision=${revision}
        else
            project_revision="unresolved: git revision command returned no output"
        fi
    else
        project_revision="unresolved: source revision is not available"
    fi
fi
if ! printf '%s\n' "${project_revision}" | grep -Eq '^([0-9a-f]{40}|[0-9a-f]{64})$'; then
    project_revision="unresolved: valid source revision not available"
fi

source_dirty_state=${AMSFORGE_SOURCE_DIRTY_STATE:-unresolved: build input state not supplied}
build_context_digest="unresolved: no built source context"
if [ -n "${AMSFORGE_HOME:-}" ]; then
    if [ -f "${AMSFORGE_HOME}/context.sha256" ]; then
        build_context_digest=$(cat "${AMSFORGE_HOME}/context.sha256")
    fi
elif source_status=$(git -C "${SOURCE_DIR}" status --porcelain --untracked-files=normal 2>/dev/null); then
    source_dirty_state=clean
    if [ -n "${source_status}" ]; then source_dirty_state=dirty; fi
fi
case "${source_dirty_state}" in
    clean|dirty) ;;
    *) source_dirty_state="unresolved: build input state not supplied" ;;
esac
if ! printf '%s\n' "${build_context_digest}" | grep -Eq '^sha256:[0-9a-f]{64}$'; then
    build_context_digest="unresolved: no valid built source context digest"
fi

runtime_profile=${AMSFORGE_RUNTIME_PROFILE:-}
case "${runtime_profile}" in
    amsforge-dev|amsforge-ci) ;;
    *) runtime_profile="unresolved: runtime profile must be amsforge-dev or amsforge-ci" ;;
esac
base_image=${AMSFORGE_BASE_IMAGE-docker.io/library/ubuntu:noble-20241015}
image_digest=${AMSFORGE_BASE_IMAGE_DIGEST-sha256:278628f08d4979fb9af9ead44277dbc9c92c2465922310916ad0c46ec9999295}
toolchain_lock_sha256="not applicable: historical reference image"
toolchain_record_sha256="not applicable: historical reference image"
toolchain_root=${AMSFORGE_HOME:-/opt/amsforge}
if [ "${base_image}" = 'docker.io/hpretl/iic-osic-tools:2025.01' ] && [ ! -f "${toolchain_root}/toolchain-record.json" ]; then
    if [ "${image_digest}" != 'sha256:cae99f40aa3c60354db4898950301dbc2b6f88aad439eaedb141c3ca67886d50' ]; then
        image_digest="unresolved: image digest does not match the historical contract"
    fi
else
    expected_base=docker.io/library/ubuntu:noble-20241015
    expected_digest=sha256:278628f08d4979fb9af9ead44277dbc9c92c2465922310916ad0c46ec9999295
    toolchain_lock_sha256="unavailable: native toolchain verification failed"
    toolchain_record_sha256="unavailable: native toolchain verification failed"
    if verified=$(python3 "${toolchain_root}/toolchain.py" verify-environment \
        --root "${toolchain_root}" --lock "${SOURCE_DIR}/docker/toolchain.lock.json" \
        --record "${toolchain_root}/toolchain-record.json" 2>/dev/null); then
        expected_base=$(printf '%s\n' "${verified}" | sed -n '1p')
        expected_digest=$(printf '%s\n' "${verified}" | sed -n '2p')
        toolchain_lock_sha256=$(printf '%s\n' "${verified}" | sed -n '3p')
        toolchain_record_sha256=$(printf '%s\n' "${verified}" | sed -n '4p')
    fi
    if [ "${base_image}" != "${expected_base}" ]; then
        base_image="unresolved: base image does not match the locked toolchain"
    fi
    if [ "${image_digest}" != "${expected_digest}" ]; then
        image_digest="unresolved: image digest does not match the locked toolchain"
    fi
fi

manifest_path=${SCRIPT_DIR}/tool-manifest.yml
manifest_hash=$(checksum_file "tool manifest" "${manifest_path}")

lock_path=""
for candidate in uv.lock poetry.lock requirements.lock; do
    if [ -f "${SOURCE_DIR}/${candidate}" ]; then
        lock_path=${SOURCE_DIR}/${candidate}
        break
    fi
done
if [ -n "${lock_path}" ]; then
    dependency_hash=$(checksum_file "locked dependency" "${lock_path}")
else
    dependency_hash="unavailable: no locked dependency file"
fi

validation_status=complete
for identity in \
    "${runtime_profile}" \
    "${base_image}" \
    "${image_digest}" \
    "${source_dirty_state}" \
    "${build_context_digest}" \
    "${python_version}" \
    "${ngspice_version}" \
    "${ngspice_shared_library}" \
    "${ngspice_shared_library_sha256}" \
    "${ngspice_storage_capability}" \
    "${ngspice_storage_manifest_sha256}" \
    "${openvaf_version}" \
    "${amsforge_version}" \
    "${project_revision}" \
    "${manifest_hash}" \
    "${dependency_hash}" \
    "${toolchain_lock_sha256}" \
    "${toolchain_record_sha256}"
do
    case "${identity}" in
        ""|unavailable:*|unresolved:*) validation_status=incomplete ;;
    esac
done
if [ "${source_dirty_state}" != clean ]; then validation_status=incomplete; fi
if [ "${base_image}" = docker.io/library/ubuntu:noble-20241015 ]; then
    expected_library=$(readlink -f "${toolchain_root}/tools/ngspice-storage/lib/libngspice.so" 2>/dev/null || true)
    if [ "${ngspice_shared_library}" != "${expected_library}" ] || \
       [ "${ngspice_storage_capability}" != circuit-scoped-save-none-v2 ]; then
        validation_status=incomplete
    fi
fi

emit manifest_schema_version "1"
emit runtime_profile "${runtime_profile}"
emit base_image "${base_image}"
emit image_digest "${image_digest}"
emit toolchain_lock_sha256 "${toolchain_lock_sha256}"
emit toolchain_record_sha256 "${toolchain_record_sha256}"
emit python "${python_version}"
emit ngspice "${ngspice_version}"
emit ngspice_shared_library "${ngspice_shared_library}"
emit ngspice_shared_library_sha256 "${ngspice_shared_library_sha256}"
emit openmp_num_threads "${OMP_NUM_THREADS-not configured: runtime default}"
emit ngspice_storage_capability "${ngspice_storage_capability}"
emit ngspice_storage_manifest_sha256 "${ngspice_storage_manifest_sha256}"
emit openvaf "${openvaf_version}"
emit amsforge "${amsforge_version}"
emit project_revision "${project_revision}"
emit source_dirty_state "${source_dirty_state}"
emit build_context_digest "${build_context_digest}"
printf '%s\n' "configuration_hashes:"
printf '  tool_manifest: "%s"\n' "$(yaml_quote "${manifest_hash}")"
printf '  locked_dependencies: "%s"\n' "$(yaml_quote "${dependency_hash}")"
emit validation_status "${validation_status}"
