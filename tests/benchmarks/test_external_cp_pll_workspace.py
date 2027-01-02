# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Optional sources must be absent explicitly or match the frozen inventory."""
import hashlib
from pathlib import Path

import pytest
from tests import cp_pll_workspace as workspace


def source_fixture(tmp_path):
    root = tmp_path / "external sources"
    root.mkdir()
    model = root / "adapted" / "model.vams"
    model.parent.mkdir()
    model.write_bytes(b"module fixture; endmodule\n")
    return root, {"adapted/model.vams": hashlib.sha256(model.read_bytes()).hexdigest()}


def test_unconfigured_sources_are_optional(monkeypatch):
    monkeypatch.delenv("AMSFORGE_CP_PLL_SOURCE_DIR", raising=False)
    monkeypatch.delenv("AMSFORGE_REQUIRE_CP_PLL_CONTAINERS", raising=False)
    assert workspace.configured_source_directory() is None
    with pytest.raises(pytest.skip.Exception, match="external CP-PLL sources are not configured"):
        workspace.sources_for_tests()


def test_required_sources_cannot_skip(monkeypatch):
    monkeypatch.delenv("AMSFORGE_CP_PLL_SOURCE_DIR", raising=False)
    monkeypatch.setenv("AMSFORGE_REQUIRE_CP_PLL_CONTAINERS", "1")
    with pytest.raises(pytest.UsageError, match="requires AMSFORGE_CP_PLL_SOURCE_DIR"):
        workspace.sources_for_tests()


def test_configured_sources_are_hash_verified(monkeypatch, tmp_path):
    root, expected = source_fixture(tmp_path)
    monkeypatch.setattr(workspace, "_EXPECTED_FILES", expected)
    monkeypatch.setenv("AMSFORGE_CP_PLL_SOURCE_DIR", str(root))
    assert workspace.configured_source_directory() == root.resolve()
    assert workspace.sources_for_tests() == root.resolve()


def test_modified_source_fails_instead_of_skipping(tmp_path):
    root, expected = source_fixture(tmp_path)
    (root / "adapted/model.vams").write_bytes(b"changed\n")
    with pytest.raises(ValueError, match="source hash mismatch.*adapted/model.vams"):
        workspace.validate_source_directory(root, expected)


@pytest.mark.parametrize("value", ["", "missing"])
def test_invalid_explicit_input_fails(monkeypatch, tmp_path, value):
    monkeypatch.setenv("AMSFORGE_CP_PLL_SOURCE_DIR", str(tmp_path / value) if value else "")
    with pytest.raises(pytest.UsageError, match="CP-PLL"):
        workspace.sources_for_tests()


def test_source_symlink_cannot_escape_the_workspace(tmp_path):
    root, expected = source_fixture(tmp_path)
    model = root / "adapted/model.vams"
    outside = tmp_path / "outside.vams"
    outside.write_bytes(model.read_bytes())
    model.unlink()
    model.symlink_to(outside)
    with pytest.raises(ValueError, match="source escapes.*adapted/model.vams"):
        workspace.validate_source_directory(root, expected)


def test_nested_directory_cannot_escape_the_workspace(tmp_path):
    root, expected = source_fixture(tmp_path)
    model = root / "adapted/model.vams"
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "model.vams").write_bytes(model.read_bytes())
    model.unlink()
    model.parent.rmdir()
    model.parent.symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="source escapes.*adapted/model.vams"):
        workspace.validate_source_directory(root, expected)


def test_external_container_mounts_preserve_logical_source_paths(tmp_path):
    root = tmp_path / "external sources"
    assert workspace.container_source_mounts(root) == [
        "--volume", f"{root}/upstream:/workspace/benchmarks/cp_pll/upstream:ro",
        "--volume", f"{root}/adapted:/workspace/benchmarks/cp_pll/adapted:ro",
        "--volume", f"{root}:/external-cp-pll:ro",
    ]


def test_mount_separator_in_external_path_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="colon"):
        workspace.container_source_mounts(tmp_path / "external:source")


def test_nested_mount_targets_exist_in_the_read_only_checkout():
    root = Path(__file__).parents[2]
    for directory in ("upstream", "adapted"):
        assert (root / "benchmarks/cp_pll" / directory).is_dir()


@pytest.mark.parametrize("absolute", [True, False])
def test_internal_source_symlinks_are_rejected_before_container_use(tmp_path,absolute):
    root, expected = source_fixture(tmp_path)
    model = root / "adapted/model.vams"
    shared = root / "shared"
    shared.mkdir()
    target = shared / "model.vams"
    target.write_bytes(model.read_bytes())
    model.unlink()
    model.symlink_to(target if absolute else Path("../shared/model.vams"))
    with pytest.raises(ValueError, match="source uses a symlink.*adapted/model.vams"):
        workspace.validate_source_directory(root, expected)


def test_internal_directory_symlinks_are_rejected_before_container_use(tmp_path):
    root, expected = source_fixture(tmp_path)
    model = root / "adapted/model.vams"
    shared = root / "shared"
    model.parent.rename(shared)
    model.parent.symlink_to(shared, target_is_directory=True)
    with pytest.raises(ValueError, match="source uses a symlink.*adapted/model.vams"):
        workspace.validate_source_directory(root, expected)


@pytest.mark.parametrize("value", [None, "", "absent", "plain-file"])
def test_missing_native_worker_fails_instead_of_skipping(monkeypatch, tmp_path, value):
    monkeypatch.delenv("AMSFORGE_NATIVE_COSIM_WORKER", raising=False)
    (tmp_path / "plain-file").write_text("not executable")
    if value is not None:
        monkeypatch.setenv("AMSFORGE_NATIVE_COSIM_WORKER", str(tmp_path / value) if value else value)
    with pytest.raises(pytest.UsageError, match="AMSFORGE_NATIVE_COSIM_WORKER"):
        workspace.native_worker_for_tests()


def test_native_worker_is_mounted_read_only_and_selected(monkeypatch, tmp_path):
    worker = tmp_path / "amsforge-cosim-worker"
    worker.write_text("#!/bin/sh\n")
    worker.chmod(0o755)
    monkeypatch.setenv("AMSFORGE_NATIVE_COSIM_WORKER", str(worker))
    assert workspace.container_worker_arguments(workspace.native_worker_for_tests()) == [
        "--volume", f"{worker}:/native-worker/amsforge-cosim-worker:ro",
        "--env", "AMSFORGE_NATIVE_COSIM_WORKER=/native-worker/amsforge-cosim-worker"]
