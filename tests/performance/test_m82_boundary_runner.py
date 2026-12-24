# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""M8.2 boundary measurement runner: failure semantics and one physical trial."""
import json
import os
import subprocess

import pytest

from amsforge.performance.model import Scenario
from scripts.performance import m82_boundary as runner
from scripts.performance.m82_boundary_analysis import GATE_WORKLOAD

SCIENTIFIC_OUTPUTS = ('assignments.ndjson', 'events.ndjson', 'synchronization.ndjson', 'voltages.ndjson',
                      'sampled-voltages.ndjson', 'state.json', 'probe-observations.ndjson.gz')


def test_scenarios_include_gate_workload():
    ids = {s.id for s in runner.SCENARIOS}
    assert GATE_WORKLOAD in ids
    gate = next(s for s in runner.SCENARIOS if s.id == GATE_WORKLOAD)
    assert (gate.family, gate.horizon, gate.delay, gate.probes) == ('mixed', 4000000, 10000, 1)
    assert len(ids) == len(runner.SCENARIOS) >= 4


def test_prepare_inputs_creates_missing_parent_directories(tmp_path):
    inputs = runner.prepare_inputs(Scenario('s', 'mixed', 10, 5, 0), tmp_path / 'a' / 'b' / 'inputs')
    assert (inputs / 'project.json').is_file()


def test_failed_diagnostic_trial_without_report_is_not_zero(tmp_path, monkeypatch):
    def fake_run(argv, **kwargs):
        return subprocess.CompletedProcess(argv, 0, stdout=b'', stderr=b'')
    monkeypatch.setattr(runner.subprocess, 'run', fake_run)
    monkeypatch.setattr(runner, 'check_semantics', lambda scenario, result: {})
    trial = runner.run_trial(Scenario('s', 'mixed', 10, 5, 0), True, tmp_path, inputs=tmp_path)
    assert trial['status'] == 'failed'
    assert trial['report'] is None
    assert trial['wall_seconds'] is None or trial['wall_seconds'] > 0


def test_nonzero_exit_is_failed_even_with_report(tmp_path, monkeypatch):
    def fake_run(argv, **kwargs):
        report = kwargs['env'][runner.REPORT_ENV]
        open(report, 'w').write(json.dumps({'loop_ns': 1, 'categories': {}}))
        return subprocess.CompletedProcess(argv, 1, stdout=b'', stderr=b'boom')
    monkeypatch.setattr(runner.subprocess, 'run', fake_run)
    trial = runner.run_trial(Scenario('s', 'mixed', 10, 5, 0), True, tmp_path, inputs=tmp_path)
    assert trial['status'] == 'failed'


def test_diagnostics_off_never_sets_environment(tmp_path, monkeypatch):
    seen = {}
    def fake_run(argv, **kwargs):
        seen['env'] = kwargs['env']
        return subprocess.CompletedProcess(argv, 0, stdout=b'', stderr=b'')
    monkeypatch.setattr(runner.subprocess, 'run', fake_run)
    monkeypatch.setattr(runner, 'check_semantics', lambda scenario, result: {})
    trial = runner.run_trial(Scenario('s', 'mixed', 10, 5, 0), False, tmp_path, inputs=tmp_path)
    assert runner.REPORT_ENV not in seen['env']
    assert trial['status'] == 'completed'


def test_main_refuses_existing_artifact_file(tmp_path):
    (tmp_path / 'm82-boundary.json').write_text('{}')
    with pytest.raises(FileExistsError):
        runner.main(['--artifacts', str(tmp_path), '--repeats', '5'])


@pytest.mark.skipif(not os.environ.get('AMSFORGE_NATIVE_COSIM_WORKER'),
                    reason='requires the native co-simulation worker')
def test_runner_produces_report_with_native_worker(tmp_path):
    scenario = Scenario('m82-smoke', 'mixed', 4000000, 10000, 1)
    inputs = runner.prepare_inputs(scenario, tmp_path / 'in')
    on = runner.run_trial(scenario, True, tmp_path / 'on', inputs=inputs)
    off = runner.run_trial(scenario, False, tmp_path / 'off', inputs=inputs)
    assert on['status'] == off['status'] == 'completed'
    cats = on['report']['categories']
    assert sum(c['ns'] for c in cats.values()) == on['report']['loop_ns']
    assert cats['callback']['count'] > 0 and cats['other']['count'] > 0
    assert off['report'] is None
    # The manifest embeds per-run resource measurements, so it differs even between two
    # diagnostics-off runs; the scientific outputs must be byte-identical.
    for name in SCIENTIFIC_OUTPUTS:
        assert (tmp_path / 'on' / 'result' / name).read_bytes() == \
            (tmp_path / 'off' / 'result' / name).read_bytes(), name


@pytest.mark.skipif(not os.environ.get('AMSFORGE_NATIVE_COSIM_WORKER'),
                    reason='requires the native co-simulation worker')
def test_existing_report_path_fails_the_run_before_simulating(tmp_path):
    scenario = Scenario('m82-smoke', 'mixed', 4000000, 10000, 1)
    inputs = runner.prepare_inputs(scenario, tmp_path / 'in')
    occupied = tmp_path / 'boundary-report.json'
    occupied.write_text('keep')
    trial = runner.run_trial(scenario, True, tmp_path, inputs=inputs)
    assert trial['status'] == 'failed'
    assert occupied.read_text() == 'keep'
    assert not (tmp_path / 'result' / 'manifest.json').exists()
