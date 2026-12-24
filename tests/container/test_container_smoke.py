# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import shutil
import subprocess
import os
import time
import json
import sys
from pathlib import Path

import pytest

from tests.container.test_container_contract import parse_manifest
from tests.integration.container_build import BASE_DIGEST, BASE_IMAGE, build_command


ROOT = Path(__file__).parents[2]
PROFILES = {
    "amsforge-dev": "Dockerfile",
    "amsforge-ci": "docker/Dockerfile.ci",
}
_PHYSICAL_OBSERVATIONS: dict[tuple[str, str], dict] = {}


def _remember_physical_observations(profile: str, launcher: str, observations: dict) -> None:
    """Require deterministic observations across every qualified environment."""
    for (other_profile, other_launcher), other in _PHYSICAL_OBSERVATIONS.items():
        assert observations == other, f'{launcher}/{profile} observations differ from {other_launcher}/{other_profile}'
    _PHYSICAL_OBSERVATIONS[(profile, launcher)] = observations


def run(command: list[str], *, check: bool = True, timeout: int = 20) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=check,
        timeout=timeout,
    )


def launcher_available(launcher: str, *, evidence_path: Path | None = None) -> bool:
    started = time.monotonic()
    command = [launcher, "info"]
    record = {
        "command": command, "timeout_seconds": 30, "returncode": None,
        "stdout": "", "stderr": "", "outcome": "cli-missing",
    }
    if shutil.which(launcher) is not None:
        try:
            probe = subprocess.run(
                command, cwd=ROOT, text=True, capture_output=True,
                check=False, timeout=30,
            )
            record.update(
                returncode=probe.returncode, stdout=probe.stdout, stderr=probe.stderr,
                outcome="success" if probe.returncode == 0 else "nonzero-exit",
            )
        except subprocess.TimeoutExpired as error:
            # TimeoutExpired may retain bytes even when text=True was requested.
            def decoded(value: str | bytes | None) -> str:
                return value.decode("utf-8", errors="replace") if isinstance(value, bytes) else value or ""

            record.update(outcome="timeout", stdout=decoded(error.stdout), stderr=decoded(error.stderr))
        except OSError as error:
            record.update(outcome="os-error", stderr=str(error))
    record["elapsed_seconds"] = round(time.monotonic() - started, 6)
    payload = json.dumps(record, sort_keys=True) + "\n"
    if evidence_path is not None:
        evidence_path.write_text(payload, encoding="utf-8")
    if record["outcome"] != "success":
        print(f"Launcher availability probe: {payload}", file=sys.stderr, end="")
    return record["outcome"] == "success"


def require_launchers() -> bool:
    return os.environ.get("AMSFORGE_REQUIRE_CONTAINER") == "1"


def _skip_when_deferred_to_profiles_stage() -> None:
    if os.environ.get("AMSFORGE_SKIP_PROFILE_IMAGE_SMOKE") == "1":
        pytest.skip("profile image smoke is run in the dedicated profiles stage")


def podman_user_args() -> list[str]:
    probe = run(
        ["podman", "info", "--format", "{{.Host.Security.Rootless}}"],
        check=False,
    )
    assert probe.returncode == 0, probe.stdout + probe.stderr
    if probe.stdout.strip().lower() == "true":
        return ["--user", "0:0"]
    return ["--user", f"{os.getuid()}:{os.getgid()}"]


def smoke_profile(launcher: str, profile: str, dockerfile: str, tmp_path: Path) -> None:
    revision = run(["git", "rev-parse", "HEAD"]).stdout.strip()
    image = f"localhost/{profile}:m41-minimal-smoke"
    context = Path(run(["sh", "docker/prepare-context.sh"]).stdout.strip())
    # Dummy private state tests the builder's real .dockerignore semantics.
    excluded = [".env", ".env.secret", ".codex/state", ".claude/state", ".docker/config", ".superpowers/state", "docker/.env.local", "docker/.agents/state"]
    build_started = time.monotonic()
    try:
        for name in excluded:
            target = context / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("dummy local state\n")
        build = run(
            build_command(launcher, context, dockerfile, image, revision),
            check=False, timeout=3600,
        )
    finally:
        shutil.rmtree(context)
    assert build.returncode == 0, build.stdout + build.stderr

    artifacts = tmp_path / f"{launcher}-{profile}-artifacts"
    artifacts.mkdir()
    (artifacts / 'image-build-seconds.txt').write_text(f'{time.monotonic() - build_started:.3f}\n')
    size = run([launcher, 'image', 'inspect', '--format', '{{.Size}}', image]).stdout.strip()
    (artifacts / 'image-size-bytes.txt').write_text(size + '\n')
    assert 0 < int(size) <= 2 * 1024**3, f'profile image exceeds 2 GiB: {size}'
    native_check = run([launcher, 'run', '--rm', '--network', 'none', '--read-only',
                        '--entrypoint', 'sh', image, '-eu', '-c',
                        "for tool in rustc cargo clang gcc llvm-config; do "
                        "if command -v \"$tool\"; then exit 1; fi; done; "
                        "test -f /opt/amsforge/tools/openvaf/share/LICENSE; "
                        "test -f /opt/amsforge/tools/ngspice-baseline/share/COPYING; "
                        "ldd /opt/amsforge/tools/openvaf/bin/openvaf; "
                        "ldd /opt/amsforge/tools/ngspice-baseline/bin/ngspice"], check=False)
    assert native_check.returncode == 0, native_check.stdout + native_check.stderr
    assert 'not found' not in native_check.stdout

    runtime = [
        launcher,
        "run",
        "--rm",
        "--network",
        "none",
        "--read-only",
        "--tmpfs",
        "/tmp:rw,nosuid,size=1g",
        "--volume",
        f"{ROOT}:/workspace:ro",
        "--volume",
        f"{artifacts}:/artifacts",
    ]
    if launcher == "podman":
        runtime.extend(podman_user_args())
    else:
        runtime.extend(["--user", f"{os.getuid()}:{os.getgid()}"])
    mount_check = run([
        *runtime, "--entrypoint", "sh", image, "-eu", "-c",
        'cat /workspace/README.md > /artifacts/source-readback.txt; '
        'amsforge env > /artifacts/environment.yaml; '
        + " ".join(f"test ! -e /opt/amsforge/source/{name};" for name in excluded)
    ], check=False)
    assert mount_check.returncode == 0, mount_check.stdout + mount_check.stderr
    assert (artifacts / "source-readback.txt").read_bytes() == (ROOT / "README.md").read_bytes()
    assert (artifacts / "environment.yaml").stat().st_uid == os.getuid()
    runtime.append(image)
    environment = run([*runtime, "env"], check=False)
    assert environment.returncode == 0, environment.stdout + environment.stderr
    manifest = parse_manifest(environment.stdout)
    assert manifest["runtime_profile"] == profile
    assert manifest["base_image"] == BASE_IMAGE
    assert manifest["image_digest"] == BASE_DIGEST
    assert manifest["project_revision"] == revision
    assert manifest["source_dirty_state"] == "clean"
    assert manifest["build_context_digest"].startswith("sha256:")
    for key in ("python", "ngspice", "openvaf"):
        assert not manifest[key].startswith(("unavailable:", "unresolved:"))
    assert parse_manifest((artifacts / "environment.yaml").read_text()) == manifest
    identity = run([launcher, "image", "inspect", "--format",
                    'derived_image_id: "{{.Id}}"\nplatform: "{{.Os}}/{{.Architecture}}"', image])
    (artifacts / "image-identity.yaml").write_text(identity.stdout)

    help_output = run([*runtime, "--help"], check=False)
    assert help_output.returncode == 0, help_output.stderr
    assert "analyze" in help_output.stdout

    before = sorted(path.relative_to(artifacts) for path in artifacts.rglob("*"))
    analysis = run([
        *runtime, "analyze", "/workspace/tests/frontend/corpus/supported_basic.vams",
        "--format", "json",
    ], check=False)
    after = sorted(path.relative_to(artifacts) for path in artifacts.rglob("*"))
    assert analysis.returncode == 0, analysis.stdout + analysis.stderr
    payload = __import__("json").loads(analysis.stdout)
    assert payload["status"] == "supported"
    assert analysis.stderr == ""
    assert after == before

    unsupported = run([*runtime, "compile", "/workspace/model.vams"], check=False)
    after = sorted(path.relative_to(artifacts) for path in artifacts.rglob("*"))
    assert unsupported.returncode != 0
    assert unsupported.stdout == ""
    assert after == before

    source = "/workspace/tests/integration/fixtures/gain.vams"
    ir_compile = run([*runtime, "compile", source, "--emit-ir", "/artifacts/gain.ir.json"], check=False)
    assert ir_compile.returncode == 0, ir_compile.stdout + ir_compile.stderr
    assert (artifacts / "gain.ir.json").is_file()
    backend_dir = "/artifacts/gain-backend"
    backend_compile = run([
        *runtime, "compile", source, "--backend", "ngspice", "--output-dir", backend_dir,
    ], check=False)
    assert backend_compile.returncode == 0, backend_compile.stdout + backend_compile.stderr
    assert {path.name for path in (artifacts / "gain-backend").iterdir()} == {"model.va", "model.cir"}

    if os.environ.get("AMSFORGE_PROFILE_PHYSICAL") != "1":
        return

    cdr_root = f"/artifacts/{launcher}-{profile}-cdr"
    cdr_command = [
        launcher, "run", "--rm", "--network", "none", "--read-only",
        "--tmpfs", "/tmp:rw,nosuid,size=2g", "--volume", f"{ROOT}:/workspace:ro",
        "--volume", f"{artifacts}:/artifacts",
    ]
    if launcher == "podman":
        cdr_command.extend(podman_user_args())
    else:
        cdr_command.extend(["--user", f"{os.getuid()}:{os.getgid()}"])
    cdr_command.extend([
        "--workdir", "/workspace", "--entrypoint", "/opt/amsforge/venv/bin/python",
        "-e", "AMSFORGE_REQUIRE_NGSPICE_COSIM=1", image, "-m", "pytest",
        "tests/integration/test_cdr_physical.py", "-q", f"--basetemp={cdr_root}-tmp",
        f"--junitxml={cdr_root}-junit.xml",
    ])
    physical = run(cdr_command, check=False, timeout=3600)
    assert physical.returncode == 0, physical.stdout + physical.stderr
    summaries = list((artifacts / f"{launcher}-{profile}-cdr-tmp").rglob("physical-summary.json"))
    assert len(summaries) == 1
    import json
    rows = json.loads(summaries[0].read_text(encoding="utf-8"))
    observations = {row["role"]: row["observations"] for row in rows}
    _remember_physical_observations(profile, launcher, observations)


@pytest.mark.parametrize(("profile", "dockerfile"), PROFILES.items())
def test_docker_profile_smoke(profile, dockerfile, tmp_path):
    _skip_when_deferred_to_profiles_stage()
    if not launcher_available("docker", evidence_path=tmp_path / "launcher-probe.json"):
        if require_launchers():
            pytest.fail("AMSFORGE_REQUIRE_CONTAINER=1 but Docker CLI or daemon is unavailable")
        pytest.skip("Docker CLI or daemon is unavailable")
    smoke_profile("docker", profile, dockerfile, tmp_path)


@pytest.mark.parametrize(("profile", "dockerfile"), PROFILES.items())
def test_podman_profile_smoke(profile, dockerfile, tmp_path):
    _skip_when_deferred_to_profiles_stage()
    if not launcher_available("podman", evidence_path=tmp_path / "launcher-probe.json"):
        if require_launchers():
            pytest.fail("AMSFORGE_REQUIRE_CONTAINER=1 but Podman CLI or service is unavailable")
        pytest.skip("Podman CLI or service is unavailable")
    smoke_profile("podman", profile, dockerfile, tmp_path)


@pytest.mark.parametrize(
    ("test_name", "launcher", "profile", "dockerfile"),
    [
        ("test_docker_profile_smoke", "docker", "amsforge-dev", "Dockerfile"),
        ("test_docker_profile_smoke", "docker", "amsforge-ci", "docker/Dockerfile.ci"),
        ("test_podman_profile_smoke", "podman", "amsforge-dev", "Dockerfile"),
        ("test_podman_profile_smoke", "podman", "amsforge-ci", "docker/Dockerfile.ci"),
    ],
)
def test_profile_smokes_are_deferrable_to_profiles_gate(
    monkeypatch, tmp_path, test_name, launcher, profile, dockerfile
):
    from tests.container import test_container_smoke as smoke

    monkeypatch.setenv("AMSFORGE_SKIP_PROFILE_IMAGE_SMOKE", "1")
    monkeypatch.setenv("AMSFORGE_REQUIRE_CONTAINER", "1")
    monkeypatch.setattr(smoke, "launcher_available", lambda _: True)
    monkeypatch.setattr(smoke, "smoke_profile", lambda *args: pytest.fail("profile smoke must be deferred"))
    target = getattr(smoke, test_name)
    with pytest.raises(pytest.skip.Exception, match="dedicated profiles stage"):
        target(profile, dockerfile, tmp_path)
