# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Nix-native /opt/amsforge-style root with a toolchain record (ADR-037)."""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
NIX_RUN = ROOT / 'scripts/nix-run'
NIX = shutil.which('nix') or str(Path.home() / '.nix-profile/bin/nix')
pytestmark = pytest.mark.skipif(not Path(NIX).exists() or not Path('/nix').is_mount(),
                                reason='nix with /nix mount is required')
PASSIVE = ('library', 'layout', 'build', 'header', 'models', 'patch-storage', 'patch-discontinuity',
           'patch-crossing', 'patch-source-cross', 'composition-inputs', 'unchanged-identity')


@pytest.fixture(scope='module')
def root():
    result = subprocess.run([NIX, 'build', f'{ROOT}#amsforge-root', '--no-link', '--print-out-paths',
                             '--no-write-lock-file'], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr[-3000:]
    return Path(result.stdout.strip().splitlines()[-1]) / 'opt/amsforge'


def _run(*command):
    return subprocess.run([str(NIX_RUN), *command], cwd=ROOT, capture_output=True, text=True, check=False)


def test_record_files_are_real_files_inside_the_root(root):
    record = json.loads((root / 'toolchain-record.json').read_text())
    assert record['schema_version'] == 1
    assert 'tools/openvaf/bin/openvaf' in record['files']
    assert 'toolchain/input-sha256.txt' in record['files']
    for relative in record['files']:
        assert (root / relative).resolve().is_relative_to(root.resolve())


def test_existing_verifier_accepts_the_record(root):
    result = _run('python', 'docker/toolchain.py', 'verify-environment', '--root', str(root),
                  '--lock', str(ROOT / 'docker/toolchain.lock.json'), '--record', str(root / 'toolchain-record.json'))
    assert result.returncode == 0, result.stderr


def test_ngspice_inspection_passes_all_required_checks(root, tmp_path):
    out = tmp_path / 'inspection'
    result = _run('python', '-m', 'amsforge', 'backend', 'inspect', 'ngspice', '--library',
                  str(root / 'tools/ngspice-storage/lib/libngspice.so'), '--output-dir', str(out))
    report = json.loads((out / 'report.json').read_text())
    assert report['status'] == 'pass', result.stdout
    statuses = {check['id']: check['status'] for check in report['checks']}
    assert {name: statuses.get(name) for name in PASSIVE} == {name: 'pass' for name in PASSIVE}, result.stdout
