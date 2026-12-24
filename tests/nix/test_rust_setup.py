# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Rust runtime and cosim worker built and installed for the nix shell."""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
NIX_RUN = ROOT / 'scripts/nix-run'
SETUP = ROOT / 'scripts/nix-setup-rust'
NIX = shutil.which('nix') or str(Path.home() / '.nix-profile/bin/nix')
RUSTUP = shutil.which('rustup') or str(Path.home() / '.cargo/bin/rustup')


def _have_pinned_rust():
    if not Path(RUSTUP).exists():
        return False
    listed = subprocess.run([RUSTUP, 'toolchain', 'list'], capture_output=True, text=True, check=False)
    return '1.75.0' in listed.stdout


pytestmark = pytest.mark.skipif(not Path(NIX).exists() or not Path('/nix').is_mount() or not _have_pinned_rust(),
                                reason='nix with /nix mount and rustup toolchain 1.75.0 are required')


def _run(*command, env=None):
    return subprocess.run([str(NIX_RUN), *command], cwd=ROOT, capture_output=True, text=True,
                          env={**os.environ, **(env or {})}, check=False)


@pytest.fixture(scope='module')
def state(tmp_path_factory):
    path = tmp_path_factory.mktemp('nix-state') / 'state'
    result = subprocess.run([str(NIX_RUN), str(SETUP)], cwd=ROOT, capture_output=True, text=True,
                            env={**os.environ, 'AMSFORGE_NIX_STATE': str(path)}, check=False)
    assert result.returncode == 0, result.stderr[-2000:]
    return path


def test_runtime_imports_in_nix_shell(state):
    result = _run('python', '-c', 'import amsforge_rust_runtime', env={'AMSFORGE_NIX_STATE': str(state)})
    assert result.returncode == 0, result.stderr


def test_worker_identity_matches_pinned_compiler(state):
    result = _run('sh', '-c', '"$AMSFORGE_NATIVE_COSIM_WORKER" --identity',
                  env={'AMSFORGE_NIX_STATE': str(state)})
    assert result.returncode == 0, result.stderr
    identity = json.loads(result.stdout)
    assert identity['compiler_pin_matches'] is True
    assert identity['rustc'].startswith('rustc 1.75.0')


def test_default_simulate_uses_rust_runtime(state, tmp_path):
    (tmp_path / 'model.vams').write_text('module top; integer x=0; initial x=1; endmodule')
    (tmp_path / 'project.json').write_text(json.dumps(dict(schema_version='1.0', top='top', sources=['model.vams'])))
    result = _run('python', '-m', 'amsforge', 'simulate', '--project', str(tmp_path / 'project.json'),
                  '--output-dir', str(tmp_path / 'run'), env={'AMSFORGE_NIX_STATE': str(state)})
    assert result.returncode == 0, result.stderr


def test_nix_run_without_state_prints_hint(tmp_path):
    result = _run('true', env={'AMSFORGE_NIX_STATE': str(tmp_path / 'absent')})
    assert result.returncode == 0
    assert 'nix-setup-rust' in result.stderr
