# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Qualify the actual release wheel and sdist in separate clean environments."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tarfile
import venv

from scripts.release.package_check import inspect_distributions
from scripts.release.package_smoke import smoke_installed


def qualify_distributions(wheel: Path, sdist: Path, workspace: Path, wheelhouse: Path, *, version: str) -> dict:
    wheel, sdist, workspace, wheelhouse = [Path(path).resolve() for path in (wheel, sdist, workspace, wheelhouse)]
    inspect_distributions(wheel, sdist, version=version)
    workspace.mkdir(parents=True, exist_ok=True)
    extracted = workspace / 'source'
    extracted.mkdir()
    with tarfile.open(sdist, 'r:gz') as archive:
        archive.extractall(extracted, filter='data')
    source = extracted / f'amsforge-{version}'
    env = os.environ.copy()
    env.pop('PYTHONPATH', None)
    env.pop('PYTHONHOME', None)

    def command(argv, cwd=workspace):
        result = subprocess.run([str(item) for item in argv], cwd=cwd, env=env,
                                capture_output=True, text=True, timeout=300)
        if result.returncode:
            raise RuntimeError(f'command failed ({result.returncode}): {argv}\n{result.stderr}')

    results = {}
    for kind in ('wheel', 'sdist'):
        environment = workspace / f'{kind}-venv'
        venv.EnvBuilder(with_pip=True, system_site_packages=False, symlinks=True).create(environment)
        python = environment / 'bin/python'
        command([python, '-m', 'pip', 'install', '--no-index', '--find-links', wheelhouse,
                 '-r', source / 'requirements.lock'])
        target = wheel
        if kind == 'sdist':
            rebuilt = workspace / 'rebuilt'
            rebuilt.mkdir()
            command([python, '-I', '-c', 'from setuptools.build_meta import build_wheel; import sys; build_wheel(sys.argv[1])', rebuilt], cwd=source)
            targets = list(rebuilt.glob('*.whl'))
            if len(targets) != 1:
                raise RuntimeError('sdist rebuild did not produce exactly one wheel')
            target = targets[0]
        command([python, '-m', 'pip', 'install', '--no-index', '--no-deps', '--no-build-isolation', target])
        results[kind] = smoke_installed(python, workspace / f'{kind}-outside', version=version)
    return {**results, 'system_site_packages': False,
            'wheel_sha256': hashlib.sha256(wheel.read_bytes()).hexdigest(),
            'sdist_sha256': hashlib.sha256(sdist.read_bytes()).hexdigest()}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('wheel', 'sdist', 'workspace', 'wheelhouse', 'report'):
        parser.add_argument(f'--{name}', type=Path, required=True)
    parser.add_argument('--version', required=True)
    args = parser.parse_args()
    try:
        report = qualify_distributions(args.wheel, args.sdist, args.workspace, args.wheelhouse, version=args.version)
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        parser.exit(1, f'error: {exc}\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
