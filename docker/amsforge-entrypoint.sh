#!/bin/sh
# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
set -eu

SOURCE_DIR=${AMSFORGE_HOME:-/opt/amsforge}/source
ENV_COMMAND=${SOURCE_DIR}/docker/amsforge-env.sh

case "${1:---help}" in
    env)
        shift
        if [ "$#" -ne 0 ]; then
            printf '%s\n' "error: amsforge env does not accept arguments" >&2
            exit 64
        fi
        exec sh "${ENV_COMMAND}"
        ;;
    *)
        VENV_PYTHON=${AMSFORGE_HOME:-/opt/amsforge}/venv/bin/python
        if [ -x "${VENV_PYTHON}" ]; then
            exec "${VENV_PYTHON}" -m amsforge "$@"
        fi
        exec python3 -m amsforge "$@"
        ;;
esac
