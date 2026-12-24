# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import shutil

import pytest

from amsforge.project import load_project

ROOT = Path(__file__).resolve().parents[2] / 'benchmarks/cdr'


def capture(project, **kwargs):
    from amsforge.cdr_evidence import capture_cdr_inputs
    return capture_cdr_inputs(project, **kwargs)


def arguments():
    return dict(bridge_bytes=(ROOT/'bridges.json').read_bytes(),
                deck_bytes=(ROOT/'testbench.cir').read_bytes(), policy_bytes=None)


def test_cdr_snapshots_original_inputs():
    project = load_project(ROOT/'project.json')
    evidence = capture(project, **arguments())
    assert len(evidence) == 9
    assert evidence['inputs/project.json'] == (ROOT/'project.json').read_bytes()
    assert evidence['inputs/bridges.json'] == arguments()['bridge_bytes']
    assert evidence['inputs/testbench.cir'] == arguments()['deck_bytes']
    for source in project.sources:
        assert hashlib.sha256(evidence['inputs/source/'+source.path.name]).hexdigest() == source.sha256


def test_captured_project_bytes_survive_mutation(tmp_path):
    directory = tmp_path/'checkout with spaces 日本語'
    shutil.copytree(ROOT, directory)
    project = load_project(directory/'project.json')
    (directory/'project.json').write_text('{}')
    for source in project.sources:
        source.path.write_text('changed after capture')
    evidence = capture(project, **arguments())
    assert evidence['inputs/project.json'] == (ROOT/'project.json').read_bytes()
    assert evidence['inputs/source/vco.vams'] == (ROOT/'source/vco.vams').read_bytes()


@pytest.mark.parametrize('mutation', ['absent', 'changed'])
def test_cdr_capture_rejects_missing_or_inconsistent_project_bytes(mutation):
    project = load_project(ROOT/'project.json')
    project = replace(project, manifest_content=b'' if mutation == 'absent' else b'{}')
    with pytest.raises(ValueError, match='project'):
        capture(project, **arguments())


def test_cdr_snapshot_failure_publishes_nothing(tmp_path):
    from amsforge.bridges.config import parse_bridge_config
    from amsforge.project_commands import run_project_simulation
    project = load_project(ROOT/'project.json')
    project = replace(project, manifest_content=b'{}')
    args = arguments()
    config = parse_bridge_config(args['bridge_bytes'].decode(), 'bridges.json')
    destination = tmp_path/'run'
    with pytest.raises(ValueError, match='project'):
        run_project_simulation(project, config, destination, until_tick=4096000000,
                               config_bytes=args['bridge_bytes'], deck_bytes=args['deck_bytes'])
    assert not destination.exists()
    assert not list(tmp_path.glob('.run.amsforge-*'))


def test_non_cdr_artifacts_unchanged(tmp_path):
    from amsforge.cli import main
    (tmp_path/'model.vams').write_text('module top; integer x=0; initial x=1; endmodule')
    project = tmp_path/'project.json'
    project.write_text(json.dumps(dict(schema_version='1.0', top='top', sources=['model.vams'])))
    assert main(['simulate', '--project', str(project), '--output-dir', str(tmp_path/'run')]) == 0
    assert not (tmp_path/'run/inputs').exists()
    assert 'cdr_input_evidence' not in json.loads((tmp_path/'run/manifest.json').read_text())


def test_cdr_captures_solver_profile_bytes():
    from amsforge.cdr_evidence import capture_cdr_inputs
    from amsforge.project import load_project
    from pathlib import Path
    root=Path(__file__).resolve().parents[2]/'benchmarks/cdr'
    result=capture_cdr_inputs(load_project(root/'project.json'),bridge_bytes=(root/'bridges.json').read_bytes(),deck_bytes=(root/'testbench.cir').read_bytes(),policy_bytes=None,solver_profile_bytes=b'original profile bytes')
    assert result['inputs/solver-profile.json']==b'original profile bytes'
