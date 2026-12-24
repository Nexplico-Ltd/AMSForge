# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Mixed project CLI routing captures inputs and supervises one worker."""

import gc
import json
import os
from pathlib import Path
import time
import weakref
from types import SimpleNamespace

import pytest

from amsforge.bridges.config import parse_bridge_config
from amsforge.ir.model import IRModule
from amsforge.project import load_project
from amsforge.project_commands import run_project_simulation
from tests.integration.test_project_cli import fixture, mixed_fixture


@pytest.fixture(autouse=True)
def captured_native_identity(tmp_path, monkeypatch):
    import amsforge.runtime.rust_core.native_worker as native
    selected = SimpleNamespace(executable=tmp_path/'native-worker', engine={}, build={})
    monkeypatch.setattr(native, 'resolve_executable', lambda: selected.executable)
    monkeypatch.setattr(native, 'snapshot_before_deadline', lambda *a, **kw: selected)


@pytest.mark.parametrize('cosim_backend', (None, 'python'))
def test_mixed_project_routes_captured_bytes_through_supervisor(tmp_path, monkeypatch, cosim_backend):
    import amsforge.project_commands as commands
    project, config_path, deck_path = mixed_fixture(tmp_path)
    captured = load_project(project)
    config_bytes = config_path.read_bytes()
    deck_bytes = deck_path.read_bytes()
    config = parse_bridge_config(config_bytes.decode(), str(config_path))
    calls = []

    def forbidden(*args, **kwargs):
        raise AssertionError('parent entered in-process native executor')

    def supervise(command, private_dir, deadline, reserve):
        gc.collect()
        assert observed['design_ref']() is None
        assert not any(type(value) is IRModule and id(value) == observed['module_id']
                       for value in gc.get_objects())
        from amsforge.prepared_mixed.prepare import read_prepared_bundle
        assert observed['prepared_ref']() is None
        descriptor = Path(command[command.index('--bundle') + 1])
        result = Path(command[command.index('--result') + 1])
        job = read_prepared_bundle(descriptor).job
        if cosim_backend is None:
            assert command[0].endswith('/native-worker')
        else:
            assert 'amsforge.prepared_mixed.python_worker' in command
        result.mkdir()
        (result / 'manifest.json').write_text('{"status":"completed"}')
        calls.append((job, deadline, reserve))
        assert job.project == captured
        assert job.config_bytes == config_bytes
        assert job.deck_bytes == deck_bytes
        assert command[0]
        return SimpleNamespace(exit_code=0, deadline_expired=False, cancelled=False,
            descendants_reaped=True, descendant_failure=False, deadline_monotonic=deadline,
            wall_seconds=.01, parent_peak_rss_bytes=1, worker_peak_rss_bytes=1,
            descendants_peak_rss_bytes=0, combined_peak_rss_bytes=2,
            parent_peak_cpu_seconds=.01, worker_peak_cpu_seconds=.01,
            combined_peak_cpu_seconds=.02)

    monkeypatch.setattr(commands, '_run_project_simulation_in_process', forbidden)
    monkeypatch.setattr(commands, 'supervise_job', supervise, raising=False)
    observed = {}
    class ObservedDesign:
        def __init__(self, design):
            self.design = design

        def __getattr__(self, name):
            return getattr(self.design, name)

    original_prepare = commands._prepared
    def prepare_with_parent_memory(*args):
        memory = bytearray(32 * 1024**2)
        time.sleep(.04)
        from amsforge.project_job_supervisor import _process_stats
        observed['before_launch'] = _process_stats(os.getpid())[3]
        assert memory[-1] == 0
        prepared = original_prepare(*args)
        assert gc.is_tracked(prepared[1])
        observed['module_id'] = id(prepared[1])
        design = ObservedDesign(prepared[0])
        observed['design_ref'] = weakref.ref(design)
        return design, *prepared[1:]
    from amsforge.prepared_mixed import prepare as preparation
    original_prepare_mixed = preparation.prepare_mixed
    def observe_prepared(*args, **kwargs):
        prepared = ObservedDesign(original_prepare_mixed(*args, **kwargs))
        observed['prepared_ref'] = weakref.ref(prepared)
        return prepared
    monkeypatch.setattr(preparation, 'prepare_mixed', observe_prepared)
    def validate_with_parent_memory(*args, **kwargs):
        memory = bytearray(48 * 1024**2)
        time.sleep(.04)
        from amsforge.project_job_supervisor import _process_stats
        observed['validation'] = _process_stats(os.getpid())[3]
        assert memory[-1] == 0
        return {'status': 'completed'}
    def publish(result, *args, **kwargs):
        observed['manifest'] = json.loads((result / 'manifest.json').read_text())
    monkeypatch.setattr(commands, '_prepared', prepare_with_parent_memory)
    monkeypatch.setattr(commands, 'validate_worker_result', validate_with_parent_memory)
    monkeypatch.setattr(commands, 'publish_worker_result', publish)
    started = time.monotonic() - 2
    run_project_simulation(captured, config, tmp_path / 'output', until_tick=10,
        config_bytes=config_bytes, deck_bytes=deck_bytes, started_monotonic=started,
        cosim_backend=cosim_backend)
    assert len(calls) == 1
    assert calls[0][1] == started + config.wall_timeout_seconds
    assert calls[0][2] == min(5, .1 * config.wall_timeout_seconds)
    block = observed['manifest']['execution_supervision']
    assert block['wall_seconds'] >= 2
    assert block['parent_peak_rss_bytes'] >= max(observed['before_launch'], observed['validation'])
    assert block['combined_peak_rss_bytes'] >= block['parent_peak_rss_bytes']


def test_event_only_project_stays_in_process(tmp_path, monkeypatch):
    import amsforge.project_commands as commands
    project = load_project(fixture(tmp_path))
    called = []
    monkeypatch.setattr(commands, 'supervise_job', lambda *a: called.append(True), raising=False)
    run_project_simulation(project, None, tmp_path / 'output', until_tick=3, event_engine='python')
    assert not called
    assert json.loads((tmp_path / 'output/manifest.json').read_text())['status'] == 'completed'


def test_expired_whole_job_budget_starts_no_worker(tmp_path, monkeypatch):
    import amsforge.project_commands as commands
    project, config_path, deck_path = mixed_fixture(tmp_path)
    config_bytes = config_path.read_bytes()
    config = parse_bridge_config(config_bytes.decode(), str(config_path))
    monkeypatch.setattr(commands, 'supervise_job',
                        lambda *args: pytest.fail('expired job started a worker'))
    with pytest.raises(TimeoutError):
        run_project_simulation(load_project(project), config, tmp_path / 'output',
            until_tick=10, config_bytes=config_bytes, deck_bytes=deck_path.read_bytes(),
            started_monotonic=time.monotonic() - config.wall_timeout_seconds)
    assert not (tmp_path / 'output').exists()


def test_worker_failure_diagnostic_retains_original_source_path(tmp_path, monkeypatch):
    import amsforge.project_commands as commands
    project, config_path, deck_path = mixed_fixture(tmp_path)
    config_bytes = config_path.read_bytes()
    config = parse_bridge_config(config_bytes.decode(), str(config_path))
    def failed(command, private_dir, deadline, reserve):
        (private_dir / 'worker.log').write_text(f'{project.parent / "source.vams"}:4:2: unsupported construct')
        return SimpleNamespace(exit_code=1, deadline_expired=False)
    monkeypatch.setattr(commands, 'supervise_job', failed)
    with pytest.raises(ValueError, match='source.vams:4:2'):
        run_project_simulation(load_project(project), config, tmp_path / 'output',
            until_tick=10, config_bytes=config_bytes, deck_bytes=deck_path.read_bytes())
    assert not (tmp_path / 'output').exists()


def test_unverified_process_cleanup_retains_private_directory(tmp_path, monkeypatch):
    import amsforge.project_commands as commands
    from amsforge.project_job_supervisor import WorkerCleanupError
    project, config_path, deck_path = mixed_fixture(tmp_path)
    config_bytes = config_path.read_bytes()
    config = parse_bridge_config(config_bytes.decode(), str(config_path))
    def unverified(*args):
        raise WorkerCleanupError('cleanup could not be verified')
    monkeypatch.setattr(commands, 'supervise_job', unverified)
    with pytest.raises(WorkerCleanupError):
        run_project_simulation(load_project(project), config, tmp_path / 'output',
            until_tick=10, config_bytes=config_bytes, deck_bytes=deck_path.read_bytes())
    stages = list(tmp_path.glob('.output.amsforge-*'))
    assert len(stages) == 1 and (stages[0] / 'bundle/prepared.json').is_file()
    assert not (tmp_path / 'output').exists()
