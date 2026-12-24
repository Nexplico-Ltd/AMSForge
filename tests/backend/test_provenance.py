# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import hashlib
import json

from amsforge import __version__
from amsforge.backends.ngspice.provenance import (
    build_run_manifest,
    serialize_run_manifest,
)


def test_host_manifest_marks_missing_image_identity():
    manifest = build_run_manifest(
        b"source",
        b"deck",
        {"openvaf": "openvaf 23.5.0", "ngspice": "ngspice-44.2"},
        {},
    )

    assert manifest["source_sha256"] == hashlib.sha256(b"source").hexdigest()
    assert manifest["testbench_sha256"] == hashlib.sha256(b"deck").hexdigest()
    assert manifest["base_image"] == "unavailable: host execution"
    assert manifest["status"] == "completed"
    assert manifest["amsforge_version"] == __version__


def test_container_manifest_records_environment_and_tool_identities():
    environment = {
        "AMSFORGE_RUNTIME_PROFILE": "amsforge-ci",
        "AMSFORGE_BASE_IMAGE": "docker.io/example/base:7",
        "AMSFORGE_BASE_IMAGE_DIGEST": "sha256:abc123",
        "AMSFORGE_REVISION": "deadbeef",
    }

    manifest = build_run_manifest(
        b"source",
        b"deck",
        {"openvaf": "openvaf 23.5.0", "ngspice": "ngspice-44.2"},
        environment,
    )

    assert manifest["runtime_profile"] == "amsforge-ci"
    assert manifest["base_image"] == "docker.io/example/base:7"
    assert manifest["image_digest"] == "sha256:abc123"
    assert manifest["project_revision"] == "deadbeef"
    assert manifest["openvaf"] == "openvaf 23.5.0"
    assert manifest["ngspice"] == "ngspice-44.2"


def test_partial_container_environment_marks_each_missing_identity():
    manifest = build_run_manifest(
        b"source",
        b"deck",
        {"openvaf": "openvaf 23.5.0", "ngspice": "ngspice-44.2"},
        {"AMSFORGE_RUNTIME_PROFILE": "amsforge-ci"},
    )

    assert manifest["runtime_profile"] == "amsforge-ci"
    assert manifest["project_revision"] == "unresolved: AMSFORGE_REVISION not set"
    assert manifest["base_image"] == "unavailable: AMSFORGE_BASE_IMAGE not set"
    assert manifest["image_digest"] == "unavailable: AMSFORGE_BASE_IMAGE_DIGEST not set"


def test_container_identity_without_runtime_profile_is_not_host_execution():
    manifest = build_run_manifest(
        b"source",
        b"deck",
        {"openvaf": "openvaf 23.5.0", "ngspice": "ngspice-44.2"},
        {"AMSFORGE_BASE_IMAGE": "docker.io/example/base:7"},
    )

    assert manifest["base_image"] == "docker.io/example/base:7"
    assert manifest["runtime_profile"] == "unresolved: AMSFORGE_RUNTIME_PROFILE not set"
    assert manifest["project_revision"] == "unresolved: AMSFORGE_REVISION not set"
    assert manifest["image_digest"] == "unavailable: AMSFORGE_BASE_IMAGE_DIGEST not set"


def test_manifest_serialization_is_sorted_indented_utf8_with_one_newline():
    tool_versions = {
        "openvaf": "unavailable: probe failed",
        "ngspice": "unavailable: probe failed",
    }
    manifest = build_run_manifest(b"source", b"deck", tool_versions, {})

    serialized = serialize_run_manifest(manifest)

    assert serialized.endswith("\n")
    assert not serialized.endswith("\n\n")
    assert serialized == json.dumps(manifest, sort_keys=True, indent=2) + "\n"
    assert serialized.encode("utf-8").decode("utf-8") == serialized


def test_tool_version_probe_failure_is_explicit():
    manifest = build_run_manifest(
        b"source",
        b"deck",
        {
            "openvaf": "unavailable: version probe failed (exit 1)",
            "ngspice": "unavailable: version probe failed (not found)",
        },
        {},
    )

    assert manifest["openvaf"].startswith("unavailable:")
    assert manifest["ngspice"].startswith("unavailable:")
