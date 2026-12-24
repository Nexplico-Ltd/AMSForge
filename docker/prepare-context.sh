#!/bin/sh
# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
# Export an immutable tracked snapshot; never send ignored host state to a builder.
set -eu
root=$(git rev-parse --show-toplevel)
state=$(git -C "${root}" status --porcelain --untracked-files=normal)
if [ -n "${state}" ]; then
    printf '%s\n' 'Acceptance builds require a clean checkout, including the index and untracked files.' >&2
    exit 1
fi
revision=$(git -C "${root}" rev-parse HEAD)
context=$(mktemp -d "${TMPDIR:-/tmp}/amsforge-context.XXXXXXXX")
git -C "${root}" archive --format=tar --output="${context}/snapshot.tar" "${revision}"
tar -xf "${context}/snapshot.tar" -C "${context}"
rm "${context}/snapshot.tar"
printf '%s\n' "${context}"
