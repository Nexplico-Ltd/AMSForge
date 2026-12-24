# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Native notification ABI and strict binary/evidence capability boundary."""
import ctypes
import hashlib
import importlib
import json
from pathlib import Path

import pytest
from amsforge.backends.ngspice.shared import NgspiceLibraryError
from tests.backend.test_ngspice_shared import FakeFunction, FakeLibrary, _load


def test_notification_abi(monkeypatch):
    fake = FakeLibrary()
    calls = []
    fake.ngSpice_NotifyExternalDiscontinuity = FakeFunction(lambda: calls.append('notify') or True)
    wrapper, _ = _load(monkeypatch, fake)
    wrapper.notify_external_discontinuity()
    assert calls == ['notify']
    assert fake.ngSpice_NotifyExternalDiscontinuity.argtypes == []
    assert fake.ngSpice_NotifyExternalDiscontinuity.restype is ctypes.c_bool
    wrapper.close()


def test_background_exit_callback_allows_paused_notification(monkeypatch):
    fake = FakeLibrary()
    calls = []
    fake.ngSpice_NotifyExternalDiscontinuity = FakeFunction(lambda: calls.append('notify') or True)
    wrapper, _ = _load(monkeypatch, fake)
    try:
        # The pinned callback argument is fl_exited: false starts the thread.
        fake.callbacks['thread_running'](False, 0, None)
        with pytest.raises(NgspiceLibraryError, match='paused'):
            wrapper.notify_external_discontinuity()
        fake.callbacks['thread_running'](True, 0, None)
        wrapper.notify_external_discontinuity()
        assert calls == ['notify']
    finally:
        wrapper.close()


@pytest.mark.parametrize('state', ['missing', 'running', 'closed', 'false'])
def test_notification_rejects_missing_running_closed_and_false(monkeypatch, state):
    fake = FakeLibrary()
    calls = []
    if state != 'missing':
        fake.ngSpice_NotifyExternalDiscontinuity = FakeFunction(lambda: calls.append('notify') or False)
    wrapper, _ = _load(monkeypatch, fake)
    if state == 'running':
        fake.running = True
    elif state == 'closed':
        wrapper.close()
    with pytest.raises(NgspiceLibraryError, match='discontinuity|paused'):
        wrapper.notify_external_discontinuity()
    assert calls == (['notify'] if state == 'false' else [])
    fake.running = False
    wrapper.close()


def module():
    return importlib.import_module('amsforge.backends.ngspice.discontinuity')


def fixture(tmp_path):
    library = tmp_path/'lib.so'
    library.write_bytes(b'qualified native binary')
    lock = json.loads((Path(__file__).parents[2]/'docker/ngspice/source.json').read_text())
    metadata = dict(schema_version=1, capability='external-discontinuity-v1',
        upstream_revision=lock['upstream_revision'], source_archive_sha256=lock['source_archive_sha256'],
        storage_patch_sha256=lock['patch_sha256'], discontinuity_patch_sha256=lock['discontinuity_patch_sha256'],
        configure_args=lock['configure_args'], library_sha256=hashlib.sha256(library.read_bytes()).hexdigest())
    sidecar = Path(str(library)+'.discontinuity.json')
    sidecar.write_text(json.dumps(metadata))
    return library, sidecar, metadata


def test_discontinuity_manifest_exact_identity(tmp_path):
    verifier = module()
    library, sidecar, metadata = fixture(tmp_path)
    evidence = verifier.verify_discontinuity_capability(library)
    assert evidence == {**metadata, 'manifest_sha256': hashlib.sha256(sidecar.read_bytes()).hexdigest()}
    library.unlink()
    assert verifier.validate_discontinuity_evidence(evidence, library_sha256=metadata['library_sha256']) == evidence
    evidence['configure_args'].append('bad')
    with pytest.raises(NgspiceLibraryError):
        verifier.validate_discontinuity_evidence(evidence, library_sha256=metadata['library_sha256'])


@pytest.mark.parametrize('mutation', ['missing', 'duplicate', 'unknown', 'boolean', 'patch', 'binary', 'digest', 'nested'])
def test_discontinuity_rejects_unqualified_identity(tmp_path, mutation):
    verifier = module()
    library, sidecar, metadata = fixture(tmp_path)
    if mutation == 'missing':
        sidecar.unlink()
    elif mutation == 'duplicate':
        sidecar.write_text(json.dumps(metadata)[:-1]+', "schema_version": 1}')
    elif mutation == 'binary':
        library.write_bytes(b'changed')
    elif mutation == 'nested':
        sidecar.write_text('['*1500+'0'+']'*1500)
    else:
        if mutation == 'unknown': metadata['extra'] = 1
        if mutation == 'boolean': metadata['schema_version'] = True
        if mutation == 'patch': metadata['discontinuity_patch_sha256'] = '0'*64
        if mutation == 'digest': metadata['library_sha256'] = 'X'*64
        sidecar.write_text(json.dumps(metadata))
    with pytest.raises(NgspiceLibraryError):
        verifier.verify_discontinuity_capability(library)


def test_discontinuity_symlink_cycle_is_a_capability_error(tmp_path):
    first = tmp_path/'first.so'
    second = tmp_path/'second.so'
    first.symlink_to(second)
    second.symlink_to(first)
    with pytest.raises(NgspiceLibraryError):
        module().verify_discontinuity_capability(first)
