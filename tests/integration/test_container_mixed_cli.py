# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest
from tests.integration.container_build import BASE_IMAGE, BASE_DIGEST, build_command
from tests.integration.container_execution import docker_user_args, run_container as run

ROOT = Path(__file__).parents[2]
LAUNCHERS = ("docker", "podman")
ARTIFACT_NAMES = ("model.ir.json", "synchronization.ndjson", "events.ndjson", "assignments.ndjson", "state.json")


def user_args(launcher: str) -> list[str]:
    if launcher == "docker":
        return docker_user_args()
    rootless = run(["podman", "info", "--format", "{{.Host.Security.Rootless}}"], timeout=30)
    assert rootless.returncode == 0, rootless.stdout + rootless.stderr
    user = "0:0" if rootless.stdout.strip().lower() == "true" else f"{os.getuid()}:{os.getgid()}"
    return ["--user", user]


def _accept(launcher: str, tmp_path: Path) -> None:
    required = os.environ.get("AMSFORGE_REQUIRE_COSIM_CONTAINERS") == "1"
    if shutil.which(launcher) is None:
        if required:
            pytest.fail(f"AMSFORGE_REQUIRE_COSIM_CONTAINERS=1 but {launcher} is unavailable")
        pytest.skip(f"{launcher} is unavailable")
    try:
        info = run([launcher, "info"], timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        info = None
    if info is None or info.returncode:
        if required:
            pytest.fail(f"AMSFORGE_REQUIRE_COSIM_CONTAINERS=1 but {launcher} Engine is unavailable")
        pytest.skip(f"{launcher} Engine is unavailable")

    revision = run(["git", "rev-parse", "HEAD"], timeout=10)
    assert revision.returncode == 0, revision.stderr
    revision = revision.stdout.strip()
    context = Path(run(["sh", "docker/prepare-context.sh"], timeout=30).stdout.strip()).resolve()
    image = f"localhost/amsforge-m3.3-ci:{launcher}-{revision[:12]}"
    try:
        build = run(build_command(launcher, context, "docker/Dockerfile.ci", image, revision), timeout=1800)
    finally:
        if context.is_dir() and context.name.startswith("amsforge-context."):
            shutil.rmtree(context)
    assert build.returncode == 0, build.stdout + build.stderr

    artifacts = tmp_path / f"{launcher}-artifacts"
    artifacts.mkdir()
    prefix = [launcher, "run", "--rm", "--read-only", "--tmpfs", "/tmp:rw,nosuid,size=64m",
              *user_args(launcher),
              "--volume", f"{ROOT}:/workspace:ro", "--volume", f"{artifacts}:/artifacts"]
    environment = run([*prefix, image, "env"], timeout=60)
    assert environment.returncode == 0, environment.stdout + environment.stderr
    assert f'project_revision: "{revision}"' in environment.stdout
    assert f'base_image: "{BASE_IMAGE}"' in environment.stdout
    assert f'image_digest: "{BASE_DIGEST}"' in environment.stdout
    assert 'runtime_profile: "amsforge-ci"' in environment.stdout
    assert 'ngspice_shared_library: "/opt/amsforge/tools/ngspice-storage/lib/' in environment.stdout
    assert "ngspice_shared_library_sha256: \"unavailable:" not in environment.stdout
    (artifacts / "environment.yaml").write_text(environment.stdout, encoding="utf-8")
    identity = run([launcher, "image", "inspect", "--format", "{{.Id}}", image], timeout=30)
    assert identity.returncode == 0, identity.stdout + identity.stderr
    (artifacts / "image-id.txt").write_text(identity.stdout, encoding="utf-8")

    command = ["simulate", "/workspace/tests/integration/fixtures/mixed_rc_feedback.vams",
               "--bridges", "/workspace/tests/integration/fixtures/mixed_rc_feedback.bridges.json",
               "--testbench", "/workspace/tests/integration/fixtures/mixed_rc_feedback.cir",
               "--until-tick", "4000000", "--output-dir"]
    outputs = []
    for number in (1, 2):
        result = run([*prefix, image, *command, f"/artifacts/run-{number}"], timeout=1800)
        assert result.returncode == 0, result.stdout + result.stderr
        outputs.append(result.stdout + result.stderr)
    for name in ARTIFACT_NAMES:
        assert (artifacts / "run-1" / name).read_bytes() == (artifacts / "run-2" / name).read_bytes()
    records = [json.loads(line) for line in (artifacts / "run-1/synchronization.ndjson").read_text().splitlines()]
    crossings = [r for r in records if r["operation"] == "a2d-commit"]
    assert any(r["value"] == 1 for r in crossings), records
    assert any(r["value"] == 0 and r["time"]["numerator"] > 0 for r in crossings), records
    assert any(r["operation"] == "d2a-apply" and r["value"] == -1.8 for r in records), records
    state = json.loads((artifacts / "run-1/state.json").read_text())
    assert state["final_time"] == {"numerator": 1, "denominator": 250}
    assert next(d for d in state["declarations"] if d["name"] == "reacted")["value"] == 1
    manifest = json.loads((artifacts / "run-1/manifest.json").read_text())
    assert manifest["status"] == "completed"
    assert len(manifest["ngspice_shared_library_sha256"]) == 64
    assert (artifacts / "run-1/model.osdi").stat().st_size > 0
    metadata = {
        "launcher": launcher,
        "revision": revision,
        "image": image,
        "image_id": identity.stdout.strip(),
        "commands": [command + [f"/artifacts/run-{number}"] for number in (1, 2)],
        "outputs": outputs,
    }
    (artifacts / "acceptance.json").write_text(json.dumps(metadata, sort_keys=True, indent=2) + "\n")


@pytest.mark.parametrize("launcher", LAUNCHERS)
def test_container_mixed_cli_reruns(launcher, tmp_path):
    _accept(launcher, tmp_path)
