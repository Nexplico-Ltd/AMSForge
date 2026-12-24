# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Explicit experimental selection never silently falls back to co-simulation."""
from dataclasses import replace
import hashlib
import json
from pathlib import Path

import pytest

from amsforge.backends.ngspice.native_evidence import ExperimentInputs, serialize_capability
from amsforge.backends.ngspice.native_experiment import input_hashes, main, run_experiment
from amsforge.backends.ngspice.native_lower import NativeLoweringError
from tests.backend.test_native_capability import installed, evidence
from tests.backend.test_native_lower import DECK
from tests.bridges.test_config import configuration
from tests.ir.test_mixed_ir import SOURCE


def inputs(tmp_path, library):
    return ExperimentInputs('source path/model.vams', SOURCE.encode(), 'bridges.json',
        json.dumps(configuration()).encode(), 'deck path/testbench.cir', DECK,
        4000000, library, tmp_path / 'output with spaces')


def test_native_rejection_never_calls_external_runner(installed, tmp_path, monkeypatch):
    import amsforge.backends.ngspice.native_experiment as module
    monkeypatch.setattr(module, '_run_external', lambda *a: pytest.fail('silent fallback'))
    with pytest.raises(NativeLoweringError):
        run_experiment(inputs(tmp_path, installed), engine='native', capability=evidence(installed))
    assert not (tmp_path / 'output with spaces').exists()


def test_posedge_capture_rejection_preserves_source_location(installed, tmp_path):
    captured = inputs(tmp_path, installed)
    captured = replace(captured, source_bytes=captured.source_bytes.replace(b'reacted = 1', b'reacted = sense'))
    with pytest.raises(NativeLoweringError) as failure:
        run_experiment(captured, engine='native', capability=evidence(installed))
    assert any(d.code == 'NATIVE_EVENT_UNSUPPORTED' and d.span.path == captured.source_path
               for d in failure.value.diagnostics if d.span)
    assert not captured.output_dir.exists()


def test_input_hashes_bind_original_bytes(installed, tmp_path):
    captured = inputs(tmp_path, installed)
    hashes = input_hashes(captured)
    assert hashes['source_sha256'] == hashlib.sha256(captured.source_bytes).hexdigest()
    assert hashes['deck_sha256'] == hashlib.sha256(captured.deck_bytes).hexdigest()
    assert hashes['bridges_sha256'] == hashlib.sha256(captured.bridge_bytes).hexdigest()


def argv(tmp_path, library):
    folder = tmp_path / 'paths with spaces'
    folder.mkdir()
    for name, raw in [('model.vams', SOURCE.encode()), ('bridges.json', json.dumps(configuration()).encode()),
                      ('testbench.cir', DECK), ('capability.json', serialize_capability(evidence(library)))]:
        (folder / name).write_bytes(raw)
    return ['--engine', 'native', '--source', str(folder / 'model.vams'),
        '--bridges', str(folder / 'bridges.json'), '--testbench', str(folder / 'testbench.cir'),
        '--until-tick', '4000000', '--library', str(library),
        '--capability', str(folder / 'capability.json'), '--output-dir', str(tmp_path / 'run')]


def test_paths_with_spaces_are_argument_safe(installed, tmp_path, capsys):
    assert main(argv(tmp_path, installed)) == 1
    result = json.loads(capsys.readouterr().out)
    assert result['status'] == 'rejected'
    assert result['engine'] == 'native'
    assert result['diagnostics']
    assert not (tmp_path / 'run').exists()


def test_invalid_or_failed_execution_never_publishes_success(installed, tmp_path, capsys):
    arguments = argv(tmp_path, installed)
    Path(arguments[arguments.index('--source') + 1]).write_bytes(b'not verilog ams')
    assert main(arguments) == 2
    assert json.loads(capsys.readouterr().out)['status'] == 'invalid'
    assert not (tmp_path / 'run').exists()


def test_existing_output_preserved_on_native_refusal(installed, tmp_path):
    captured = inputs(tmp_path, installed)
    captured.output_dir.mkdir()
    sentinel = captured.output_dir / 'sentinel.txt'
    sentinel.write_bytes(b'keep')
    with pytest.raises(FileExistsError):
        run_experiment(captured, engine='native', capability=evidence(installed))
    assert sentinel.read_bytes() == b'keep'


def test_changed_binary_is_invalid_before_native_refusal(installed, tmp_path, capsys):
    arguments = argv(tmp_path, installed)
    installed.write_bytes(b'other binary')
    assert main(arguments) == 2
    assert json.loads(capsys.readouterr().out)['status'] == 'invalid'


def test_external_capture_and_library_selection_are_argument_safe(installed, tmp_path, monkeypatch):
    import amsforge.backends.ngspice.native_experiment as module
    original_env = dict(module.os.environ)
    captured = inputs(tmp_path, installed)
    def child(command, timeout, *, env):
        assert env['NGSPICE_SHARED_LIBRARY'] == str(installed.resolve())
        source = Path(command[command.index('--bridges') - 1])
        assert source.read_bytes() == captured.source_bytes
        run = Path(command[command.index('--output-dir') + 1])
        run.mkdir()
        (run / 'manifest.json').write_text(json.dumps(dict(status='completed',
            ngspice_shared_library_sha256=evidence(installed).identity.library_sha256,
            source_sha256=input_hashes(captured)['source_sha256'],
            testbench_sha256=input_hashes(captured)['deck_sha256'],
            bridges_sha256=input_hashes(captured)['bridges_sha256'])))
        return 0, b'', b''
    monkeypatch.setattr(module, '_run_child', child)
    result = run_experiment(captured, engine='external', capability=evidence(installed))
    assert result.status == 'completed'
    assert module.os.environ == original_env
    assert (captured.output_dir / 'experiment-inputs/source.vams').read_bytes() == captured.source_bytes
    assert json.loads((captured.output_dir / 'experiment.json').read_text())['qualification'].startswith('not established')


def test_external_manifest_input_hash_mismatch_prevents_publication(installed, tmp_path, monkeypatch):
    import amsforge.backends.ngspice.native_experiment as module
    captured = inputs(tmp_path, installed)
    def child(command, timeout, *, env):
        run = Path(command[command.index('--output-dir') + 1])
        run.mkdir()
        (run / 'manifest.json').write_text(json.dumps(dict(status='completed',
            ngspice_shared_library_sha256=evidence(installed).identity.library_sha256,
            source_sha256='0' * 64, testbench_sha256='0' * 64, bridges_sha256='0' * 64)))
        return 0, b'', b''
    monkeypatch.setattr(module, '_run_child', child)
    with pytest.raises(RuntimeError, match='input'):
        run_experiment(captured, engine='external', capability=evidence(installed))
    assert not captured.output_dir.exists()


def test_external_invalid_deck_is_input_error_before_worker(installed, tmp_path, monkeypatch):
    import amsforge.backends.ngspice.native_experiment as module
    captured = replace(inputs(tmp_path, installed), deck_bytes=b'invalid deck\n.end\n')
    monkeypatch.setattr(module, '_run_external', lambda *args: pytest.fail('invalid deck reached worker'))
    with pytest.raises(ValueError, match='testbench'):
        run_experiment(captured, engine='external', capability=evidence(installed))
    assert not captured.output_dir.exists()
