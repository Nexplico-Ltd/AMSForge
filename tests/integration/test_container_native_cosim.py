# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Mandatory Python-free native worker image acceptance."""

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

import pytest

from tests.integration.native_cosim_containers import (
    run_acceptance,
    verify_saved_execution_evidence,
)


_TOOLCHAIN_IMAGES = {
    'docker': 'localhost/amsforge-rust-ci:docker-1ba9114922e4',
    'podman': 'localhost/amsforge-rust-ci:podman-1ba9114922e4',
}


def test_installed_native_worker_identity_and_python_free_runtime(tmp_path):
    launcher = os.environ.get('AMSFORGE_NATIVE_COSIM_LAUNCHER', 'docker')
    image = os.environ.get('AMSFORGE_NATIVE_COSIM_IMAGE', '')
    record = run_acceptance(launcher, image, Path(os.environ.get('AMSFORGE_NATIVE_COSIM_ARTIFACTS', tmp_path)))
    assert record['worker_identity']['implementation'] == 'native-worker'
    assert record['schema_version'] == '1.0'
    assert record['worker_identity_sha256']
    assert record['package_binary_sha256'] == record['package_manifest']['files']['amsforge-cosim-worker']['sha256']
    assert record['installed_identity_matches_package']
    assert record['image_revision_matches_expected']
    assert record['runtime_user'] == '1000:1000'


@pytest.mark.parametrize('probes', [0, 16])
def test_installed_native_worker_executes_prepared_mixed_job(tmp_path, probes):
    launcher = os.environ.get('AMSFORGE_NATIVE_COSIM_LAUNCHER', 'docker')
    image = os.environ.get('AMSFORGE_NATIVE_COSIM_IMAGE', '')
    artifacts = Path(os.environ.get('AMSFORGE_NATIVE_COSIM_ARTIFACTS', tmp_path))
    run_acceptance(launcher, image, artifacts)

    workspace = Path(__file__).resolve().parents[2]
    user_namespace = ['--userns=keep-id'] if launcher == 'podman' else []
    execution = tmp_path / 'execution'
    execution.mkdir(mode=0o777)
    execution.chmod(0o777)
    prepare = """
from dataclasses import replace
from pathlib import Path
from tests.backend.test_prepared_mixed_execution import job_fixture
from amsforge.prepared_mixed.prepare import prepare_mixed, write_prepared_bundle
root = Path('/evidence/input')
root.mkdir()
job = replace(job_fixture(root, probes=PROBES), until_tick=4)
job = replace(job, deck_bytes=job.deck_bytes.replace(
    b'N1 out', b'Rbias out 0 1000\\nN1 out'))
descriptor = write_prepared_bundle(Path('/evidence/prepared'), prepare_mixed(job), nonce=job.nonce)
import os
from amsforge.prepared_mixed.python_worker import run_prepared_python
read_fd, write_fd = os.pipe()
try:
    status = run_prepared_python(descriptor, Path('/evidence/reference'),
        Path('/evidence/reference-terminal.json'), read_fd, event_engine='python')
    if status != 0:
        raise RuntimeError(f'Python reference returned {status}')
finally:
    os.close(read_fd)
    os.close(write_fd)
"""
    toolchain = subprocess.run([
        launcher, 'run', '--rm', '--network', 'none', '--read-only',
        *user_namespace,
        '--tmpfs', '/tmp:rw,exec,size=256m', '--user', '1000:1000',
        '--mount', f'type=bind,src={workspace},dst=/workspace,readonly',
        '--mount', f'type=bind,src={execution},dst=/evidence',
        '--workdir', '/workspace', '--env', 'PYTHONPATH=/workspace/src:/workspace',
        '--entrypoint', '/opt/amsforge/venv/bin/python',
        _TOOLCHAIN_IMAGES[launcher], '-c', prepare.replace('PROBES', str(probes)),
    ], capture_output=True, text=True, timeout=60)
    assert toolchain.returncode == 0, toolchain.stdout + toolchain.stderr
    (execution / 'output').mkdir()

    # Keep the FIFO writer alive for the worker's full execution. The worker
    # rejects missing and disconnected supervisor descriptors.
    script = """
set -eu
mkfifo /tmp/supervisor
(sleep 60 > /tmp/supervisor) &
exec 3</tmp/supervisor
/opt/amsforge/bin/amsforge-cosim-worker run \
    --bundle /evidence/prepared/prepared.json \
    --result /evidence/output/result \
    --record /evidence/output/terminal.json --supervisor-fd 3 &
worker=$!
while kill -0 "$worker" 2>/dev/null; do
    if [ -r "/proc/$worker/maps" ]; then
        cat "/proc/$worker/maps" >> /evidence/output/worker-maps.txt
    fi
    ps -eo comm >> /evidence/output/process-names.txt
    sleep 0.01
done
wait "$worker"
"""
    native = subprocess.run([
        launcher, 'run', '--rm', '--network', 'none', '--read-only',
        *user_namespace,
        '--tmpfs', '/tmp:rw,exec,size=128m',
        '--mount', f'type=bind,src={execution},dst=/evidence',
        '--entrypoint', '/bin/sh', image, '-ec', script,
    ], capture_output=True, text=True, timeout=90)
    assert native.returncode == 0, native.stdout + native.stderr
    mappings = (execution / 'output/worker-maps.txt').read_text()
    process_names = (execution / 'output/process-names.txt').read_text()
    assert 'libngspice.so' in mappings, 'live ngspice mapping was not observed'
    assert '/amsforge-cosim-worker' in mappings, 'live native worker mapping was not observed'
    assert not re.search(r'libpython[0-9.]', mappings, re.IGNORECASE)
    assert re.search(r'^openvaf$', process_names, re.MULTILINE), (
        'compiler subprocess was not observed')
    assert not re.search(r'^python(?:[0-9.]*)$', process_names, re.MULTILINE | re.IGNORECASE)
    assert mappings.strip() and process_names.strip()
    result = execution / 'output/result'
    terminal = json.loads((execution / 'output/terminal.json').read_bytes())
    manifest = json.loads((result / 'manifest.json').read_bytes())
    assert terminal['status'] == 'success'
    assert manifest['cosim_backend']['kind'] == 'rust-native'
    assert manifest['event_engine']['implementation'] == 'native-worker'
    assert (result / 'events.ndjson').read_bytes()
    assert (result / 'sampled-voltages.ndjson').read_bytes()
    reference = execution / 'reference'
    for name in ('model.ir.json', 'state.json', 'events.ndjson',
                 'assignments.ndjson', 'synchronization.ndjson',
                 'sampled-voltages.ndjson', 'voltages.ndjson'):
        assert (result / name).read_bytes() == (reference / name).read_bytes(), name
    if probes:
        assert (result / 'probe-observations.ndjson.gz').read_bytes() == (
            reference / 'probe-observations.ndjson.gz').read_bytes()
    evidence = {
        'schema_version': '1.0',
        'launcher': launcher,
        'image': image,
        'probes': probes,
        'worker_maps_sha256': hashlib.sha256(mappings.encode()).hexdigest(),
        'process_names_sha256': hashlib.sha256(process_names.encode()).hexdigest(),
        'native_manifest_sha256': hashlib.sha256((result / 'manifest.json').read_bytes()).hexdigest(),
        'python_reference_manifest_sha256': hashlib.sha256(
            (reference / 'manifest.json').read_bytes()).hexdigest(),
        'live_ngspice_mapping_observed': True,
        'live_openvaf_process_observed': True,
        'python_runtime_observed': False,
        'scientific_artifacts_equal': True,
    }
    evidence_dir = artifacts / f'native-execution-{launcher}-probes-{probes}'
    evidence_dir.mkdir(exist_ok=True)
    shutil.copyfile(execution / 'output/worker-maps.txt', evidence_dir / 'worker-maps.txt')
    shutil.copyfile(execution / 'output/process-names.txt', evidence_dir / 'process-names.txt')
    shutil.copyfile(result / 'manifest.json', evidence_dir / 'native-manifest.json')
    shutil.copyfile(reference / 'manifest.json', evidence_dir / 'python-reference-manifest.json')
    destination = artifacts / f'native-execution-{launcher}-probes-{probes}.json'
    destination.write_text(json.dumps(evidence, sort_keys=True, indent=2) + '\n')
    assert verify_saved_execution_evidence(artifacts, launcher, probes) == evidence


def test_installed_native_worker_replays_real_source_cross(tmp_path, monkeypatch):
    """Run the checked-in physical cross fixture in the Python-free image."""
    launcher = os.environ.get('AMSFORGE_NATIVE_COSIM_LAUNCHER', 'docker')
    image = os.environ.get('AMSFORGE_NATIVE_COSIM_IMAGE', '')
    artifacts = tmp_path / f'source-cross-install-{launcher}'
    artifacts.mkdir()
    monkeypatch.setenv('AMSFORGE_NATIVE_COSIM_ARTIFACTS', str(artifacts))
    run_acceptance(launcher, image, artifacts)
    workspace = Path(__file__).resolve().parents[2]
    user_namespace = ['--userns=keep-id'] if launcher == 'podman' else []
    execution = tmp_path / 'source-cross-execution'
    execution.mkdir(mode=0o777)
    execution.chmod(0o777)
    preparation = """
from pathlib import Path
from tests.cross_helpers import cross_project
from amsforge.project import load_project
from amsforge.project_job_protocol import capture_job
from amsforge.prepared_mixed.prepare import prepare_mixed, write_prepared_bundle
root = Path('/evidence/input')
root.mkdir()
project, config, deck = cross_project(root)
job = capture_job(load_project(project), config.read_bytes(), deck.read_bytes(),
    None, None, 2000, root / 'public', 'installed-source-cross',
    config_path=config, deck_path=deck)
write_prepared_bundle(Path('/evidence/prepared'), prepare_mixed(job), nonce=job.nonce)
"""
    prepared = subprocess.run([
        launcher, 'run', '--rm', '--network', 'none', '--read-only',
        *user_namespace, '--tmpfs', '/tmp:rw,exec,size=256m',
        '--user', '1000:1000',
        '--mount', f'type=bind,src={workspace},dst=/workspace,readonly',
        '--mount', f'type=bind,src={execution},dst=/evidence',
        '--workdir', '/workspace', '--env', 'PYTHONPATH=/workspace/src:/workspace',
        '--entrypoint', '/opt/amsforge/venv/bin/python',
        _TOOLCHAIN_IMAGES[launcher], '-c', preparation,
    ], capture_output=True, text=True, timeout=90)
    assert prepared.returncode == 0, prepared.stdout + prepared.stderr
    (execution / 'output').mkdir()
    native_script = """
set -eu
mkfifo /tmp/supervisor
(sleep 120 > /tmp/supervisor) &
exec 3</tmp/supervisor
/opt/amsforge/bin/amsforge-cosim-worker run \
    --bundle /evidence/prepared/prepared.json \
    --result /evidence/output/result \
    --record /evidence/output/terminal.json --supervisor-fd 3 &
worker=$!
while kill -0 "$worker" 2>/dev/null; do
    if [ -r "/proc/$worker/maps" ]; then
        cat "/proc/$worker/maps" >> /evidence/output/worker-maps.txt
    fi
    ps -eo comm >> /evidence/output/process-names.txt
    sleep 0.01
done
wait "$worker"
"""
    native = subprocess.run([
        launcher, 'run', '--rm', '--network', 'none', '--read-only',
        *user_namespace, '--tmpfs', '/tmp:rw,exec,size=128m',
        '--mount', f'type=bind,src={execution},dst=/evidence',
        '--entrypoint', '/bin/sh', image, '-ec', native_script,
    ], capture_output=True, text=True, timeout=180)
    assert native.returncode == 0, native.stdout + native.stderr
    terminal = json.loads((execution / 'output/terminal.json').read_bytes())
    assert terminal['status'] == 'success'
    result = execution / 'output/result'
    verification = subprocess.run([
        launcher, 'run', '--rm', '--network', 'none', '--read-only',
        *user_namespace, '--tmpfs', '/tmp:rw,exec,size=128m',
        '--user', '1000:1000',
        '--mount', f'type=bind,src={workspace},dst=/workspace,readonly',
        '--mount', f'type=bind,src={execution},dst=/evidence,readonly',
        '--workdir', '/workspace', '--env', 'PYTHONPATH=/workspace/src:/workspace',
        '--entrypoint', '/opt/amsforge/venv/bin/python',
        _TOOLCHAIN_IMAGES[launcher], '-c',
        'import json; from amsforge.verification.source_cross import '
        'validate_saved_source_cross; print(json.dumps('
        "validate_saved_source_cross('/evidence/output/result')))",
    ], capture_output=True, text=True, timeout=90)
    assert verification.returncode == 0, verification.stdout + verification.stderr
    saved = json.loads(verification.stdout)
    assert saved['status'] == 'verified'
    assert saved['notifications'] > 0
    maps = (execution / 'output/worker-maps.txt').read_text()
    processes = (execution / 'output/process-names.txt').read_text()
    assert 'libngspice.so' in maps
    assert '/amsforge-cosim-worker' in maps
    assert not re.search(r'libpython[0-9.]', maps, re.IGNORECASE)
    assert re.search(r'^openvaf$', processes, re.MULTILINE)
    assert not re.search(r'^python(?:[0-9.]*)$', processes, re.MULTILINE | re.IGNORECASE)
