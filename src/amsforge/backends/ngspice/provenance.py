# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping

import amsforge


def build_run_manifest(
    source_bytes: bytes,
    deck_bytes: bytes,
    tool_versions: dict[str, str],
    environment: Mapping[str, str],
) -> dict[str, object]:
    container_identity_fields = (
        "AMSFORGE_REVISION",
        "AMSFORGE_RUNTIME_PROFILE",
        "AMSFORGE_BASE_IMAGE",
        "AMSFORGE_BASE_IMAGE_DIGEST",
    )
    container_runtime = any(
        field in environment for field in container_identity_fields
    )

    def missing_value(variable: str, unresolved: bool = False) -> str:
        if not container_runtime:
            return "unavailable: host execution"
        status = "unresolved" if unresolved else "unavailable"
        return f"{status}: {variable} not set"

    return {
        "schema_version": "1.0",
        "status": "completed",
        "source_sha256": hashlib.sha256(source_bytes).hexdigest(),
        "testbench_sha256": hashlib.sha256(deck_bytes).hexdigest(),
        "amsforge_version": amsforge.__version__,
        "openvaf": tool_versions["openvaf"],
        "ngspice": tool_versions["ngspice"],
        "project_revision": environment.get("AMSFORGE_REVISION")
        or missing_value("AMSFORGE_REVISION", unresolved=True),
        "runtime_profile": environment.get("AMSFORGE_RUNTIME_PROFILE")
        or missing_value("AMSFORGE_RUNTIME_PROFILE", unresolved=True),
        "base_image": environment.get("AMSFORGE_BASE_IMAGE")
        or missing_value("AMSFORGE_BASE_IMAGE"),
        "image_digest": environment.get("AMSFORGE_BASE_IMAGE_DIGEST")
        or missing_value("AMSFORGE_BASE_IMAGE_DIGEST"),
    }


def serialize_run_manifest(manifest: Mapping[str, object]) -> str:
    return json.dumps(manifest, sort_keys=True, indent=2) + "\n"
