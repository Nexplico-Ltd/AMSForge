# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
import subprocess
from pathlib import Path
from fractions import Fraction
import pytest
from tests.ir.test_mixed_ir import SOURCE
from tests.bridges.test_config import configuration
from tests.runtime.cosim_helpers import ScriptedAnalogAdapter
from amsforge.runtime.cosim_contracts import AnalogArrival, A2DNotification
from amsforge.backends.ngspice.simulate import SimulationError


def inputs(tmp_path):
    source, bridges, deck = [tmp_path / n for n in ('model.vams', 'bridges.json', 'deck.cir')]
    source.write_text(SOURCE)
    bridges.write_text(json.dumps(configuration()))
    deck.write_text('Mixed fixture\npre_osdi model.osdi\n.model af_instance af_model\nN1 out af_instance\nVdrive drive 0 dc 0 external\nR1 drive out 1k\nC1 out 0 1u\n.tran 10u 4m\n.end\n')
    return source, bridges, deck


@pytest.mark.parametrize('directive', ['.include extra.cir', '.lib extra.lib models', '.control'])
def test_relative_deck_dependency_policy(tmp_path, directive):
    from amsforge.backends.ngspice.mixed_simulate import run_mixed_simulation
    source, bridges, deck = inputs(tmp_path)
    deck.write_text(deck.read_text().replace('.end', directive + '\n.end'))
    with pytest.raises(SimulationError):
        run_mixed_simulation(source, bridges, deck, tmp_path / 'run', until_tick=10)
    assert not (tmp_path / 'run').exists()


def test_runner_publishes_state_and_provenance(tmp_path, monkeypatch):
    from amsforge.backends.ngspice import mixed_simulate as runner
    source, bridges, deck = inputs(tmp_path)
    def compile_tool(*args, **kwargs):
        (kwargs['cwd'] / 'model.osdi').write_bytes(b'compiled')
        return subprocess.CompletedProcess(args[0], 0, 'compiled', '')
    monkeypatch.setattr(runner, '_compile_openvaf', compile_tool)
    monkeypatch.setattr(runner, '_probe_tool_version', lambda *args: 'test-tool')
    library = tmp_path / 'library.so'
    library.write_bytes(b'fake-boundary')
    monkeypatch.setattr(runner, '_library_path', lambda: library)
    class Adapter(ScriptedAnalogAdapter):
        closed = False
        discontinuity_capability = {'capability': 'external-discontinuity-v1'}
        def __init__(self, *args, **kwargs):
            super().__init__((AnalogArrival(Fraction(1,1000000000), (A2DNotification('sense', 1),)),))
        @property
        def messages(self):
            return ()
        def close(self):
            Adapter.closed = True
    monkeypatch.setattr(runner, 'NgspiceAnalogAdapter', Adapter)
    runner.run_mixed_simulation(source, bridges, deck, tmp_path / 'run', until_tick=10)
    state = json.loads((tmp_path / 'run/state.json').read_text())
    assert state['final_time'] == {'numerator': 1, 'denominator': 100000000}
    assert {d['name']: d['value'] for d in state['declarations']}['reacted'] == 1
    assert all(d['initialized'] for d in state['declarations'])
    manifest = json.loads((tmp_path / 'run/manifest.json').read_text())
    assert manifest['status'] == 'completed'
    assert len(manifest['bridges_sha256']) == 64
    assert len(manifest['ngspice_shared_library_sha256']) == 64
    assert manifest['ngspice_discontinuity_capability'] == Adapter.discontinuity_capability
    assert Adapter.closed


def test_existing_symlink_preserved(tmp_path):
    from amsforge.backends.ngspice.mixed_simulate import run_mixed_simulation
    args = inputs(tmp_path)
    output = tmp_path / 'run'
    output.symlink_to('missing')
    with pytest.raises(SimulationError):
        run_mixed_simulation(*args, output, until_tick=1)
    assert output.is_symlink()


@pytest.mark.parametrize('failure', ['missing', 'empty', 'failed', 'timeout'])
def test_openvaf_failure_leaves_no_artifacts(tmp_path, monkeypatch, failure):
    from amsforge.backends.ngspice import mixed_simulate as runner
    args = inputs(tmp_path)
    def tool(*args, **kwargs):
        if failure == 'timeout':
            raise subprocess.TimeoutExpired(args[0], 1)
        if failure == 'empty':
            (kwargs['cwd'] / 'model.osdi').write_bytes(b'')
        return subprocess.CompletedProcess(args[0], 1 if failure == 'failed' else 0, '', 'failed' if failure == 'failed' else '')
    monkeypatch.setattr(runner, '_compile_openvaf', tool)
    with pytest.raises(SimulationError) as caught:
        runner.run_mixed_simulation(*args, tmp_path / 'run', until_tick=1)
    assert caught.value.stage == 'openvaf'
    assert not (tmp_path / 'run').exists()
    assert not list(tmp_path.glob('.run.amsforge-*'))
