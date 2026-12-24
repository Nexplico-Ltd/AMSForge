# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Run mandatory installed-native-worker checks in Docker or Podman."""

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

import pytest


_DIGEST_IMAGE = re.compile(r'(?:sha256:[0-9a-f]{64}|.+@sha256:[0-9a-f]{64})$')
_REVISION = re.compile(r'[0-9a-f]{40}')
_WORKER = '/opt/amsforge/bin/amsforge-cosim-worker'


def verify_provisional_acceptance_index(artifacts: Path) -> dict:
    """Fail closed when any indexed evidence or provisional verdict is altered."""
    root = Path(artifacts)
    record = json.loads((root / 'provisional-acceptance-index.json').read_bytes())
    if (record.get('schema_version') != '1.0'
            or record.get('decision') != 'no-go'
            or record.get('architecture_complete') is not False
            or record.get('correctness_qualified') is not False
            or record.get('performance_accepted') is not False
            or record.get('scheduled_comparison_trials') != 252
            or record.get('observed_comparison_trials') != 0):
        raise ValueError('provisional acceptance decision was changed')
    evidence = record.get('evidence_sha256')
    required = {
        'native-cosim-install-acceptance.json',
        'partial-performance-audit.json',
        'native-integrated-docker.log',
        'native-integrated-podman.log',
        'acceptance-document-regression.log',
        'focused-reference-no-compiler.log',
        'focused-physical-regression.log',
        'docs-regression.log',
    }
    for launcher in ('docker', 'podman'):
        for probes in (0, 16):
            stem = f'native-execution-{launcher}-probes-{probes}'
            required.add(f'{stem}.json')
            required.update(f'{stem}/{filename}' for filename in (
                'worker-maps.txt', 'process-names.txt',
                'native-manifest.json', 'python-reference-manifest.json'))
    if not isinstance(evidence, dict) or set(evidence) != required:
        raise ValueError('provisional acceptance evidence inventory is incomplete')
    for name, digest in evidence.items():
        relative = Path(name)
        if (relative.is_absolute() or '..' in relative.parts
                or not isinstance(digest, str)
                or not re.fullmatch(r'[0-9a-f]{64}', digest)):
            raise ValueError('unsafe or invalid acceptance evidence inventory')
        original = root / relative
        if (not original.is_file()
                or hashlib.sha256(original.read_bytes()).hexdigest() != digest):
            raise ValueError(f'acceptance evidence digest mismatch: {name}')
    installed = json.loads((root / 'native-cosim-install-acceptance.json').read_bytes())
    image = installed.get('image')
    if (not isinstance(image, str)
            or not _DIGEST_IMAGE.fullmatch(image)
            or installed.get('image_id') != image
            or not _REVISION.fullmatch(str(installed.get('revision', '')))
            or installed.get('image_revision_matches_expected') is not True
            or installed.get('installed_identity_matches_package') is not True
            or installed.get('worker_identity', {}).get('implementation') != 'native-worker'):
        raise ValueError('provisional installed image identity is not verified')
    for launcher in ('docker', 'podman'):
        for probes in (0, 16):
            execution = verify_saved_execution_evidence(root, launcher, probes)
            if execution.get('image') != image:
                raise ValueError('provisional execution image differs from installed image')
    audit = json.loads((root / 'partial-performance-audit.json').read_bytes())
    if (audit.get('scheduled_trials') != 252
            or audit.get('observed_trials') != 0
            or audit.get('missing_trials') != 252
            or audit.get('performance_accepted') is not False):
        raise ValueError('provisional performance audit contradicts decision')
    return record


def verify_saved_execution_evidence(artifacts: Path, launcher: str, probes: int) -> dict:
    """Verify saved original files, not just the execution record's assertions."""
    root = Path(artifacts)
    name = f'native-execution-{launcher}-probes-{probes}'
    record = json.loads((root / f'{name}.json').read_bytes())
    if (record.get('schema_version') != '1.0'
            or record.get('launcher') != launcher
            or record.get('probes') != probes
            or record.get('live_ngspice_mapping_observed') is not True
            or record.get('live_openvaf_process_observed') is not True
            or record.get('python_runtime_observed') is not False
            or record.get('scientific_artifacts_equal') is not True):
        raise ValueError('saved native execution status or provenance mismatch')
    originals = {
        'worker_maps_sha256': 'worker-maps.txt',
        'process_names_sha256': 'process-names.txt',
        'native_manifest_sha256': 'native-manifest.json',
        'python_reference_manifest_sha256': 'python-reference-manifest.json',
    }
    for digest_key, filename in originals.items():
        content = (root / name / filename).read_bytes()
        if (not content or record.get(digest_key) != hashlib.sha256(content).hexdigest()):
            raise ValueError(f'saved native execution original mismatch: {filename}')
    mappings = (root / name / 'worker-maps.txt').read_text()
    processes = (root / name / 'process-names.txt').read_text()
    if ('libngspice.so' not in mappings
            or '/amsforge-cosim-worker' not in mappings
            or re.search(r'libpython[0-9.]', mappings, re.IGNORECASE)
            or not re.search(r'^openvaf$', processes, re.MULTILINE)
            or re.search(r'^python(?:[0-9.]*)$', processes,
                         re.MULTILINE | re.IGNORECASE)):
        raise ValueError('saved native execution runtime evidence mismatch')
    return record


def validate_runtime_dependencies(output: str) -> None:
    """Validate ELF dependency probe evidence before accepting an image."""
    if not any(line.startswith('ELF ') for line in output.splitlines()):
        raise ValueError('ELF dependency probe found no executables')
    if re.search(r'\bnot found\b', output, re.IGNORECASE):
        raise ValueError('unresolved ELF dynamic dependency')
    if re.search(r'libpython|(?:^|/)python(?:[0-9.]*)?(?:\s|$)',
                 output, re.IGNORECASE | re.MULTILINE):
        raise ValueError('Python dependency detected in native worker image')


def validate_package_inventory(manifest: dict, contents: dict[str, bytes]) -> None:
    """Reject any missing, extra, or modified installed package evidence."""
    expected = manifest.get('files') if isinstance(manifest, dict) else None
    if not isinstance(expected, dict) or set(contents) != set(expected):
        raise ValueError('installed package inventory has missing or unexpected files')
    for name, content in contents.items():
        item = expected[name]
        if (not isinstance(item, dict)
                or item.get('sha256') != hashlib.sha256(content).hexdigest()
                or item.get('size') != len(content)):
            raise ValueError(f'installed package inventory mismatch: {name}')


def _required_configuration(launcher, image, artifacts):
    required = os.environ.get('AMSFORGE_REQUIRE_NATIVE_COSIM') == '1'
    configured_image = os.environ.get('AMSFORGE_NATIVE_COSIM_IMAGE', '')
    if not required and not configured_image and not image:
        pytest.skip('native co-simulation image is not configured')
    if not configured_image or not image or configured_image != image:
        message = 'required native co-simulation image is missing or does not match'
        if required:
            pytest.fail(message)
        pytest.skip(message)
    if not _DIGEST_IMAGE.fullmatch(image):
        pytest.fail('native co-simulation image must be pinned by sha256 digest')
    revision = os.environ.get('AMSFORGE_NATIVE_COSIM_REVISION', '')
    if not _REVISION.fullmatch(revision):
        pytest.fail('native co-simulation revision must be a full lowercase commit hash')
    if launcher not in ('docker', 'podman') or shutil.which(launcher) is None:
        pytest.fail(f'required native co-simulation launcher {launcher!r} is unavailable')
    configured_artifacts = os.environ.get('AMSFORGE_NATIVE_COSIM_ARTIFACTS', '')
    artifact_path = Path(artifacts).resolve()
    if not configured_artifacts or Path(configured_artifacts).resolve() != artifact_path:
        pytest.fail('native co-simulation artifact directory does not match its configured path')
    if not artifact_path.is_dir():
        pytest.fail('native co-simulation artifact directory must already exist')
    return revision, artifact_path


def _run(argv):
    result = subprocess.run(argv, capture_output=True, text=True, timeout=180)
    if result.returncode:
        pytest.fail('native worker image command failed: ' + result.stdout + result.stderr)
    return result.stdout


def run_acceptance(launcher: str, image: str, artifacts: Path) -> dict:
    """Prove pinned installed identity and absence of Python in the worker image."""
    revision, artifact_path = _required_configuration(launcher, image, artifacts)
    if (artifact_path / 'provisional-acceptance-index.json').exists():
        pytest.fail(
            'native co-simulation artifact directory has a sealed acceptance index; '
            'use a separate unsealed artifact directory to prevent evidence overwrite'
        )
    image_id = _run([launcher, 'image', 'inspect', '--format', '{{.Id}}', image]).strip()
    if re.fullmatch(r'[0-9a-f]{64}', image_id):
        image_id = 'sha256:' + image_id
    if not re.fullmatch(r'sha256:[0-9a-f]{64}', image_id):
        pytest.fail('container runtime did not return an immutable image id')
    if image.startswith('sha256:'):
        if image_id != image:
            pytest.fail('native co-simulation image id changed after selection')
    else:
        repo_digests = _run([launcher, 'image', 'inspect', '--format', '{{json .RepoDigests}}', image])
        try:
            digests = json.loads(repo_digests)
        except json.JSONDecodeError as exc:
            pytest.fail(f'container image inspection returned invalid repository digests: {exc}')
        if not isinstance(digests, list) or image not in digests:
            pytest.fail('native co-simulation image is not present under its requested immutable digest')

    identity_bytes = _run([launcher, 'run', '--rm', '--network', 'none', '--read-only',
        '--tmpfs', '/tmp:rw,noexec,nosuid,size=64m', image, '--identity']).encode()
    try:
        identity = json.loads(identity_bytes)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        pytest.fail(f'installed native worker returned invalid identity JSON: {exc}')
    required_identity = {'implementation', 'distribution_version', 'core_source_sha256',
        'worker_source_sha256', 'worker_cargo_lock_sha256', 'core_cargo_lock_sha256',
        'dependency_inventory_sha256', 'rustc', 'cargo', 'target', 'profile', 'rustflags',
        'rustc_verbose', 'compiler_pin_matches', 'runtime_qualified'}
    if not isinstance(identity, dict) or set(identity) != required_identity:
        pytest.fail('installed native worker identity has an unsupported shape')
    if identity['implementation'] != 'native-worker' or identity['target'] != 'x86_64-unknown-linux-gnu':
        pytest.fail('installed executable is not the declared native Linux worker')
    for key in ('core_source_sha256', 'worker_source_sha256', 'worker_cargo_lock_sha256',
                'core_cargo_lock_sha256', 'dependency_inventory_sha256'):
        if not isinstance(identity[key], str) or not re.fullmatch(r'[0-9a-f]{64}', identity[key]):
            pytest.fail(f'installed worker identity has an invalid {key}')

    package_output = _run([launcher, 'run', '--rm', '--network', 'none', '--read-only',
        '--tmpfs', '/tmp:rw,noexec,nosuid,size=64m', '--entrypoint', '/bin/sh', image,
        '-eu', '-c', """
sha256sum /opt/amsforge/bin/amsforge-cosim-worker
sha256sum /opt/amsforge/worker-package/amsforge-cosim-worker
cat /opt/amsforge/worker-package/package.json
"""])
    lines = package_output.splitlines()
    if len(lines) < 3:
        pytest.fail('installed native package inventory is incomplete')
    binary_digest = lines[0].split()[0]
    package_digest = lines[1].split()[0]
    try:
        package_manifest = json.loads('\n'.join(lines[2:]))
    except json.JSONDecodeError as exc:
        pytest.fail(f'installed package manifest is invalid: {exc}')
    files = package_manifest.get('files') if isinstance(package_manifest, dict) else None
    binary_entry = files.get('amsforge-cosim-worker') if isinstance(files, dict) else None
    if not isinstance(binary_entry, dict) or not re.fullmatch(
        r'[0-9a-f]{64}', binary_entry.get('sha256', '')
    ):
        pytest.fail('installed package manifest lacks a valid binary digest')
    if binary_digest != package_digest or binary_digest != binary_entry['sha256']:
        pytest.fail('installed executable differs from its packaged binary')
    inventory_output = _run([
        launcher, 'run', '--rm', '--network', 'none', '--read-only',
        '--tmpfs', '/tmp:rw,noexec,nosuid,size=64m',
        '--entrypoint', '/bin/sh', image, '-eu', '-c',
        """cd /opt/amsforge/worker-package
for file in *; do
    [ -f "$file" ] || exit 1
    [ "$file" = package.json ] && continue
    printf '%s ' "$file"
    wc -c < "$file"
    sha256sum "$file"
done""",
    ])
    inventory_lines = inventory_output.splitlines()
    if len(inventory_lines) % 2:
        pytest.fail('installed package inventory probe returned incomplete output')
    observed = {}
    for index in range(0, len(inventory_lines), 2):
        try:
            name, size = inventory_lines[index].rsplit(' ', 1)
            digest, digest_name = inventory_lines[index + 1].split(maxsplit=1)
            if name != digest_name or name in observed:
                raise ValueError('duplicate or mismatched file name')
            observed[name] = {'sha256': digest, 'size': int(size)}
        except (ValueError, IndexError) as exc:
            pytest.fail(f'invalid installed package inventory probe: {exc}')
    expected = package_manifest.get('files')
    if not isinstance(expected, dict) or expected != observed:
        pytest.fail('installed package file inventory differs from release manifest')
    installed_identity = _run([launcher, 'run', '--rm', '--network', 'none', '--read-only',
        '--tmpfs', '/tmp:rw,noexec,nosuid,size=64m', '--entrypoint', '/bin/cat', image,
        '/opt/amsforge/worker-package/identity.json'])
    try:
        matches_identity = json.loads(installed_identity) == identity
    except json.JSONDecodeError as exc:
        pytest.fail(f'installed package identity is invalid: {exc}')
    if not matches_identity:
        pytest.fail('installed executable identity differs from its packaged identity')
    labels_output = _run([launcher, 'image', 'inspect', '--format', '{{json .Config.Labels}}', image])
    try:
        labels = json.loads(labels_output)
    except json.JSONDecodeError as exc:
        pytest.fail(f'installed image labels are invalid: {exc}')
    matches_revision = isinstance(labels, dict) and labels.get(
        'org.opencontainers.image.revision'
    ) == revision
    if not matches_revision:
        pytest.fail('installed image revision differs from required source revision')
    image_user = _run([launcher, 'image', 'inspect', '--format', '{{.Config.User}}', image]).strip()
    if image_user != '1000:1000':
        pytest.fail('native worker image must use the qualified non-root runtime UID 1000:1000')

    probe = """
set -eu
! command -v python3 >/dev/null 2>&1
! command -v python >/dev/null 2>&1
! find /usr /lib -name 'libpython*.so*' -print -quit | grep -q .
find /opt/amsforge -type f -exec /bin/sh -eu -c '
    for candidate do
        if readelf -h "$candidate" >/dev/null 2>&1; then
            printf "ELF %s\n" "$candidate"
            ldd "$candidate" || {
                status=$?
                [ "$status" -eq 1 ] && readelf -d "$candidate" 2>/dev/null \
                    | grep -q "There is no dynamic section" && continue
                exit "$status"
            }
        fi
    done
' sh {} +
PATH=/opt/amsforge/tools/openvaf/bin:/opt/amsforge/tools/ngspice-baseline/bin:$PATH openvaf --version
"""
    runtime_output = _run([launcher, 'run', '--rm', '--network', 'none', '--read-only',
        '--tmpfs', '/tmp:rw,noexec,nosuid,size=64m', '--entrypoint', '/bin/sh', image,
        '-eu', '-c', probe])
    try:
        validate_runtime_dependencies(runtime_output)
    except ValueError as exc:
        pytest.fail(str(exc))

    record = {'schema_version': '1.0', 'revision': revision, 'launcher': launcher,
        'image': image, 'image_id': image_id, 'worker_identity': identity,
        'worker_identity_sha256': hashlib.sha256(identity_bytes).hexdigest(),
        'package_binary_sha256': binary_digest, 'package_manifest': package_manifest,
        'installed_identity_matches_package': matches_identity,
        'image_revision_matches_expected': matches_revision,
        'runtime_user': image_user,
        'runtime_probe': runtime_output}
    target = artifact_path / 'native-cosim-install-acceptance.json'
    target.write_text(json.dumps(record, sort_keys=True, indent=2) + '\n')
    return record
