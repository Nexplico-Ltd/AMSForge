# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Domain defaults choose Rust for events without an availability fallback."""
import importlib.metadata
import json

import pytest

from amsforge.cli import main
from amsforge.project import load_project
from amsforge.project_commands import run_project_simulation
from amsforge.runtime.event_publish import run_event_simulation
from amsforge.runtime.rust_core.loader import RustEngineError
from tests.integration.test_project_cli import fixture


def _simulate(project, output, *, interface, project_mode, engine=None):
    source = project.parent / 'source.vams'
    if interface == 'cli':
        args = ['simulate', '--project', str(project)] if project_mode else ['simulate', str(source)]
        if engine is not None:
            args += ['--event-engine', engine]
        return main([*args, '--output-dir', str(output)])
    options = {} if engine is None else {'event_engine': engine}
    if project_mode:
        run_project_simulation(load_project(project), None, output, until_tick=None, **options)
    else:
        run_event_simulation(source, output, **options)
    return 0


@pytest.fixture
def missing_runtime(monkeypatch):
    original = importlib.metadata.version
    def version(name):
        if name == 'amsforge-rust-runtime':
            raise importlib.metadata.PackageNotFoundError(name)
        return original(name)
    monkeypatch.setattr(importlib.metadata, 'version', version)


@pytest.mark.parametrize('interface', ['cli', 'api'])
@pytest.mark.parametrize('project_mode', [False, True])
def test_event_default_runs_rust_and_records_actual_engine(tmp_path, interface, project_mode):
    pytest.importorskip('amsforge_rust_runtime')
    project = fixture(tmp_path, 'module top; integer x; initial x=1; endmodule')
    output = tmp_path / 'output'
    assert _simulate(project, output, interface=interface, project_mode=project_mode) == 0
    manifest = json.loads((output / 'manifest.json').read_text())
    assert manifest['event_engine']['engine'] == 'rust'
    state = json.loads((output / 'state.json').read_text())
    assert state['declarations'][0]['value'] == 1


@pytest.mark.parametrize('interface', ['cli', 'api'])
@pytest.mark.parametrize('project_mode', [False, True])
def test_event_default_does_not_fall_back_when_rust_is_missing(
    tmp_path, capsys, missing_runtime, interface, project_mode,
):
    project = fixture(tmp_path, 'module top; integer x; initial x=1; endmodule')
    output = tmp_path / 'output'
    if interface == 'cli':
        assert _simulate(project, output, interface=interface, project_mode=project_mode) == 1
        assert 'install matching amsforge-rust-runtime' in capsys.readouterr().err
    else:
        with pytest.raises(RustEngineError, match='install matching amsforge-rust-runtime'):
            _simulate(project, output, interface=interface, project_mode=project_mode)
    assert not output.exists()
    assert not list(tmp_path.glob('.output.amsforge-*'))


@pytest.mark.parametrize('interface', ['cli', 'api'])
@pytest.mark.parametrize('project_mode', [False, True])
def test_explicit_python_works_without_rust(tmp_path, missing_runtime, interface, project_mode):
    project = fixture(tmp_path, 'module top; integer x; initial x=1; endmodule')
    output = tmp_path / 'output'
    assert _simulate(project, output, interface=interface, project_mode=project_mode, engine='python') == 0
    assert 'event_engine' not in json.loads((output / 'manifest.json').read_text())
    assert json.loads((output / 'state.json').read_text())['declarations'][0]['value'] == 1
