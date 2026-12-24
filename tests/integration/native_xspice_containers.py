# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Explicit, locked runtime selection for the opt-in M5.1 physical gates."""
import os
from pathlib import Path
import shutil
import subprocess

import pytest

from tests.integration.container_execution import run_container

ROOT = Path(__file__).parents[2]
LIBRARY = '/opt/amsforge/tools/ngspice-storage/lib/libngspice.so'


def selected_image(launcher):
    required = os.environ.get('AMSFORGE_REQUIRE_NATIVE_XSPICE') == '1'
    image = os.environ.get(f'AMSFORGE_NATIVE_XSPICE_{launcher.upper()}_IMAGE') or os.environ.get('AMSFORGE_NATIVE_XSPICE_IMAGE')
    if not image:
        if required:
            pytest.fail('required native XSPICE image selection is missing')
        pytest.skip('native XSPICE experiment requires explicit pinned image selection')
    if shutil.which(launcher) is None:
        if required: pytest.fail(f'required {launcher} unavailable')
        pytest.skip(f'{launcher} unavailable')
    try:
        info = subprocess.run([launcher, 'info'], capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        info = None
    if info is None or info.returncode:
        if required: pytest.fail(f'required {launcher} engine unavailable')
        pytest.skip(f'{launcher} engine unavailable')
    return image


def invocation(launcher, image, artifacts, arguments):
    user = []
    if launcher == 'podman':
        info = subprocess.run(['podman', 'info', '--format', '{{.Host.Security.Rootless}}'],
                              capture_output=True, text=True, timeout=30)
        assert info.returncode == 0, info.stderr
        user = ['--user', '0:0' if info.stdout.strip() == 'true' else f'{os.getuid()}:{os.getgid()}']
    command = [launcher, 'run', '--rm', '--read-only', '--tmpfs', '/tmp:rw,nosuid,size=128m',
        *user,
        '--volume', f'{ROOT}:/workspace:ro', '--volume', f'{artifacts}:/artifacts',
        '--workdir', '/workspace', '--env', 'PYTHONPATH=/workspace/src:/workspace',
        '--env', 'OMP_NUM_THREADS=1', '--entrypoint', '/opt/amsforge/venv/bin/python', image, *arguments]
    return run_container(command, timeout=300)


def image_id(launcher, image):
    result = subprocess.run([launcher, 'image', 'inspect', '--format', '{{.Id}}', image],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()
