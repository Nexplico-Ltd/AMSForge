# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from tests.integration.container_build import BASE_IMAGE, BASE_DIGEST
import yaml
from yaml.constructor import ConstructorError


ROOT = Path(__file__).parents[2]
REFERENCE_BASE_IMAGE = "docker.io/hpretl/iic-osic-tools:2025.01"
REFERENCE_BASE_DIGEST = "sha256:cae99f40aa3c60354db4898950301dbc2b6f88aad439eaedb141c3ca67886d50"
REQUIRED_IDENTITIES = (
    "manifest_schema_version",
    "runtime_profile",
    "base_image",
    "image_digest",
    "python",
    "ngspice",
    "ngspice_shared_library",
    "ngspice_shared_library_sha256",
    "openvaf",
    "amsforge",
    "project_revision",
    "source_dirty_state",
    "build_context_digest",
    "validation_status",
)


class UniqueKeyLoader(yaml.SafeLoader):
    pass


def construct_unique_mapping(loader, node, deep=False):
    mapping = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in mapping:
            raise ConstructorError(
                "while constructing a mapping",
                node.start_mark,
                f"found duplicate key {key!r}",
                key_node.start_mark,
            )
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


UniqueKeyLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    construct_unique_mapping,
)


def parse_manifest(output: str) -> dict:
    manifest = yaml.load(output, Loader=UniqueKeyLoader)
    assert isinstance(manifest, dict)
    assert set(REQUIRED_IDENTITIES).issubset(manifest)
    for key in REQUIRED_IDENTITIES:
        assert isinstance(manifest[key], str)
        assert manifest[key].strip()
    hashes = manifest.get("configuration_hashes")
    assert isinstance(hashes, dict)
    assert set(hashes) == {"tool_manifest", "locked_dependencies"}
    assert all(isinstance(value, str) and value.strip() for value in hashes.values())
    assert manifest["validation_status"] in {"complete", "incomplete"}
    for key in ("runtime_profile", "base_image", "image_digest"):
        value = manifest[key]
        if value.startswith(("unavailable:", "unresolved:")):
            continue
        if key == "runtime_profile":
            assert value in {"amsforge-dev", "amsforge-ci"}
        elif key == "base_image":
            assert value in {BASE_IMAGE, REFERENCE_BASE_IMAGE}
        else:
            assert value in {BASE_DIGEST, REFERENCE_BASE_DIGEST}

    incomplete_identity = any(
        value.startswith(("unavailable:", "unresolved:"))
        for key, value in manifest.items()
        if key != "validation_status" and isinstance(value, str)
    ) or any(
        value.startswith(("unavailable:", "unresolved:"))
        for value in hashes.values()
    ) or manifest["source_dirty_state"] != "clean"
    assert (manifest["validation_status"] == "incomplete") == incomplete_identity
    return manifest


def write_fake_tool(directory: Path, name: str, body: str) -> None:
    tool = directory / name
    tool.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    tool.chmod(0o755)


def run_environment_script(fake_bin: Path | None = None) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    if fake_bin is not None:
        environment["PATH"] = f"{fake_bin}{os.pathsep}{environment['PATH']}"
    return subprocess.run(
        ["sh", str(ROOT / "docker/amsforge-env.sh")],
        cwd=ROOT,
        env=environment,
        text=True,
        capture_output=True,
        check=False,
    )


def test_dev_image_uses_validated_minimal_runtime():
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "FROM ${AMSFORGE_TOOLCHAIN_IMAGE}" in dockerfile
    assert f"FROM {BASE_IMAGE}@{BASE_DIGEST}" in (ROOT / "docker/toolchain/Dockerfile").read_text()
    assert "latest" not in dockerfile
    assert 'ENTRYPOINT ["amsforge"]' in dockerfile
    assert 'COPY --chown=1000:1000 . ${AMSFORGE_HOME}/source' in dockerfile
    assert 'RUN python3 -m venv "${AMSFORGE_HOME}/venv"' in dockerfile
    assert (
        '"${AMSFORGE_HOME}/venv/bin/python" -m pip install --no-cache-dir "${AMSFORGE_HOME}/source"'
        in dockerfile
    )
    assert dockerfile.index('COPY --chown=1000:1000 . ${AMSFORGE_HOME}/source') < (
        dockerfile.index('RUN python3 -m venv')
    )


def test_mvp_profiles_pin_dependencies_and_share_current_native_capabilities():
    """Both public profiles must execute the qualified mixed-model workflow."""
    lock = ROOT / 'requirements.lock'
    assert lock.is_file(), 'MVP profiles require recorded dependency pins'
    pins = [line for line in lock.read_text().splitlines()
            if line.strip() and not line.startswith('#')]
    assert all('==' in line and not any(c in line for c in '<>~') for line in pins)
    assert 'lark==1.3.1' in pins
    assert 'pytest==8.4.2' in pins
    assert 'PyYAML==6.0.2' in pins
    for path in (ROOT / 'Dockerfile', ROOT / 'docker/Dockerfile.ci'):
        text = path.read_text()
        assert '-r "${AMSFORGE_HOME}/source/requirements.lock"' in text
        assert '--no-deps --no-build-isolation' in text
        assert 'verify-record' in text
        native = (ROOT / 'docker/toolchain/Dockerfile').read_text()
        assert 'build.sh /opt/amsforge/tools/ngspice-storage' in native
        assert 'AMSFORGE_NGSPICE_SHARED_LIBRARY=/opt/amsforge/tools/ngspice-storage/lib/libngspice.so' in native
        assert 'OMP_NUM_THREADS=1' in native


def test_ci_image_is_headless_and_has_explicit_entrypoint():
    dockerfile = (ROOT / "docker/Dockerfile.ci").read_text(encoding="utf-8")
    assert "FROM ${AMSFORGE_TOOLCHAIN_IMAGE}" in dockerfile
    assert f"FROM {BASE_IMAGE}@{BASE_DIGEST}" in (ROOT / "docker/toolchain/Dockerfile").read_text()
    assert 'ENTRYPOINT ["amsforge"]' in dockerfile
    assert "VNC" not in dockerfile.upper()
    assert 'COPY --chown=1000:1000 . ${AMSFORGE_HOME}/source' in dockerfile
    assert 'RUN python3 -m venv "${AMSFORGE_HOME}/venv"' in dockerfile
    assert (
        '"${AMSFORGE_HOME}/venv/bin/python" -m pip install --no-cache-dir "${AMSFORGE_HOME}/source"'
        in dockerfile
    )
    assert dockerfile.index('COPY --chown=1000:1000 . ${AMSFORGE_HOME}/source') < (
        dockerfile.index('RUN python3 -m venv')
    )


def test_entrypoint_routes_env_and_other_commands_to_python_cli():
    entrypoint = (ROOT / "docker/amsforge-entrypoint.sh").read_text(encoding="utf-8")
    assert 'env)' in entrypoint
    assert 'exec sh "${ENV_COMMAND}"' in entrypoint
    assert 'VENV_PYTHON=${AMSFORGE_HOME:-/opt/amsforge}/venv/bin/python' in entrypoint
    assert 'exec "${VENV_PYTHON}" -m amsforge "$@"' in entrypoint
    assert 'exec python3 -m amsforge "$@"' in entrypoint
    assert "not installable" not in entrypoint


def test_images_preserve_analog_backend_tool_paths_without_gui_startup():
    for path in (ROOT / "Dockerfile", ROOT / "docker/Dockerfile.ci"):
        dockerfile = (ROOT / "docker/toolchain/Dockerfile").read_text(encoding="utf-8")
        assert "/opt/amsforge/tools/ngspice-baseline/bin" in dockerfile
        assert "/opt/amsforge/tools/openvaf/bin" in dockerfile
        assert "/opt/amsforge/tools/ngspice-baseline/lib" in dockerfile


def test_compose_mounts_explicit_workspace_and_artifacts():
    compose = (ROOT / "docker/compose.yml").read_text(encoding="utf-8")
    assert "AMSFORGE_BUILD_CONTEXT" in compose
    assert "AMSFORGE_ARTIFACTS" in compose
    assert ":/workspace:ro" in compose
    assert ":/artifacts" in compose
    assert "image: amsforge-ci" in compose


def test_manifest_records_image_and_tool_identity():
    manifest = parse_manifest(
        (ROOT / "docker/tool-manifest.yml").read_text(encoding="utf-8")
    )
    assert manifest["base_image"] == BASE_IMAGE
    assert manifest["image_digest"] == BASE_DIGEST


def test_environment_inspection_is_machine_readable_and_reports_missing_values(monkeypatch, tmp_path):
    # Select an absent library: the script otherwise finds one installed under /opt on the host.
    monkeypatch.setenv("AMSFORGE_NGSPICE_SHARED_LIBRARY", str(tmp_path / "absent.so"))
    result = run_environment_script()

    assert result.returncode == 0, result.stderr
    manifest = parse_manifest(result.stdout)
    assert manifest["base_image"] == BASE_IMAGE
    assert manifest["image_digest"] == BASE_DIGEST
    assert manifest["validation_status"] == "incomplete"
    assert manifest["ngspice_shared_library"].startswith(("unavailable:", "unresolved:"))
    assert manifest["ngspice_shared_library_sha256"].startswith(("unavailable:", "unresolved:"))


def test_ngspice_shared_library_identity_is_reported(tmp_path, monkeypatch):
    source = tmp_path / "source"
    (source / "docker").mkdir(parents=True)
    (source / "docker" / "tool-manifest.yml").write_text("test: true\n")
    (source / "requirements.lock").write_text("# fixture\n")
    (tmp_path / "context.sha256").write_text("sha256:" + "a" * 64 + "\n")
    library = tmp_path / "libngspice.so.0"
    library.write_bytes(b"fixture shared library")
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    write_fake_tool(fake_bin, "nm", "printf '000 T ngSpice_Init\\n000 T ngSpice_Init_Sync\\n000 T ngSpice_Circ\\n000 T ngSpice_Command\\n000 T ngSpice_running\\n000 T ngSpice_AllVecs\\n000 T ngSpice_CurPlot\\n'")
    for tool, body in (("python3", 'if [ "$1" = --version ]; then printf "Python 3.11.9\\n"; else printf "0.1.0\\n"; fi'), ("ngspice", "printf '******\\n** ngspice-44.2 : Simulator\\n******\\n'"), ("openvaf", "printf 'OpenVAF 23.5.0\\n'")):
        write_fake_tool(fake_bin, tool, body)
    monkeypatch.setenv("AMSFORGE_HOME", str(tmp_path))
    monkeypatch.setenv("AMSFORGE_RUNTIME_PROFILE", "amsforge-ci")
    monkeypatch.setenv("AMSFORGE_SOURCE_DIRTY_STATE", "clean")
    monkeypatch.setenv("AMSFORGE_REVISION", "a" * 40)
    monkeypatch.setenv("AMSFORGE_BASE_IMAGE", REFERENCE_BASE_IMAGE)
    monkeypatch.setenv("AMSFORGE_BASE_IMAGE_DIGEST", REFERENCE_BASE_DIGEST)
    monkeypatch.setenv("AMSFORGE_NGSPICE_SHARED_LIBRARY", str(library))
    manifest = parse_manifest(run_environment_script(fake_bin).stdout)
    assert manifest["ngspice_shared_library"] == str(library)
    assert manifest["ngspice_shared_library_sha256"] == __import__("hashlib").sha256(library.read_bytes()).hexdigest()
    assert manifest["validation_status"] == "complete"


def test_missing_ngspice_shared_library_marks_manifest_incomplete(tmp_path, monkeypatch):
    monkeypatch.setenv("AMSFORGE_NGSPICE_SHARED_LIBRARY", str(tmp_path / "missing.so"))
    manifest = parse_manifest(run_environment_script().stdout)
    assert manifest["ngspice_shared_library"].startswith("unavailable:")
    assert manifest["ngspice_shared_library_sha256"].startswith("unavailable:")
    assert manifest["validation_status"] == "incomplete"


def test_environment_inspection_reports_failed_tool_probes(tmp_path):
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    for tool in ("python3", "ngspice", "openvaf"):
        write_fake_tool(fake_bin, tool, "exit 7")

    result = run_environment_script(fake_bin)

    assert result.returncode == 0, result.stderr
    manifest = parse_manifest(result.stdout)
    for key in ("python", "ngspice", "openvaf", "amsforge"):
        assert manifest[key].startswith("unavailable:")
    assert manifest["validation_status"] == "incomplete"


def test_environment_inspection_reports_empty_tool_probes(tmp_path):
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    for tool in ("python3", "ngspice", "openvaf"):
        write_fake_tool(fake_bin, tool, "exit 0")

    result = run_environment_script(fake_bin)

    assert result.returncode == 0, result.stderr
    manifest = parse_manifest(result.stdout)
    for key in ("python", "ngspice", "openvaf", "amsforge"):
        assert manifest[key].startswith("unavailable:")
    assert manifest["validation_status"] == "incomplete"


def test_successful_multiline_tool_banners(tmp_path):
    write_fake_tool(tmp_path, "python3", "printf 'Python 3.11.9\\n'")
    write_fake_tool(tmp_path, "ngspice", "printf '\\n******\\n** ngspice-44.2 : Circuit level simulation program\\n******\\n'")
    write_fake_tool(tmp_path, "openvaf", "printf '\\nOpenVAF 23.5.0\\nCopyright example\\n'")
    result = run_environment_script(tmp_path)
    manifest = parse_manifest(result.stdout)
    assert manifest["python"] == "Python 3.11.9"
    assert manifest["ngspice"] == "ngspice-44.2"
    assert manifest["openvaf"] == "OpenVAF 23.5.0"


@pytest.mark.parametrize("banner", ["******", "warning: no usable version", "ngspice-unknown"])
def test_successful_unrecognized_banners_are_unavailable(tmp_path, banner):
    for tool in ("python3", "ngspice", "openvaf"):
        write_fake_tool(tmp_path, tool, f"printf '%s\\n' '{banner}'")
    manifest = parse_manifest(run_environment_script(tmp_path).stdout)
    for key in ("python", "ngspice", "openvaf", "amsforge"):
        assert manifest[key].startswith("unavailable:")


@pytest.mark.parametrize("key,value", [
    ("AMSFORGE_RUNTIME_PROFILE", "unresolved"),
    ("AMSFORGE_RUNTIME_PROFILE", "invalid"),
    ("AMSFORGE_BASE_IMAGE", "unresolved"),
    ("AMSFORGE_BASE_IMAGE", "untrusted:latest"),
    ("AMSFORGE_BASE_IMAGE_DIGEST", "sha256:invalid"),
    ("AMSFORGE_BASE_IMAGE_DIGEST", "unresolved"),
])
def test_invalid_runtime_identity_is_unresolved(monkeypatch, key, value):
    monkeypatch.setenv(key, value)
    field = {"AMSFORGE_RUNTIME_PROFILE": "runtime_profile", "AMSFORGE_BASE_IMAGE": "base_image", "AMSFORGE_BASE_IMAGE_DIGEST": "image_digest"}[key]
    manifest = parse_manifest(run_environment_script().stdout)
    assert manifest[field].startswith("unresolved:")
    assert manifest["validation_status"] == "incomplete"


def test_dockerignore_excludes_private_state_at_any_depth():
    rules = set((ROOT / ".dockerignore").read_text().splitlines())
    for name in (".env", ".env.*", ".codex", ".claude", ".copilot", ".gemini", ".sesshu", ".superpowers", ".agents", ".docker", ".devcontainer/local", "__pycache__", ".pytest_cache", ".venv"):
        assert f"**/{name}" in rules
    assert "!**/.env.example" in rules


def test_context_digest_changes_with_content_path_and_mode(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    script = source / "entrypoint.sh"
    script.write_text("exit 0\n")

    def digest():
        return subprocess.run([sys.executable, str(ROOT / "docker/context-digest.py"), str(source)], text=True, capture_output=True, check=True).stdout.strip()

    initial = digest()
    assert re.fullmatch(r"sha256:[0-9a-f]{64}", initial)
    assert digest() == initial
    os.utime(script, (1, 1))
    assert digest() == initial
    script.write_text("exit 1\n")
    changed = digest()
    assert changed != initial
    script.chmod(0o755)
    executable = digest()
    assert executable != changed
    script.rename(source / "renamed.sh")
    assert digest() != executable


def test_clean_context_export_rejects_dirty_inputs(tmp_path):
    def git(*args):
        return subprocess.run(["git", *args], cwd=tmp_path, capture_output=True, text=True, check=True)

    git("init")
    (tmp_path / "tracked").write_text("baseline")
    (tmp_path / ".gitignore").write_text(".env\n")
    git("add", "tracked", ".gitignore")
    git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-m", "Test baseline")
    (tmp_path / ".env").write_text("dummy private value")
    command = ["sh", str(ROOT / "docker/prepare-context.sh")]
    result = subprocess.run(command, cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    context = Path(result.stdout.strip())
    try:
        assert (context / "tracked").read_text() == "baseline"
        assert not (context / ".env").exists()
        assert not (context / ".git").exists()
    finally:
        shutil.rmtree(context)
    for name in ("tracked", "untracked"):
        (tmp_path / name).write_text("changed")
        result = subprocess.run(command, cwd=tmp_path, capture_output=True, text=True)
        assert result.returncode != 0
        assert "clean" in result.stderr
        git("restore", "tracked")


def test_host_manifest_does_not_claim_built_context():
    manifest = parse_manifest(run_environment_script().stdout)
    assert manifest["source_dirty_state"] in {"clean", "dirty"}
    assert manifest["build_context_digest"].startswith("unresolved:")


def test_environment_manifest_reads_amsforge_version_from_venv(tmp_path, monkeypatch):
    home = tmp_path / "home"
    python = home / "venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    write_fake_tool(python.parent, "python", 'printf "0.2.3\\n"')
    (home / "source" / "docker").mkdir(parents=True)
    (home / "source" / "docker" / "tool-manifest.yml").write_text("test: true\\n")

    monkeypatch.setenv("AMSFORGE_HOME", str(home))
    monkeypatch.setenv("AMSFORGE_RUNTIME_PROFILE", "amsforge-ci")
    monkeypatch.setenv("AMSFORGE_SOURCE_DIRTY_STATE", "clean")
    monkeypatch.setenv("AMSFORGE_REVISION", "a" * 40)
    monkeypatch.setenv("AMSFORGE_BASE_IMAGE", BASE_IMAGE)
    monkeypatch.setenv("AMSFORGE_BASE_IMAGE_DIGEST", BASE_DIGEST)

    manifest = parse_manifest(run_environment_script().stdout)

    assert manifest["amsforge"] == "AMSForge 0.2.3"


@pytest.mark.parametrize("overrides,field", [
    ({}, None),
    ({"AMSFORGE_RUNTIME_PROFILE": "unresolved"}, "runtime_profile"),
    ({"AMSFORGE_BASE_IMAGE": ""}, "base_image"),
    ({"AMSFORGE_BASE_IMAGE_DIGEST": ""}, "image_digest"),
    ({"AMSFORGE_SOURCE_DIRTY_STATE": "dirty"}, "source_dirty_state"),
    ({"AMSFORGE_SOURCE_DIRTY_STATE": "unknown"}, "source_dirty_state"),
    ({"AMSFORGE_REVISION": "unresolved"}, "project_revision"),
])
def test_validation_status_with_otherwise_complete_identities(tmp_path, monkeypatch, overrides, field):
    source = tmp_path / "source"
    source.mkdir()
    (source / "requirements.lock").write_text("# Test-only lock fixture\n")
    (tmp_path / "context.sha256").write_text("sha256:" + "a" * 64 + "\n")
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    write_fake_tool(fake_bin, "python3", 'if [ "$1" = --version ]; then printf "Python 3.11.9\\n"; else printf "0.1.0\\n"; fi')
    write_fake_tool(fake_bin, "ngspice", "printf '******\\n** ngspice-44.2 : Simulator\\n******\\n'")
    write_fake_tool(fake_bin, "openvaf", "printf 'OpenVAF 23.5.0\\n'")
    library = tmp_path / "libngspice.so.0"
    library.write_bytes(b"fixture shared library")
    write_fake_tool(fake_bin, "nm", "printf '000 T ngSpice_Init\\n000 T ngSpice_Init_Sync\\n000 T ngSpice_Circ\\n000 T ngSpice_Command\\n000 T ngSpice_running\\n000 T ngSpice_AllVecs\\n000 T ngSpice_CurPlot\\n'")
    monkeypatch.setenv("AMSFORGE_NGSPICE_SHARED_LIBRARY", str(library))
    values = {
        "AMSFORGE_HOME": str(tmp_path),
        "AMSFORGE_RUNTIME_PROFILE": "amsforge-ci",
        "AMSFORGE_SOURCE_DIRTY_STATE": "clean",
        "AMSFORGE_REVISION": "a" * 40,
        "AMSFORGE_BASE_IMAGE": REFERENCE_BASE_IMAGE,
        "AMSFORGE_BASE_IMAGE_DIGEST": REFERENCE_BASE_DIGEST,
        **overrides,
    }
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    manifest = parse_manifest(run_environment_script(fake_bin).stdout)
    assert manifest["validation_status"] == ("complete" if field is None else "incomplete")
    if field is not None and manifest[field] != "dirty":
        assert manifest[field].startswith("unresolved:")


def test_failed_recognizable_banner_is_unavailable(tmp_path):
    write_fake_tool(tmp_path, "ngspice", "printf 'ngspice-44.2\\n'; exit 7")
    manifest = parse_manifest(run_environment_script(tmp_path).stdout)
    assert manifest["ngspice"].startswith("unavailable:")


def test_test_dependencies_are_declared():
    requirements = (ROOT / "requirements-test.txt").read_text()
    assert "pytest==" in requirements
    assert "PyYAML==" in requirements
    assert "Python 3.11" in requirements


def test_environment_inspection_records_checkout_revision():
    expected_revision = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=True,
    ).stdout.strip()
    result = subprocess.run(
        ["sh", str(ROOT / "docker/amsforge-env.sh")],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=True,
    )

    assert f'project_revision: "{expected_revision}"' in result.stdout


def test_entrypoint_dispatches_analysis_and_rejects_unimplemented_compile():
    analyze = subprocess.run(
        ["sh", str(ROOT / "docker/amsforge-entrypoint.sh"), "analyze",
         "tests/frontend/corpus/supported_basic.vams", "--format", "json"],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    assert analyze.returncode == 0, analyze.stderr
    assert '"status":"supported"' in analyze.stdout

    result = subprocess.run(
        ["sh", str(ROOT / "docker/amsforge-entrypoint.sh"), "compile", "model.vams"],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode != 0
    assert "--emit-ir" in result.stderr
    assert result.stdout == ""


def test_docker_and_podman_document_the_same_runtime_contract():
    documentation = (ROOT / "docker/README.md").read_text(encoding="utf-8")
    for launcher in ("docker", "podman"):
        assert f"{launcher} build" in documentation
        assert f"{launcher} run" in documentation
    for contract in (
        "AMSFORGE_REVISION",
        "Dockerfile",
        "docker/Dockerfile.ci",
        "/workspace:ro",
        "/artifacts",
        "amsforge-dev",
        "amsforge-ci",
        " env",
    ):
        assert documentation.count(contract) >= 2


def test_podman_documentation_uses_rootless_safe_uid_mapping():
    documentation = (ROOT / "docker/README.md").read_text(encoding="utf-8")
    runtime_documentation = (ROOT / "docs/CONTAINER_RUNTIME.md").read_text(encoding="utf-8")
    combined = documentation + "\n" + runtime_documentation

    assert "--userns=keep-id" not in combined
    assert "rootless podman" in combined.lower()
    assert "--user 0:0" in combined
    assert '$(id -u):$(id -g)' in combined


def test_podman_uid_mapping_explanation_is_outside_shell_code_block():
    runtime_documentation = (ROOT / "docs/CONTAINER_RUNTIME.md").read_text(encoding="utf-8")

    assert 'amsforge-ci env\n```\n\nFor rootless Podman' in runtime_documentation


def test_container_documentation_preserves_dependency_license_boundary():
    documentation = (ROOT / "docker/README.md").read_text(encoding="utf-8")
    normalized = " ".join(documentation.split())

    assert "IIC-OSIC-TOOLS is an execution dependency" in normalized
    assert "does not cover all bundled tools, PDKs, models, or data" in normalized
    for notice_location in ("/tool_metadata.yml", "/usr/share/doc", "/foss/tools", "/foss/pdks"):
        assert notice_location in documentation


def test_podman_accepts_launcher_neutral_container_options():
    if shutil.which("podman") is None:
        pytest.skip("Podman is unavailable")
    # A cold Podman start on a hosted runner can take longer than 5 seconds.
    info = subprocess.run(
        ["podman", "info"],
        text=True,
        capture_output=True,
        check=False,
        timeout=30,
    )
    if info.returncode != 0:
        pytest.skip("Podman service is unavailable")
    result = subprocess.run(
        ["podman", "run", "--help"],
        text=True,
        capture_output=True,
        check=False,
        timeout=30,
    )

    assert result.returncode == 0, result.stderr
    for option in ("--read-only", "--volume", "--rm"):
        assert option in result.stdout


@pytest.mark.parametrize('corrupt', (False, True))
def test_environment_reports_verified_storage_capability(tmp_path, monkeypatch, corrupt):
    import hashlib
    import json
    from tests.backend.test_ngspice_storage import storage_metadata
    library = tmp_path / 'libngspice.so.0'; library.write_bytes(b'native fixture')
    link = tmp_path / 'libngspice.so'; link.symlink_to(library)
    metadata = storage_metadata(library)
    sidecar = Path(str(library) + '.storage.json')
    sidecar.write_text(json.dumps(metadata))
    if corrupt: library.write_bytes(b'altered fixture')
    fake_bin = tmp_path / 'bin'; fake_bin.mkdir()
    write_fake_tool(fake_bin, 'nm', "printf '000 T ngSpice_Init\\n000 T ngSpice_Init_Sync\\n000 T ngSpice_Circ\\n000 T ngSpice_Command\\n000 T ngSpice_running\\n'")
    monkeypatch.setenv('AMSFORGE_NGSPICE_SHARED_LIBRARY', str(link))
    monkeypatch.setenv('PYTHONPATH', str(ROOT / 'src'))
    result = run_environment_script(fake_bin)
    assert result.returncode == 0, result.stderr
    manifest = parse_manifest(result.stdout)
    assert manifest['ngspice_shared_library'] == str(library)
    if corrupt:
        assert manifest['ngspice_storage_capability'].startswith('unavailable:')
        assert manifest['validation_status'] == 'incomplete'
    else:
        assert manifest['ngspice_storage_capability'] == 'circuit-scoped-save-none-v2'
        assert manifest['ngspice_storage_manifest_sha256'] == hashlib.sha256(sidecar.read_bytes()).hexdigest()


def test_ci_openmp_worker_default_is_pinned_and_reported(monkeypatch):
    dockerfile = (ROOT / 'docker/toolchain/Dockerfile').read_text()
    assert 'OMP_NUM_THREADS=1' in dockerfile
    monkeypatch.setenv('OMP_NUM_THREADS', '1')
    manifest = parse_manifest(run_environment_script().stdout)
    assert manifest['openmp_num_threads'] == '1'


@pytest.mark.parametrize('supplied,expected', [
    (None, 'not configured: runtime default'), ('', ''), ('1', '1'), ('2,3', '2,3'),
])
def test_environment_records_actual_openmp_setting(monkeypatch, supplied, expected):
    if supplied is None:
        monkeypatch.delenv('OMP_NUM_THREADS', raising=False)
    else:
        monkeypatch.setenv('OMP_NUM_THREADS', supplied)
    manifest = parse_manifest(run_environment_script().stdout)
    assert manifest['openmp_num_threads'] == expected
