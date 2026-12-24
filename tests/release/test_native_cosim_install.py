# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Installed native worker gates are mandatory when qualification is requested."""

import hashlib
import json
from pathlib import Path
import shutil

import pytest


def test_provisional_index_rejects_tampered_evidence(tmp_path):
    from tests.integration.native_cosim_containers import verify_provisional_acceptance_index

    indexed = {'a.txt': hashlib.sha256(b'original').hexdigest()}
    (tmp_path / 'a.txt').write_bytes(b'original')
    record = {
        'schema_version': '1.0', 'decision': 'no-go',
        'architecture_complete': False, 'correctness_qualified': False,
        'performance_accepted': False, 'scheduled_comparison_trials': 252,
        'observed_comparison_trials': 0, 'evidence_sha256': indexed,
    }
    path = tmp_path / 'provisional-acceptance-index.json'
    path.write_text(json.dumps(record))
    with pytest.raises(ValueError, match='inventory'):
        verify_provisional_acceptance_index(tmp_path)
    record['evidence_sha256'] = {
        f'substitute-{index}.txt': hashlib.sha256(b'original').hexdigest()
        for index in range(28)
    }
    path.write_text(json.dumps(record))
    with pytest.raises(ValueError, match='inventory'):
        verify_provisional_acceptance_index(tmp_path)
    record['decision'] = 'accepted'
    path.write_text(json.dumps(record))
    with pytest.raises(ValueError, match='decision'):
        verify_provisional_acceptance_index(tmp_path)


def test_saved_provisional_index_matches_current_evidence_when_present():
    from tests.integration.native_cosim_containers import verify_provisional_acceptance_index

    root = Path(__file__).resolve().parents[2] / 'artifacts/native-cosim-20261022'
    if not (root / 'provisional-acceptance-index.json').is_file():
        pytest.skip('local evidence index is not present; verify on qualification host')
    assert verify_provisional_acceptance_index(root)['decision'] == 'no-go'


def test_provisional_index_rejects_rehashed_image_identity_mismatch(tmp_path):
    from tests.integration.native_cosim_containers import verify_provisional_acceptance_index

    source = Path(__file__).resolve().parents[2] / 'artifacts/native-cosim-20261022'
    index_path = source / 'provisional-acceptance-index.json'
    if not index_path.is_file():
        pytest.skip('local sealed evidence is unavailable; verify on qualification host')
    index = json.loads(index_path.read_text())
    for filename in index['evidence_sha256']:
        destination = tmp_path / filename
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / filename, destination)
    target = 'native-execution-docker-probes-0.json'
    execution = json.loads((tmp_path / target).read_text())
    execution['image'] = 'sha256:' + '0' * 64
    (tmp_path / target).write_text(json.dumps(execution))
    index['evidence_sha256'][target] = hashlib.sha256(
        (tmp_path / target).read_bytes()
    ).hexdigest()
    (tmp_path / 'provisional-acceptance-index.json').write_text(json.dumps(index))
    with pytest.raises(ValueError, match='execution image differs'):
        verify_provisional_acceptance_index(tmp_path)


def test_saved_native_execution_evidence_rechecks_originals(tmp_path):
    from tests.integration.native_cosim_containers import verify_saved_execution_evidence

    name = 'native-execution-docker-probes-16'
    directory = tmp_path / name
    directory.mkdir()
    files = {
        'worker-maps.txt': b'/opt/amsforge/bin/amsforge-cosim-worker\nlibngspice.so\n',
        'process-names.txt': b'amsforge-cosim-\nopenvaf\n',
        'native-manifest.json': b'{"native":true}\n',
        'python-reference-manifest.json': b'{"reference":true}\n',
    }
    fields = {
        'worker-maps.txt': 'worker_maps_sha256',
        'process-names.txt': 'process_names_sha256',
        'native-manifest.json': 'native_manifest_sha256',
        'python-reference-manifest.json': 'python_reference_manifest_sha256',
    }
    record = {
        'schema_version': '1.0', 'launcher': 'docker', 'probes': 16,
        'live_ngspice_mapping_observed': True,
        'live_openvaf_process_observed': True,
        'python_runtime_observed': False,
        'scientific_artifacts_equal': True,
    }
    for filename, data in files.items():
        (directory / filename).write_bytes(data)
        record[fields[filename]] = hashlib.sha256(data).hexdigest()
    (tmp_path / f'{name}.json').write_text(json.dumps(record))
    assert verify_saved_execution_evidence(tmp_path, 'docker', 16) == record
    (tmp_path / f'{name}.json').write_text(json.dumps({**record, 'launcher': 'podman'}))
    with pytest.raises(ValueError, match='status or provenance'):
        verify_saved_execution_evidence(tmp_path, 'docker', 16)
    (tmp_path / f'{name}.json').write_text(json.dumps(record))
    for filename, data in files.items():
        (directory / filename).write_bytes(data + b'tampered')
        with pytest.raises(ValueError, match='original mismatch'):
            verify_saved_execution_evidence(tmp_path, 'docker', 16)
        (directory / filename).write_bytes(data)


def test_runtime_dependency_probe_rejects_missing_libraries_and_python():
    from tests.integration.native_cosim_containers import validate_runtime_dependencies

    valid = (
        'ELF /opt/amsforge/bin/amsforge-cosim-worker\n'
        'linux-vdso.so.1 (0x0000)\n'
        'libc.so.6 => /lib/x86_64-linux-gnu/libc.so.6 (0x0000)\n'
        'ELF /opt/amsforge/tools/openvaf/bin/openvaf\n'
        'libm.so.6 => /lib/x86_64-linux-gnu/libm.so.6 (0x0000)\n'
    )
    validate_runtime_dependencies(valid)
    with pytest.raises(ValueError, match='unresolved'):
        validate_runtime_dependencies(valid + 'libmissing.so => not found\n')
    with pytest.raises(ValueError, match='Python'):
        validate_runtime_dependencies(valid + 'libpython3.12.so => /usr/lib/libpython3.12.so\n')
    with pytest.raises(ValueError, match='ELF'):
        validate_runtime_dependencies('no executables found\n')


def test_installed_package_inventory_validates_every_file():
    from tests.integration.native_cosim_containers import validate_package_inventory

    files = {
        'amsforge-cosim-worker': b'worker',
        'dependencies.json': b'{"locked":true}',
        'source-and-licenses.tar.gz': b'licenses',
    }
    manifest = {
        'files': {
            name: {'sha256': hashlib.sha256(content).hexdigest(), 'size': len(content)}
            for name, content in files.items()
        }
    }
    validate_package_inventory(manifest, files)
    for changed_name in files:
        altered = dict(files)
        altered[changed_name] = altered[changed_name] + b'corrupted'
        with pytest.raises(ValueError, match=changed_name):
            validate_package_inventory(manifest, altered)
    with pytest.raises(ValueError, match='unexpected'):
        validate_package_inventory(manifest, {**files, 'unexpected': b'extra'})
    with pytest.raises(ValueError, match='missing'):
        validate_package_inventory(manifest, {'amsforge-cosim-worker': b'worker'})


def test_required_gate_fails_instead_of_skipping_when_image_is_missing(monkeypatch, tmp_path):
    from tests.integration.native_cosim_containers import run_acceptance

    monkeypatch.setenv('AMSFORGE_REQUIRE_NATIVE_COSIM', '1')
    monkeypatch.delenv('AMSFORGE_NATIVE_COSIM_IMAGE', raising=False)
    monkeypatch.setenv('AMSFORGE_NATIVE_COSIM_REVISION', 'a' * 40)
    monkeypatch.setenv('AMSFORGE_NATIVE_COSIM_ARTIFACTS', str(tmp_path))
    with pytest.raises(pytest.fail.Exception, match='required native co-simulation image'):
        run_acceptance('docker', '', tmp_path)


def test_installed_acceptance_refuses_to_overwrite_sealed_evidence(monkeypatch, tmp_path):
    from tests.integration import native_cosim_containers

    monkeypatch.setenv('AMSFORGE_REQUIRE_NATIVE_COSIM', '1')
    monkeypatch.setenv('AMSFORGE_NATIVE_COSIM_IMAGE', 'sha256:' + 'a' * 64)
    monkeypatch.setenv('AMSFORGE_NATIVE_COSIM_REVISION', 'b' * 40)
    monkeypatch.setenv('AMSFORGE_NATIVE_COSIM_ARTIFACTS', str(tmp_path))
    monkeypatch.setattr(native_cosim_containers.shutil, 'which', lambda _: '/usr/bin/docker')
    (tmp_path / 'provisional-acceptance-index.json').write_text('sealed evidence\n')

    def must_not_run(*args, **kwargs):
        raise AssertionError('container command executed before sealed evidence guard')

    monkeypatch.setattr(native_cosim_containers, '_run', must_not_run)
    with pytest.raises(pytest.fail.Exception, match='sealed acceptance index'):
        native_cosim_containers.run_acceptance(
            'docker', 'sha256:' + 'a' * 64, tmp_path
        )


def test_optional_gate_skips_when_no_image_is_configured(monkeypatch, tmp_path):
    from tests.integration.native_cosim_containers import run_acceptance

    monkeypatch.delenv('AMSFORGE_REQUIRE_NATIVE_COSIM', raising=False)
    monkeypatch.delenv('AMSFORGE_NATIVE_COSIM_IMAGE', raising=False)
    with pytest.raises(pytest.skip.Exception, match='native co-simulation image is not configured'):
        run_acceptance('docker', '', tmp_path)


def test_required_gate_rejects_mutable_image_tag(monkeypatch, tmp_path):
    from tests.integration.native_cosim_containers import run_acceptance

    monkeypatch.setenv('AMSFORGE_REQUIRE_NATIVE_COSIM', '1')
    monkeypatch.setenv('AMSFORGE_NATIVE_COSIM_IMAGE', 'amsforge-native:latest')
    monkeypatch.setenv('AMSFORGE_NATIVE_COSIM_REVISION', 'a' * 40)
    monkeypatch.setenv('AMSFORGE_NATIVE_COSIM_ARTIFACTS', str(tmp_path))
    with pytest.raises(pytest.fail.Exception, match='pinned by sha256 digest'):
        run_acceptance('docker', 'amsforge-native:latest', tmp_path)


def test_required_podman_live_gate_attempts_actual_execution(monkeypatch, tmp_path):
    from tests.integration import test_container_native_cosim

    monkeypatch.setenv('AMSFORGE_REQUIRE_NATIVE_COSIM', '1')
    monkeypatch.setenv('AMSFORGE_NATIVE_COSIM_LAUNCHER', 'podman')
    monkeypatch.setenv('AMSFORGE_NATIVE_COSIM_IMAGE', 'sha256:' + 'a' * 64)
    monkeypatch.setattr(test_container_native_cosim, 'run_acceptance',
                        lambda *args: {})
    attempts = []

    def attempted(argv, **kwargs):
        attempts.append(argv)
        raise RuntimeError('actual Podman execution attempted')

    monkeypatch.setattr(test_container_native_cosim.subprocess, 'run', attempted)
    with pytest.raises(RuntimeError, match='actual Podman execution attempted'):
        test_container_native_cosim.test_installed_native_worker_executes_prepared_mixed_job(
            tmp_path, 0)
    assert attempts and attempts[0][0:2] == ['podman', 'run']
