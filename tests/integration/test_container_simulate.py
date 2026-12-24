# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from tests.integration.container_build import BASE_IMAGE, BASE_DIGEST, build_command
from tests.integration.container_execution import docker_user_args, run_container as _run

ROOT = Path(__file__).parents[2]
FIXTURES = ROOT / "tests/integration/fixtures"
PROFILES = {
    "amsforge-dev": "Dockerfile",
    "amsforge-ci": "docker/Dockerfile.ci",
}
NUMERIC_EXPECTATIONS = {
    "gain": (2.0, 1e-6),
    "current": (1.0, 1e-6),
}
TRANSITION_FALL_START = 4.1e-9


def _launcher_available(launcher: str) -> bool:
    if shutil.which(launcher) is None:
        return False
    try:
        result = _run([launcher, "info"], timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


def _runtime_user_args(launcher: str) -> list[str]:
    if launcher == "docker":
        return docker_user_args()
    result = _run(
        ["podman", "info", "--format", "{{.Host.Security.Rootless}}"], timeout=30
    )
    assert result.returncode == 0, result.stdout + result.stderr
    user = "0:0" if result.stdout.strip().lower() == "true" else f"{os.getuid()}:{os.getgid()}"
    return ["--user", user]


@pytest.fixture(scope="session")
def launchers() -> list[str]:
    required = os.environ.get("AMSFORGE_REQUIRE_CONTAINER") == "1"
    available = [name for name in ("docker", "podman") if _launcher_available(name)]
    missing = [name for name in ("docker", "podman") if name not in available]
    if required and missing:
        pytest.fail(f"AMSFORGE_REQUIRE_CONTAINER=1 but required launcher(s) unavailable: {', '.join(missing)}")
    if "docker" not in available:
        pytest.skip("Docker CLI/Engine is unavailable")
    return available


@pytest.fixture(scope="session")
def launcher_images(launchers: list[str]) -> dict[tuple[str, str], str]:
    revision_result = _run(["git", "rev-parse", "HEAD"])
    assert revision_result.returncode == 0, revision_result.stderr
    revision = revision_result.stdout.strip()
    context_result = _run(["sh", "docker/prepare-context.sh"])
    assert context_result.returncode == 0, context_result.stderr
    context = Path(context_result.stdout.strip()).resolve()
    images: dict[tuple[str, str], str] = {}
    try:
        for launcher in launchers:
            for profile, dockerfile in PROFILES.items():
                image = f"localhost/amsforge-m1.4:{profile}-{revision[:12]}"
                build = _run(
                    build_command(launcher, context, dockerfile, image, revision),
                    timeout=3600,
                )
                assert build.returncode == 0, build.stdout + build.stderr
                images[(launcher, profile)] = image
    finally:
        if context.is_dir() and context.name.startswith("amsforge-context."):
            shutil.rmtree(context)
    return images


def run_fixture(
    launcher: str, image: str, fixture: str, output: Path
) -> subprocess.CompletedProcess[str]:
    output.parent.mkdir(parents=True, exist_ok=True)
    destination = f"/artifacts/{output.name}"
    source = f"/workspace/tests/integration/fixtures/{fixture}.vams"
    deck = f"/workspace/tests/integration/fixtures/{fixture}.cir"
    return _run(
        [
            launcher,
            "run",
            "--rm",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,nosuid,size=64m",
            *_runtime_user_args(launcher),
            "--volume",
            f"{ROOT}:/workspace:ro",
            "--volume",
            f"{output.parent}:/artifacts",
            image,
            "simulate",
            source,
            "--testbench",
            deck,
            "--output-dir",
            destination,
        ]
    )


def _numeric_rows(trace: Path) -> list[list[float]]:
    rows = []
    for line in trace.read_text(encoding="utf-8").splitlines():
        try:
            row = [float(value) for value in line.split()]
        except ValueError:
            continue
        if row and all(math.isfinite(value) for value in row):
            rows.append(row)
    assert rows, f"{trace} contains no numeric rows"
    assert len({len(row) for row in rows}) == 1, f"inconsistent trace columns: {rows[:3]}"
    assert len(rows[0]) >= 3, f"expected scale, input, and output columns: {rows[0]}"
    return rows


def assert_numeric_expectation(fixture: str, trace: Path) -> None:
    rows = _numeric_rows(trace)
    if fixture in NUMERIC_EXPECTATIONS:
        expected, tolerance = NUMERIC_EXPECTATIONS[fixture]
        assert abs(rows[-1][-1] - expected) <= tolerance, (
            f"{fixture} final output {rows[-1][-1]} V; expected {expected} V "
            f"±{tolerance} V"
        )
        return

    assert fixture == "transition"
    assert rows[0][-1] == pytest.approx(0.0, abs=1e-3)
    settled = [
        row[-1] for row in rows if 3e-9 <= row[0] < TRANSITION_FALL_START
    ]
    assert settled, (
        "transition trace has no samples after settling and before pulse fall"
    )
    assert settled[-1] == pytest.approx(1.0, abs=1e-3)
    assert abs(rows[-1][-1]) <= 1e-3, (
        f"transition final output {rows[-1][-1]} V; expected 0 V ±1e-3 V"
    )
    # A 1 mV bound is 0.1% of the 1 V step, allowing solver rounding only.


def _assert_run_provenance(
    result_dir: Path, profile: str, revision: str, fixture: str
) -> None:
    manifest = json.loads((result_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "completed"
    assert manifest["runtime_profile"] == profile
    assert manifest["base_image"] == BASE_IMAGE
    assert manifest["image_digest"] == BASE_DIGEST
    assert manifest["project_revision"] == revision
    source = (FIXTURES / f"{fixture}.vams").read_bytes()
    deck = (FIXTURES / f"{fixture}.cir").read_bytes()
    assert manifest["source_sha256"] == hashlib.sha256(source).hexdigest()
    assert manifest["testbench_sha256"] == hashlib.sha256(deck).hexdigest()
    for tool in ("openvaf", "ngspice"):
        assert manifest[tool]
        assert not manifest[tool].startswith(("unavailable:", "unresolved:"))
    assert (result_dir / "model.osdi").stat().st_size > 0
    log = (result_dir / "ngspice.stdout").read_text(encoding="utf-8")
    assert "No. of Data Rows" in log
    rows = [int(value) for value in re.findall(r"No\. of Data Rows\s*:\s*(\d+)", log)]
    assert rows and max(rows) > 0


@pytest.mark.parametrize("fixture", ["gain", "current", "transition"])
@pytest.mark.parametrize("launcher", ["docker", "podman"])
def test_pinned_profile_simulates_twice(
    fixture: str,
    launcher: str,
    profile: str,
    launchers: list[str],
    launcher_images: dict[tuple[str, str], str],
    tmp_path: Path,
) -> None:
    if launcher not in launchers:
        if launcher == "docker" and os.environ.get("AMSFORGE_REQUIRE_CONTAINER") == "1":
            pytest.fail("AMSFORGE_REQUIRE_CONTAINER=1 but Docker is unavailable")
        pytest.skip(f"{launcher} CLI/Engine is unavailable")
    image = launcher_images[(launcher, profile)]
    revision = _run(["git", "rev-parse", "HEAD"]).stdout.strip()
    first_dir = tmp_path / "first"
    second_dir = tmp_path / "second"
    first = run_fixture(launcher, image, fixture, first_dir)
    second = run_fixture(launcher, image, fixture, second_dir)
    assert first.returncode == second.returncode == 0, (
        f"first: {first.stdout}\n{first.stderr}\nsecond: {second.stdout}\n{second.stderr}"
    )
    for name in ("model.va", "model.cir", "trace.dat"):
        assert (first_dir / name).read_bytes() == (second_dir / name).read_bytes()
    assert_numeric_expectation(fixture, first_dir / "trace.dat")
    _assert_run_provenance(first_dir, profile, revision, fixture)
    _assert_run_provenance(second_dir, profile, revision, fixture)


@pytest.fixture(params=PROFILES)
def profile(request: pytest.FixtureRequest) -> str:
    return request.param


def test_transition_expectation_uses_pre_fall_settled_sample(tmp_path: Path) -> None:
    trace = tmp_path / "trace.dat"
    trace.write_text(
        "time v(in) v(out)\n"
        "0 0 0\n"
        "3e-9 1 1\n"
        "4e-9 1 1\n"
        "4.2e-9 0 0\n"
        "5e-9 0 0\n",
        encoding="utf-8",
    )

    assert_numeric_expectation("transition", trace)


def test_transition_expectation_requires_return_to_low(tmp_path: Path) -> None:
    trace = tmp_path / "trace.dat"
    trace.write_text(
        "time v(in) v(out)\n"
        "0 0 0\n"
        "3e-9 1 1\n"
        "4e-9 1 1\n"
        "5e-9 1 1\n",
        encoding="utf-8",
    )

    with pytest.raises(AssertionError, match="final output.*0 V"):
        assert_numeric_expectation("transition", trace)
