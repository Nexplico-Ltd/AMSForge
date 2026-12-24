# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""The real-tool loop gate: the packaged harness drives the pure-analog loop in the CI profile image.

Runs only in the manual `profiles` qualification stage. It adds no image of its own: it reuses the
revision-tagged `amsforge-ci` image that tests/integration/test_container_simulate.py builds, and
builds it once with the same command when it is missing.
"""
import json
import os
from pathlib import Path
import shutil

import pytest

from tests.container import loop_gate_driver
from tests.integration.container_build import build_command
from tests.integration.test_container_simulate import _launcher_available, _run, _runtime_user_args

ROOT = Path(__file__).parents[2]
PROFILE = "amsforge-ci"
DOCKERFILE = "docker/Dockerfile.ci"


def _revision() -> str:
    result = _run(["git", "rev-parse", "HEAD"])
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def _image(launcher: str) -> str:
    image = f"localhost/amsforge-m1.4:{PROFILE}-{_revision()[:12]}"
    if _run([launcher, "image", "inspect", image], timeout=60).returncode == 0:
        return image
    context_result = _run(["sh", "docker/prepare-context.sh"])
    assert context_result.returncode == 0, context_result.stderr
    context = Path(context_result.stdout.strip()).resolve()
    try:
        build = _run(build_command(launcher, context, DOCKERFILE, image, _revision()), timeout=3600)
        assert build.returncode == 0, build.stdout + build.stderr
    finally:
        if context.is_dir() and context.name.startswith("amsforge-context."):
            shutil.rmtree(context)
    return image


def _launchers() -> list:
    required = os.environ.get("AMSFORGE_REQUIRE_CONTAINER") == "1"
    available = [name for name in ("docker", "podman") if _launcher_available(name)]
    missing = [name for name in ("docker", "podman") if name not in available]
    if required and missing:
        pytest.fail(f"AMSFORGE_REQUIRE_CONTAINER=1 but required launcher(s) unavailable: {', '.join(missing)}")
    if not available:
        pytest.skip("no container launcher is available")
    return available


def test_driver_lists_its_scenarios():
    assert loop_gate_driver.SCENARIOS == ("correct-model", "wrong-gain-model", "spec-tamper", "envelopes-valid")


def test_loop_gate_requests_only_the_ci_profile_image():
    assert PROFILE == "amsforge-ci"
    assert "amsforge-dev" not in Path(__file__).read_text().replace('"amsforge-dev" not in', "")


def test_driver_stops_on_a_tampered_spec_without_any_tool():
    report = loop_gate_driver.run_scenarios(ROOT, only=("spec-tamper",))
    assert report["ok"], report
    assert [r["name"] for r in report["scenarios"]] == ["spec-tamper"]


def test_driver_reports_a_scenario_mismatch_as_a_failure(monkeypatch):
    monkeypatch.setattr(loop_gate_driver, "GOOD_MODEL", "not verilog-ams")
    report = loop_gate_driver.run_scenarios(ROOT, only=("correct-model",))
    assert report["ok"] is False and report["scenarios"][0]["actual_next"] != "done"


@pytest.mark.parametrize("launcher", ["docker", "podman"])
def test_loop_gate_scenarios_pass_in_the_ci_profile_container(launcher, tmp_path):
    if launcher not in _launchers():
        pytest.skip(f"{launcher} is unavailable")
    image = _image(launcher)
    out = tmp_path / "artifacts"
    out.mkdir()
    result = _run([
        launcher, "run", "--rm", "--read-only", "--tmpfs", "/tmp:rw,nosuid,exec,size=256m",
        *_runtime_user_args(launcher), "--volume", f"{ROOT}:/workspace:ro", "--volume", f"{out}:/artifacts",
        "--entrypoint", "/opt/amsforge/venv/bin/python", image,
        "/workspace/tests/container/loop_gate_driver.py", "--workspace", "/workspace",
        "--out", "/artifacts/loop-gate.json",
    ], timeout=3600)
    report_path = out / "loop-gate.json"
    assert report_path.is_file(), result.stdout + result.stderr
    report = json.loads(report_path.read_text())
    failed = [s for s in report["scenarios"] if not s["ok"]]
    assert not failed, json.dumps(failed, indent=2)
    assert result.returncode == 0, result.stdout + result.stderr
