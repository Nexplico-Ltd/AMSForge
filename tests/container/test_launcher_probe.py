# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
import subprocess

import pytest

from tests.container import test_container_smoke as smoke


@pytest.mark.parametrize(
    ("outcome", "available", "returncode", "stdout", "stderr"),
    [
        ("success", True, 0, "host info\n", ""),
        ("nonzero-exit", False, 125, "", "storage initialization failed\n"),
        ("timeout", False, None, "partial info\n", "still initializing\n"),
        ("os-error", False, None, "", "permission denied"),
        ("cli-missing", False, None, "", ""),
    ],
)
def test_launcher_probe_preserves_failure_reason(
    monkeypatch, tmp_path, capsys, outcome, available, returncode, stdout, stderr
):
    monkeypatch.setattr(smoke.shutil, "which", lambda _: None if outcome == "cli-missing" else "/usr/bin/podman")
    ticks = iter([10.0, 13.25])
    monkeypatch.setattr(smoke.time, "monotonic", lambda: next(ticks))

    def run(command, **kwargs):
        assert command == ["podman", "info"]
        assert kwargs["timeout"] == 30
        if outcome == "timeout":
            raise subprocess.TimeoutExpired(command, 30, output=stdout.encode(), stderr=stderr.encode())
        if outcome == "os-error":
            raise OSError(stderr)
        if outcome == "cli-missing":
            pytest.fail("missing CLI must not be started")
        return subprocess.CompletedProcess(command, returncode, stdout, stderr)

    monkeypatch.setattr(smoke.subprocess, "run", run)
    evidence = tmp_path / "launcher-probe.json"
    assert smoke.launcher_available("podman", evidence_path=evidence) is available
    record = json.loads(evidence.read_text())
    assert record == {
        "command": ["podman", "info"],
        "outcome": outcome,
        "elapsed_seconds": 3.25,
        "timeout_seconds": 30,
        "returncode": returncode,
        "stdout": stdout,
        "stderr": stderr,
    }
    if not available:
        assert outcome in capsys.readouterr().err


def test_required_profile_failure_retains_probe_evidence(monkeypatch, tmp_path):
    monkeypatch.setenv("AMSFORGE_REQUIRE_CONTAINER", "1")
    monkeypatch.delenv("AMSFORGE_SKIP_PROFILE_IMAGE_SMOKE", raising=False)
    monkeypatch.setattr(smoke.shutil, "which", lambda _: None)
    with pytest.raises(pytest.fail.Exception, match="Podman CLI or service is unavailable"):
        smoke.test_podman_profile_smoke("amsforge-dev", "Dockerfile", tmp_path)
    assert json.loads((tmp_path / "launcher-probe.json").read_text())["outcome"] == "cli-missing"
