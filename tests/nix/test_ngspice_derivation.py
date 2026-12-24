# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Nix derivation for the pinned, patched ngspice 44.2 shared library."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from amsforge.backends.ngspice.storage import verify_storage_capability

ROOT = Path(__file__).resolve().parents[2]
NIX = shutil.which('nix') or str(Path.home() / '.nix-profile/bin/nix')
pytestmark = pytest.mark.skipif(not Path(NIX).exists() or not Path('/nix').is_mount(),
                                reason='nix with /nix mount is required')
PREFIX = Path('opt/amsforge/tools/ngspice-storage')


def _build(attr, *extra, flake=ROOT):
    return subprocess.run([NIX, 'build', f'{flake}#{attr}', '--no-link', '--print-out-paths',
                           '--no-write-lock-file', *extra],
                          capture_output=True, text=True, check=False)


def test_nix_library_passes_storage_verification():
    result = _build('ngspice-amsforge')
    assert result.returncode == 0, result.stderr
    library = Path(result.stdout.strip().splitlines()[-1]) / PREFIX / 'lib/libngspice.so'
    evidence = verify_storage_capability(library)
    assert evidence['capability'] == 'circuit-scoped-save-none-v2'


def test_tampered_patch_digest_fails_build(tmp_path):
    flake = tmp_path / 'flake'
    shutil.copytree(ROOT / 'docker/ngspice', flake / 'docker/ngspice')
    shutil.copytree(ROOT / 'nix', flake / 'nix')
    shutil.copy(ROOT / 'flake.nix', flake / 'flake.nix')
    shutil.copy(ROOT / 'flake.lock', flake / 'flake.lock')
    patch = flake / 'docker/ngspice/source-cross.patch'
    patch.write_bytes(patch.read_bytes() + b'\n')
    result = _build('ngspice-amsforge', flake=flake)
    assert result.returncode != 0
    assert 'digest' in result.stderr
