# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""scripts/nix-run: run commands inside the AMSForge nix development shell."""
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
NIX_RUN = ROOT / 'scripts/nix-run'
NIX = shutil.which('nix') or str(Path.home() / '.nix-profile/bin/nix')
pytestmark = pytest.mark.skipif(not Path(NIX).exists() or not Path('/nix').is_mount(),
                                reason='nix with /nix mount is required')


def _run(*command, env=None):
    return subprocess.run([str(NIX_RUN), *command], cwd=ROOT, capture_output=True, text=True,
                          env={**os.environ, **(env or {})}, check=False)


def test_nix_run_exports_tools_root():
    result = _run('printenv', 'AMSFORGE_TOOLS')
    assert result.returncode == 0, result.stderr
    library = Path(result.stdout.strip()) / 'ngspice-storage/lib/libngspice.so'
    assert library.resolve(strict=True).is_file()


def test_nix_run_provides_python_312_and_cargo():
    result = _run('sh', '-c', 'python --version && cargo --version && python -c "import lark, yaml, pytest"')
    assert result.returncode == 0, result.stderr
    assert 'Python 3.12' in result.stdout


def test_nix_run_fails_without_nix_mount():
    result = _run('true', env={'AMSFORGE_NIX_ROOT': '/nonexistent'})
    assert result.returncode == 2
    assert 'not mounted' in result.stderr


def test_nix_run_mirrors_container_environment_variables():
    result = _run('sh', '-c', 'printenv AMSFORGE_NGSPICE_SHARED_LIBRARY AMSFORGE_NGSPICE_BASELINE_LIBRARY '
                  'OMP_NUM_THREADS; command -v amsforge-fst-writer ngspice openvaf')
    assert result.returncode == 0, result.stderr
    shared, baseline, threads, writer, ngspice, openvaf = result.stdout.split()
    assert Path(shared).resolve(strict=True).name.startswith('libngspice.so')
    assert Path(baseline).resolve(strict=True).name.startswith('libngspice.so')
    assert shared != baseline
    assert threads == '1'
    assert 'amsforge-tools' in writer and 'amsforge-tools' in ngspice and 'amsforge-tools' in openvaf


def test_nix_run_exports_runtime_provenance():
    result = _run('sh', '-c', 'printenv AMSFORGE_RUNTIME_PROFILE AMSFORGE_BASE_IMAGE '
                  'AMSFORGE_BASE_IMAGE_DIGEST AMSFORGE_REVISION')
    assert result.returncode == 0, result.stderr
    profile, base, digest, revision = result.stdout.split('\n')[:4]
    assert profile == 'amsforge-nix'
    assert base.startswith('nix:')
    assert re.fullmatch(r'[0-9a-f]{40}', revision)
    record = subprocess.run([str(NIX_RUN), 'sh', '-c', 'sha256sum "$AMSFORGE_ROOT/toolchain-record.json"'],
                            cwd=ROOT, capture_output=True, text=True, check=False)
    assert record.returncode == 0, record.stderr
    assert digest == 'sha256:' + record.stdout.split()[0]
