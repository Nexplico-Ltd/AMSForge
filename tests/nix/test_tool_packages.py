# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Nix packages for the baseline ngspice and the FST helpers."""
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
NIX = shutil.which('nix') or str(Path.home() / '.nix-profile/bin/nix')
pytestmark = pytest.mark.skipif(not Path(NIX).exists() or not Path('/nix').is_mount(),
                                reason='nix with /nix mount is required')
LOCK = json.loads((ROOT / 'docker/toolchain.lock.json').read_text())


def _build(attr):
    result = subprocess.run([NIX, 'build', f'{ROOT}#{attr}', '--no-link', '--print-out-paths',
                             '--no-write-lock-file'], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    return Path(result.stdout.strip().splitlines()[-1]) / 'opt/amsforge/tools'


def test_baseline_ngspice_is_pinned_upstream_without_patches():
    prefix = _build('ngspice-baseline') / 'ngspice-baseline'
    banner = subprocess.run([prefix / 'bin/ngspice', '--version'], capture_output=True, text=True,
                            check=False).stdout
    assert 'ngspice-44' in banner
    assert (prefix / 'lib/libngspice.so').resolve(strict=True).is_file()
    assert not (prefix / 'lib/libngspice.so.storage.json').exists()


def test_fst_identity_matches_lock_and_installed_files():
    prefix = _build('libfst') / 'fst'
    identity = json.loads((prefix / 'share/fst-identity.json').read_text())
    assert identity['source'] == LOCK['libfst']
    assert identity['profile'] == 'single-thread-lz4-fixed-header-v1'
    for name, digest in identity['files'].items():
        assert hashlib.sha256((prefix / name).read_bytes()).hexdigest() == digest
    for helper in ('writer.c', 'reader.c'):
        expected = hashlib.sha256((ROOT / 'native/fst' / helper).read_bytes()).hexdigest()
        assert identity['helper_sources'][helper] == expected
    assert (prefix / 'bin/amsforge-fst-writer').is_file()
