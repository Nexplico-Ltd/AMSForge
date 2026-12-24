# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Reuse verified native images and refuse invalid cached build inputs."""
import json
import os
from pathlib import Path
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize('cached,verification_exit,expected_exit,native_builds', [
    (True, 0, 0, 0),
    (False, 0, 0, 1),
    (True, 7, 7, 0),
])
def test_profile_reuses_only_verified_toolchain(tmp_path, cached, verification_exit,
                                               expected_exit, native_builds):
    executable = tmp_path / 'docker'
    executable.write_text('''#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
with open(os.environ['TEST_LAUNCHER_CALLS'], 'a') as log:
    log.write(json.dumps(args) + '\\n')
if args[0] == 'info':
    print(os.environ['TEST_STORAGE_PATH'])
elif args[:2] == ['image', 'inspect']:
    if '--format' not in args:
        sys.exit(0 if os.environ['TEST_CACHED_TOOLCHAIN'] == '1' else 1)
    print('123' if '{{.Size}}' in args else 'sha256:' + 'a' * 64)
elif args[0] == 'run':
    sys.exit(int(os.environ['TEST_VERIFICATION_EXIT']))
''')
    executable.chmod(0o755)
    calls_path = tmp_path / 'calls.jsonl'
    result = subprocess.run(['sh', str(ROOT / 'docker/build-profile.sh'), 'docker',
        'docker/Dockerfile.ci', 'localhost/profile:test', str(ROOT), 'test-revision'],
        cwd=ROOT, capture_output=True, text=True, env={**os.environ,
            'PATH': str(tmp_path) + os.pathsep + os.environ['PATH'],
            'AMSFORGE_BUILD_EVIDENCE_DIR': str(tmp_path / 'evidence'),
            'TEST_LAUNCHER_CALLS': str(calls_path), 'TEST_STORAGE_PATH': str(tmp_path),
            'TEST_CACHED_TOOLCHAIN': '1' if cached else '0',
            'TEST_VERIFICATION_EXIT': str(verification_exit)})
    assert result.returncode == expected_exit, result.stdout + result.stderr
    calls = [json.loads(line) for line in calls_path.read_text().splitlines()]
    builds = [call for call in calls if call[0] == 'build']
    assert sum(call[call.index('--file') + 1].endswith('/toolchain/Dockerfile')
               for call in builds) == native_builds
    profiles = [call for call in builds if call[call.index('--file') + 1].endswith('/Dockerfile.ci')]
    assert len(profiles) == int(expected_exit == 0)
    if cached:
        verification = next(call for call in calls if call[0] == 'run')
        assert verification[verification.index('--network') + 1] == 'none'
        assert str(ROOT / 'docker/toolchain.lock.json') + ':/tmp/amsforge-current-lock.json:ro' in verification
        if profiles:
            assert calls.index(verification) < calls.index(profiles[0])
