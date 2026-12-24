# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Event execution reuses one validated design from the captured source bytes."""
import json

import pytest

from amsforge.project import load_project
from amsforge.project_commands import run_project_simulation
from tests.integration.test_project_cli import fixture


@pytest.mark.parametrize('engine', ['python', 'rust'])
def test_event_simulation_elaborates_and_builds_ir_once(tmp_path, monkeypatch, engine):
    import amsforge.project_commands as commands
    if engine == 'rust':
        pytest.importorskip('amsforge_rust_runtime')
    captured = load_project(fixture(tmp_path, '''module top;
      integer x=0;
      initial begin #1 x=7; #1 x<=x+2; end
      endmodule'''))
    # Execution must use captured bytes even if the source disappears.
    captured.sources[0].path.unlink()
    counts = {'analysis': 0, 'ir': 0}
    original_analyze, original_build = commands.analyze_project, commands.build_project_ir

    def analyze(*args, **kwargs):
        counts['analysis'] += 1
        return original_analyze(*args, **kwargs)

    def build(*args, **kwargs):
        counts['ir'] += 1
        return original_build(*args, **kwargs)

    monkeypatch.setattr(commands, 'analyze_project', analyze)
    monkeypatch.setattr(commands, 'build_project_ir', build)
    output = tmp_path / 'run'
    run_project_simulation(captured, None, output, until_tick=2, event_engine=engine)
    assignments = [json.loads(row) for row in (output / 'assignments.ndjson').read_text().splitlines()]
    assert [row['value'] for row in assignments] == [7, 9]
    assert [row['tick'] for row in assignments] == [1, 2]
    manifest = json.loads((output / 'manifest.json').read_text())
    assert manifest['sources'][0]['sha256'] == captured.sources[0].sha256
    assert counts == {'analysis': 1, 'ir': 1}


def test_preparation_is_not_reused_across_captured_projects(tmp_path):
    first = load_project(fixture(tmp_path, 'module top; integer x=0; initial x=3; endmodule'))
    second = load_project(fixture(tmp_path, 'module top; integer x=0; initial x=8; endmodule'))
    for name, captured, expected in [('first', first, 3), ('second', second, 8)]:
        output = tmp_path / name
        run_project_simulation(captured, None, output, until_tick=0, event_engine='python')
        assignments = [json.loads(row) for row in (output / 'assignments.ndjson').read_text().splitlines()]
        assert [row['value'] for row in assignments] == [expected]
        assert json.loads((output / 'manifest.json').read_text())['sources'][0]['sha256'] == captured.sources[0].sha256
