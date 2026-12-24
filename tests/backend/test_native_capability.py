# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Strict experimental capability evidence and pinned binary binding."""
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sys

import pytest

from amsforge.backends.ngspice.native_evidence import (
    CapabilityEvidence, ProbeResult, parse_capability, serialize_capability,
)
from amsforge.backends.ngspice.native_capability import (
    capture_identity, classify_probe, digital_rows, probe_capabilities, validate_capability,
)
from amsforge.backends.ngspice.storage import _BUILD_IDENTITY
from amsforge.backends.ngspice.discontinuity import _IDENTITY as DISCONTINUITY
from amsforge.backends.ngspice.crossing import _IDENTITY as CROSSING


@pytest.fixture
def installed(tmp_path):
    library = tmp_path / 'libngspice.so'
    library.write_bytes(b'fixture native binary')
    digest = hashlib.sha256(library.read_bytes()).hexdigest()
    for suffix, identity in (('storage', _BUILD_IDENTITY),
                             ('discontinuity', DISCONTINUITY), ('crossing', CROSSING)):
        Path(str(library) + f'.{suffix}.json').write_text(
            json.dumps({**identity, 'library_sha256': digest}))
    models = tmp_path / 'ngspice'
    models.mkdir()
    for name in ('analog.cm', 'digital.cm'):
        (models / name).write_bytes(name.encode())
    return library


def evidence(library):
    return CapabilityEvidence(capture_identity(library), (), ())


@pytest.mark.parametrize('change', ['library', 'model', 'path', 'revision', 'arguments'])
def test_identity_mismatch_rejected(installed, tmp_path, change):
    saved = evidence(installed)
    if change == 'library':
        installed.write_bytes(b'changed')
    elif change == 'model':
        (installed.parent / 'ngspice/digital.cm').write_bytes(b'changed')
    elif change == 'path':
        saved = replace(saved, identity=replace(saved.identity, library_path='/other/lib.so'))
    elif change == 'revision':
        saved = replace(saved, identity=replace(saved.identity, revision='0' * 40))
    else:
        saved = replace(saved, identity=replace(saved.identity, configure_args=()))
    with pytest.raises(ValueError, match='identity|verify'):
        validate_capability(saved, installed)


def test_probe_unknown_model_is_unavailable():
    result = classify_probe('unknown_model', 0, 'stderr Error: unknown model type', ())
    assert result.status == 'unavailable'
    assert result.reasons


def test_success_exit_alone_is_not_model_availability():
    assert classify_probe('adc_available', 0, '', ()).status != 'pass'


def test_aborted_native_transient_is_not_success():
    result = classify_probe('adc_available', 0,
        'stderr run simulation(s) aborted\nstdout 0.000000000e+00    0s\n', ())
    assert result.status == 'fail'


def test_nonfinite_printed_event_time_is_rejected():
    with pytest.raises(ValueError, match='time'):
        digital_rows('stdout 1e999    1s\n')


def test_capability_codec_roundtrip_is_deterministic(installed):
    saved = replace(evidence(installed), probes=(ProbeResult(
        'adc_available', 'pass', ('model-loaded',), (('adc.log', 'a' * 64),), ()),))
    raw = serialize_capability(saved)
    assert parse_capability(raw) == saved
    assert serialize_capability(parse_capability(raw)) == raw


@pytest.mark.parametrize('raw', [b'{"schema_version":"1.0","schema_version":"1.0"}',
    b'{"value":NaN}', b'{"value":Infinity}', b'[]', b'{}', b'\xff'])
def test_capability_codec_rejects_duplicate_keys_and_nonfinite(raw):
    with pytest.raises(ValueError):
        parse_capability(raw)


@pytest.mark.parametrize('mutation', ['unknown', 'bool-status', 'bad-digest', 'duplicate-probe'])
def test_capability_codec_rejects_invalid_fields(installed, mutation):
    data = json.loads(serialize_capability(evidence(installed)))
    if mutation == 'unknown':
        data['unexpected'] = True
    elif mutation == 'bad-digest':
        data['identity']['library_sha256'] = 'x' * 64
    else:
        probe = dict(name='adc', status=True if mutation == 'bool-status' else 'pass',
                     obligations=[], artifact_hashes=[], reasons=[])
        data['probes'] = [probe] * (2 if mutation == 'duplicate-probe' else 1)
    with pytest.raises(ValueError):
        parse_capability(json.dumps(data).encode())


def test_probe_worker_module_is_stable_when_invoked_as_main(installed, tmp_path, monkeypatch):
    import amsforge.backends.ngspice.native_capability as module
    def child(command, timeout):
        assert command[2] == 'amsforge.backends.ngspice.native_capability'
        Path(command[-1]).write_text(json.dumps(dict(status=0,
            messages=['stdout 0.000000000e+00    0s'], samples=[])))
        return 0, b'', b''
    monkeypatch.setattr(module, '_run_child', child)
    monkeypatch.setattr(module, '__name__', '__main__')
    saved = probe_capabilities(installed, tmp_path / 'observations', timeout_seconds=1)
    assert {'adc_available', 'dac_available', 'dff_available'} <= {p.name for p in saved.probes}
    assert parse_capability((tmp_path / 'observations/capability.json').read_bytes()) == saved


def test_worker_does_not_use_unsupported_generic_model_readback(tmp_path, monkeypatch):
    import amsforge.backends.ngspice.native_capability as module
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('SPICE_SCRIPTS', 'before')
    monkeypatch.setenv('SPICE_USERINIT_DIR', 'before')
    class Library:
        class Exports:
            ngSpice_Init_Evt = object()
        _library = Exports()
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def load_deck(self, deck): pass
        def command(self, command):
            assert not command.startswith('show')
    monkeypatch.setattr(module.NgspiceSharedLibrary, 'load', lambda *args, **kwargs: Library())
    deck = tmp_path / 'input.cir'
    deck.write_text('probe\n.end\n')
    assert module._worker(tmp_path / 'library.so', deck, tmp_path / 'result.json') == 0
    report = json.loads((tmp_path / 'result.json').read_text())
    assert report['event_api_symbols']['ngSpice_Init_Evt'] is True
    assert report['event_api_symbols']['ngSpice_Raw_Evt'] is False


def test_probe_timeout_reaps_worker():
    from amsforge.backends.ngspice.native_capability import _run_child
    rc, stdout, stderr = _run_child([sys.executable, '-c',
        'import subprocess,sys,time; subprocess.Popen([sys.executable,"-c","import time; time.sleep(60)"]); time.sleep(60)'], .2)
    assert rc == 1
    assert b'probe timeout' in stderr


def test_native_event_history_keeps_double_time_without_source_fields():
    import ctypes
    import math
    from types import SimpleNamespace
    import amsforge.backends.ngspice.native_capability as module
    time = math.nextafter(1e-9, math.inf)
    row = module._EvtData(0, time, b'1s')
    rows = (ctypes.POINTER(module._EvtData) * 1)(ctypes.pointer(row))
    history = module._EvtHistory(rows, 1)
    def lookup(name):
        assert name == b'bit'
        return ctypes.pointer(history)
    result = module._event_history(SimpleNamespace(ngGet_Evt_NodeInfo=lookup))
    assert result == ({'dcop': 0, 'time': time, 'value': '1s'},)
    assert module._event_history(SimpleNamespace()) is None
    history.num_steps = 100001
    with pytest.raises(ValueError, match='history'):
        module._event_history(SimpleNamespace(ngGet_Evt_NodeInfo=lookup))
