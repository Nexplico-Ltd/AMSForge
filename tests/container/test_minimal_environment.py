# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Bind current environment claims to built evidence; preserve historical identities."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest
import yaml
from tests.container.test_toolchain_lock import native_tree, valid_lock, validator

input_digest = validator().input_digest
make_record = validator().make_record

ROOT = Path(__file__).parents[2]
REFERENCE_IMAGE = 'docker.io/hpretl/iic-osic-tools:2025.01'
REFERENCE_DIGEST = 'sha256:cae99f40aa3c60354db4898950301dbc2b6f88aad439eaedb141c3ca67886d50'


def environment(overrides):
    result = subprocess.run(['sh', str(ROOT / 'docker/amsforge-env.sh')], cwd=ROOT,
                            env={**os.environ, **overrides}, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    return yaml.safe_load(result.stdout)


@pytest.mark.parametrize('spoof', [False, True])
def test_current_manifest_rejects_spoofed_toolchain_identity(tmp_path, spoof):
    home = native_tree(tmp_path)
    source = home / 'source'
    (source / 'docker/toolchain').mkdir(parents=True)
    (source / 'docker/ngspice').mkdir()
    lock = valid_lock()
    lock_path = source / 'docker/toolchain.lock.json'
    lock_path.write_text(json.dumps(lock))
    shutil.copy(ROOT / 'docker/toolchain.py', home / 'toolchain.py')
    shutil.copy(ROOT / 'docker/toolchain.py', source / 'docker/toolchain.py')
    (source / 'docker/toolchain/Dockerfile').write_text('fixture build')
    (source / 'docker/ngspice/source.json').write_text('{}')
    (home / 'toolchain/input-sha256.txt').write_text(input_digest(source) + '\n')
    record = home / 'toolchain-record.json'
    record.write_text(json.dumps(make_record(home, lock_path)))
    manifest = environment({'AMSFORGE_HOME': str(home), 'AMSFORGE_BASE_IMAGE': lock['base_image'],
                            'AMSFORGE_BASE_IMAGE_DIGEST': 'sha256:' + ('0' if spoof else 'a') * 64})
    if spoof:
        assert manifest['image_digest'].startswith('unresolved:')
        assert manifest['validation_status'] == 'incomplete'
    else:
        assert manifest.get('toolchain_record_sha256') == hashlib.sha256(record.read_bytes()).hexdigest()
        assert manifest['toolchain_lock_sha256'] == hashlib.sha256(lock_path.read_bytes()).hexdigest()
        assert manifest['image_digest'] == 'sha256:' + 'a' * 64


def test_current_manifest_rejects_missing_built_record(tmp_path):
    manifest = environment({'AMSFORGE_HOME': str(tmp_path),
                            'AMSFORGE_BASE_IMAGE': 'docker.io/library/ubuntu:noble-20241015',
                            'AMSFORGE_BASE_IMAGE_DIGEST': 'sha256:' + 'a' * 64})
    assert manifest.get('toolchain_record_sha256', '').startswith('unavailable:')
    assert manifest['validation_status'] == 'incomplete'


def test_historical_manifest_retains_reference_identity():
    manifest = environment({'AMSFORGE_BASE_IMAGE': REFERENCE_IMAGE,
                            'AMSFORGE_BASE_IMAGE_DIGEST': REFERENCE_DIGEST})
    assert manifest['base_image'] == REFERENCE_IMAGE
    assert manifest['image_digest'] == REFERENCE_DIGEST
    assert not manifest.get('toolchain_record_sha256', '').startswith('unavailable:')
