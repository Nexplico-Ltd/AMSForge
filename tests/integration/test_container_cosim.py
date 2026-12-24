# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess

import pytest
from tests.integration.container_build import BASE_IMAGE, BASE_DIGEST, build_command
from tests.integration.container_execution import docker_user_args, run_container as run

ROOT = Path(__file__).parents[2]
LAUNCHERS = ("docker", "podman")
RUNTIME_TESTS = (
    "tests/runtime/test_physical_time.py",
    "tests/runtime/test_event_session.py",
    "tests/runtime/test_physical_scheduler.py",
    "tests/runtime/test_cosim_contracts.py",
    "tests/runtime/test_cosim.py",
    "tests/runtime/test_cosim_errors.py",
)


def available(launcher: str) -> bool:
    if shutil.which(launcher) is None:
        return False
    try:
        return run([launcher, "info"], timeout=15).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def user_args(launcher: str) -> list[str]:
    if launcher == "docker":
        return docker_user_args()
    rootless = run(["podman", "info", "--format", "{{.Host.Security.Rootless}}"], timeout=30)
    assert rootless.returncode == 0, rootless.stdout + rootless.stderr
    user = "0:0" if rootless.stdout.strip().lower() == "true" else f"{os.getuid()}:{os.getgid()}"
    return ["--user", user]


def _test_container_cosim_reruns(launcher: str, tmp_path: Path):
    required = os.environ.get("AMSFORGE_REQUIRE_COSIM_CONTAINERS") == "1"
    if not available(launcher):
        if required:
            pytest.fail(f"AMSFORGE_REQUIRE_COSIM_CONTAINERS=1 but {launcher} Engine is unavailable")
        pytest.skip(f"{launcher} Engine is unavailable")

    revision = run(["git", "rev-parse", "HEAD"], timeout=10, check=True).stdout.strip()
    context_result = run(["sh", "docker/prepare-context.sh"], timeout=30, check=True)
    context = Path(context_result.stdout.strip()).resolve()
    image = f"localhost/amsforge-m3.1-ci:{launcher}-{revision[:12]}"
    try:
        build = run(build_command(launcher, context, "docker/Dockerfile.ci", image, revision))
    finally:
        if context.is_dir() and context.name.startswith("amsforge-context."):
            shutil.rmtree(context)
    assert build.returncode == 0, build.stdout + build.stderr

    artifacts = tmp_path / f"{launcher}-artifacts"
    artifacts.mkdir()
    prefix = [launcher, "run", "--rm", "--read-only", "--tmpfs", "/tmp:rw,nosuid,size=64m",
              *user_args(launcher), "--volume", f"{ROOT}:/workspace:ro", "--volume",
              f"{artifacts}:/artifacts"]
    environment = run([*prefix, image, "env"])
    assert environment.returncode == 0, environment.stdout + environment.stderr
    assert f'project_revision: "{revision}"' in environment.stdout
    assert 'runtime_profile: "amsforge-ci"' in environment.stdout
    (artifacts / "environment.yaml").write_text(environment.stdout)
    identity = run([launcher, "image", "inspect", "--format", "{{.Id}}", image], timeout=30)
    assert identity.returncode == 0, identity.stdout + identity.stderr
    (artifacts / "image-id.txt").write_text(identity.stdout)

    test_command = [
        "python3", "-B", "-m", "pytest", "-p", "no:cacheprovider", "-q", *RUNTIME_TESTS,
    ]
    test_script = (
        'site_dir=$(/opt/amsforge/venv/bin/python -c "import site; print(site.getsitepackages()[0])"); '
        'export PYTHONPATH="$site_dir"; '
        + " ".join(test_command)
    )
    outputs = []
    for run_number in (1, 2):
        artifact_path = f"/artifacts/run-{run_number}"
        result = run([
            *prefix, "--workdir", "/workspace", "--entrypoint", "sh", image,
            "-eu", "-c",
            test_script + f" && python3 -B tests/runtime/write_cosim_artifacts.py {artifact_path}",
        ], timeout=1800)
        assert result.returncode == 0, result.stdout + result.stderr
        outputs.append(result.stdout)
    assert outputs[0].splitlines()[-1].split(" passed")[0] == outputs[1].splitlines()[-1].split(" passed")[0]
    artifact_names = ("synchronization.ndjson", "events.ndjson", "assignments.ndjson", "state.json")
    for name in artifact_names:
        assert (artifacts / "run-1" / name).read_bytes() == (artifacts / "run-2" / name).read_bytes()
    (artifacts / "pytest-first.txt").write_text(outputs[0])
    (artifacts / "pytest-second.txt").write_text(outputs[1])
    (artifacts / "pytest-command.txt").write_text(" ".join(test_command) + "\n")
    assert "passed" in outputs[0].splitlines()[-1]


@pytest.mark.parametrize("launcher", LAUNCHERS)
def test_docker_and_podman_cosim_acceptance(launcher, tmp_path):
    _test_container_cosim_reruns(launcher, tmp_path)
