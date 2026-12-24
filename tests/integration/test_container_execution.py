# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from pathlib import Path
import stat
import subprocess
import sys

from tests.integration.container_execution import (
    artifact_mount_path,
    docker_user_args,
    run_container,
)


def test_docker_uses_the_image_declared_user():
    assert docker_user_args() == []


def test_artifact_mount_detection_is_limited_to_docker_run(tmp_path):
    volume = f"{tmp_path}:/artifacts"
    assert artifact_mount_path(["docker", "run", "--volume", volume, "image"]) == tmp_path
    assert artifact_mount_path(["podman", "run", "--volume", volume, "image"]) is None
    assert artifact_mount_path(["docker", "build", "--volume", volume, "image"]) is None


def test_docker_run_shares_only_artifact_mount_modes(tmp_path, monkeypatch):
    artifacts = tmp_path / "artifacts"
    artifacts.mkdir(mode=0o700)
    host_directory = artifacts / "host-created"
    host_directory.mkdir(mode=0o700)
    host_directory.chmod(0o700)
    output = artifacts / "output.json"
    output.write_text("{}")
    outside = tmp_path / "outside.json"
    outside.write_text("{}")
    link = artifacts / "outside-link"
    link.symlink_to(outside)
    output.chmod(0o600)
    outside.chmod(0o600)

    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        assert stat.S_IMODE(artifacts.stat().st_mode) == 0o777
        if len(calls) == 1:
            assert stat.S_IMODE(host_directory.stat().st_mode) == 0o777
            output.write_text('{"updated": true}')
            output.chmod(0o600)
            return subprocess.CompletedProcess(command, 0, "", "")
        assert command[:3] == ["docker", "run", "--rm"]
        assert "--entrypoint" in command
        assert (
            command[command.index("--entrypoint") + 1]
            == "/opt/amsforge/venv/bin/python"
        )
        assert "image" in command
        assert f"{artifacts}:/artifacts" in command
        script = command[-2]
        compile(script, "artifact-permission-helper", "exec")
        original_argv = sys.argv
        try:
            sys.argv = ["artifact-permission-helper", str(artifacts)]
            exec(compile(script, "artifact-permission-helper", "exec"), {})
        finally:
            sys.argv = original_argv
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    result = run_container([
        "docker", "run", "--volume", f"{artifacts}:/artifacts", "image", "env",
    ])

    assert result.returncode == 0
    assert len(calls) == 2
    assert stat.S_IMODE(artifacts.stat().st_mode) == 0o777
    assert stat.S_IMODE(output.stat().st_mode) & 0o666 == 0o666
    assert stat.S_IMODE(outside.stat().st_mode) == 0o600
