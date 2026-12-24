# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Verified crossing registration and strict offline capability identity."""
import ctypes
import hashlib
import importlib
import json
from pathlib import Path

import pytest

from amsforge.backends.ngspice.shared import NgspiceLibraryError
from tests.backend.test_ngspice_shared import FakeFunction, FakeLibrary, _load


def test_crossing_registration_abi(monkeypatch):
    fake = FakeLibrary()
    calls = []
    fake.ngSpice_ClearCrossings = FakeFunction(lambda: calls.append('clear') or True)
    fake.ngSpice_AddCrossing = FakeFunction(lambda *args: calls.append(args) or True)
    wrapper, _ = _load(monkeypatch, fake)
    try:
        wrapper.configure_crossings((('clk', .9, 1, 1e-16),))
        assert calls == ['clear', (b'clk', .9, 1, 1e-16)]
        assert fake.ngSpice_AddCrossing.argtypes == [ctypes.c_char_p, ctypes.c_double, ctypes.c_int, ctypes.c_double]
        assert fake.ngSpice_AddCrossing.restype is ctypes.c_bool
    finally:
        wrapper.close()


@pytest.mark.parametrize('record', [('', .9, 1, 1e-16), ('clk', float('nan'), 1, 1e-16),
    ('clk', .9, 0, 1e-16), ('clk', .9, True, 1e-16), ('clk', .9, 1, 0.),
    ('clk', .9, 1, float('inf')), ('clk\x00other', .9, 1, 1e-16)])
def test_invalid_batch_does_not_clear_existing_native_monitors(monkeypatch, record):
    fake = FakeLibrary()
    calls = []
    fake.ngSpice_ClearCrossings = FakeFunction(lambda: calls.append('clear') or True)
    fake.ngSpice_AddCrossing = FakeFunction(lambda *args: calls.append(args) or True)
    wrapper, _ = _load(monkeypatch, fake)
    try:
        with pytest.raises(NgspiceLibraryError):
            wrapper.configure_crossings((('valid', .9, 1, 1e-16), record))
        assert calls == []
    finally:
        wrapper.close()


@pytest.mark.parametrize('condition', ['missing', 'running', 'closed', 'clear_failure', 'add_failure'])
def test_crossing_registration_requires_available_paused_native_success(monkeypatch, condition):
    fake = FakeLibrary()
    if condition != 'missing':
        fake.ngSpice_ClearCrossings = FakeFunction(lambda: condition != 'clear_failure')
        fake.ngSpice_AddCrossing = FakeFunction(lambda *args: condition != 'add_failure')
    wrapper, _ = _load(monkeypatch, fake)
    if condition == 'running':
        fake.running = True
    if condition == 'closed':
        wrapper.close()
    try:
        with pytest.raises(NgspiceLibraryError, match='crossing|paused'):
            wrapper.configure_crossings((('clk', .9, -1, 1e-16),))
    finally:
        fake.running = False
        wrapper.close()


def identity(tmp_path):
    lock = json.loads((Path(__file__).parents[2]/'docker/ngspice/source.json').read_text())
    binary = tmp_path/'lib.so'
    binary.write_bytes(b'crossing-capable binary')
    block = dict(schema_version=1, capability='accepted-crossing-refinement-v1',
        upstream_revision=lock['upstream_revision'], source_archive_sha256=lock['source_archive_sha256'],
        storage_patch_sha256=lock['patch_sha256'], discontinuity_patch_sha256=lock['discontinuity_patch_sha256'],
        crossing_patch_sha256=lock['crossing_patch_sha256'], configure_args=lock['configure_args'],
        library_sha256=hashlib.sha256(binary.read_bytes()).hexdigest())
    sidecar = Path(str(binary)+'.crossing.json')
    sidecar.write_text(json.dumps(block))
    return binary, sidecar, block


def test_crossing_capability_binds_binary_and_all_patches_offline(tmp_path):
    verifier = importlib.import_module('amsforge.backends.ngspice.crossing')
    binary, sidecar, block = identity(tmp_path)
    evidence = verifier.verify_crossing_capability(binary)
    assert evidence == {**block, 'manifest_sha256': hashlib.sha256(sidecar.read_bytes()).hexdigest()}
    binary.unlink()
    assert verifier.validate_crossing_evidence(evidence, library_sha256=block['library_sha256']) == evidence


@pytest.mark.parametrize('damage', ['patch', 'binary', 'unknown', 'missing', 'duplicate', 'boolean'])
def test_crossing_capability_rejects_unqualified_binary(tmp_path, damage):
    verifier = importlib.import_module('amsforge.backends.ngspice.crossing')
    binary, sidecar, block = identity(tmp_path)
    if damage == 'patch':
        block['crossing_patch_sha256'] = '0'*64
    elif damage == 'binary':
        binary.write_bytes(b'other binary')
    elif damage == 'unknown':
        block['other'] = 1
    elif damage == 'boolean':
        block['schema_version'] = True
    sidecar.write_text(json.dumps(block))
    if damage == 'missing':
        sidecar.unlink()
    elif damage == 'duplicate':
        sidecar.write_text(json.dumps(block)[:-1]+', "schema_version": 1}')
    with pytest.raises(NgspiceLibraryError):
        verifier.verify_crossing_capability(binary)
