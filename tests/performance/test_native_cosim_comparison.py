# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Frozen comparison policy must be independent of observed performance."""

import json
from pathlib import Path

import pytest

from scripts.performance.native_cosim_config import RC_MATRIX, trial_schedule
from scripts.performance.native_cosim_freeze import freeze
from scripts.performance.native_cosim_audit import audit


@pytest.mark.parametrize('metrics', [
    {},
    {'wall_seconds': True, 'peak_rss_bytes': 1024},
    {'wall_seconds': -1.0, 'peak_rss_bytes': 1024},
    {'wall_seconds': 1.0, 'peak_rss_bytes': -1},
    {'wall_seconds': 1.0, 'peak_rss_bytes': 1.5},
])
def test_audit_rejects_invalid_success_metrics(tmp_path, metrics):
    settings = json.loads((Path(__file__).parents[2]
                           / 'scripts/performance/native-cosim.json').read_text())
    settings.update(codec_sha256='a' * 64, source_sha256='b' * 64)
    config = tmp_path / 'config.json'
    config.write_text(json.dumps(settings))
    frozen = freeze(config, tmp_path / 'frozen.json')
    first = json.loads(frozen.read_text())['schedule'][0]
    artifacts = tmp_path / 'runs'
    artifacts.mkdir()
    observation = dict(first, status='success', boundary='worker',
                       event_engine='python', scientific_equal=True,
                       codec_sha256='a' * 64, source_sha256='b' * 64)
    observation.update(metrics)
    (artifacts / 'trials.jsonl').write_text(json.dumps(observation) + '\n')
    report = audit(frozen, artifacts)
    assert report['invalid_scientific_trials'] == 1
    assert report['performance_accepted'] is False


def test_audit_rejects_duplicate_json_keys(tmp_path):
    source = Path(__file__).parents[2] / 'scripts/performance/native-cosim.json'
    frozen = freeze(source, tmp_path / 'frozen.json')
    artifacts = tmp_path / 'runs'
    artifacts.mkdir()
    (artifacts / 'trials.jsonl').write_text('{"status":"failed","status":"success"}\n')
    with pytest.raises(ValueError, match='duplicate JSON key'):
        audit(frozen, artifacts)


def test_audit_rejects_nonfinite_json_number(tmp_path):
    source = Path(__file__).parents[2] / 'scripts/performance/native-cosim.json'
    frozen = freeze(source, tmp_path / 'frozen.json')
    artifacts = tmp_path / 'runs'
    artifacts.mkdir()
    (artifacts / 'trials.jsonl').write_text('{"wall_seconds":NaN}\n')
    with pytest.raises(ValueError, match='non-finite JSON number'):
        audit(frozen, artifacts)


def test_partial_runner_fails_closed_without_inventing_timings(tmp_path):
    from scripts.performance.native_cosim_runner import run

    root = Path(__file__).resolve().parents[2]
    frozen = freeze(root / 'scripts/performance/native-cosim.json', tmp_path / 'frozen.json')
    artifacts = tmp_path / 'evidence'
    assert run(frozen, artifacts) == 2
    decision = json.loads((artifacts / 'runner-preflight.json').read_text())
    assert decision['status'] == 'blocked'
    assert decision['scheduled_trials'] == 252
    assert decision['observed_trials'] == 0
    assert decision['performance_accepted'] is False
    assert not (artifacts / 'trials.jsonl').exists()
    with pytest.raises(FileExistsError):
        run(frozen, artifacts)


def test_standard_rc_rows_are_exactly_the_approved_matrix():
    assert RC_MATRIX == (
        (4000000, 10000, 1),
        (4000000, 1000, 1),
        (4000000, 100000, 1),
        (4000000, 10000, 0),
        (4000000, 10000, 16),
        (4000000, 1000, 16),
        (8000000, 10000, 1),
    )


def test_schedule_has_one_excluded_warmup_and_five_rotating_orders():
    orders = ('PHN', 'HNP', 'NPH', 'NHP', 'PNH')
    for scenario_index in (0, 1, 7):
        schedule = trial_schedule('rc-dense', scenario_index)
        assert len(schedule) == 18
        assert len([row for row in schedule if row['warmup']]) == 3
        assert [row['arm'] for row in schedule[:3]] == list('PHN')
        ordinary = [row for row in schedule if not row['warmup']]
        assert [''.join(row['arm'] for row in ordinary[index:index + 3])
                for index in range(0, 15, 3)] == [
                    orders[(index + scenario_index) % 5] for index in range(5)
                ]


def test_freeze_is_immutable_and_hashes_exact_policy(tmp_path):
    config = tmp_path / 'config.json'
    output = tmp_path / 'frozen.json'
    config.write_text(json.dumps({
        'schema_version': '1.0',
        'launchers': ['docker', 'podman'],
        'arms': ['P', 'H', 'N'],
        'rc_matrix': [list(row) for row in RC_MATRIX],
        'warmups': 1,
        'ordinary_trials': 5,
        'wall_ratio_limit': 1.05,
        'dense_worker_ratio_limit': 0.80,
        'rss_fraction_limit': 0.05,
        'rss_absolute_allowance_bytes': 4194304,
    }))
    assert freeze(config, output) == output
    assert output.is_file()
    with pytest.raises((FileExistsError, ValueError)):
        freeze(config, output)
    assert json.loads(output.read_text())['config_sha256']
    assert json.loads(output.read_text())['matrix_scope'] == 'partial-rc-only'
    assert json.loads(output.read_text())['full_matrix_qualified'] is False


def test_audit_rejects_missing_and_failed_trial_cells(tmp_path):
    config = tmp_path / 'config.json'
    config.write_text(json.dumps({
        'schema_version': '1.0', 'launchers': ['docker'],
        'arms': ['P', 'H', 'N'], 'rc_matrix': [list(row) for row in RC_MATRIX],
        'warmups': 1, 'ordinary_trials': 5,
        'wall_ratio_limit': 1.05, 'dense_worker_ratio_limit': 0.80,
        'rss_fraction_limit': 0.05,
        'rss_absolute_allowance_bytes': 4194304,
    }))
    frozen = freeze(config, tmp_path / 'frozen.json')
    artifacts = tmp_path / 'artifacts'
    artifacts.mkdir()
    result = audit(frozen, artifacts)
    assert result['performance_accepted'] is False
    assert result['incomplete_cells']
    assert result['full_matrix_qualified'] is False
    assert result['missing_trials'] == result['scheduled_trials']
    assert result['observed_trials'] == 0
    assert result['failed_trials'] == 0


def test_audit_rejects_modified_frozen_configuration(tmp_path):
    config = json.loads((__import__('pathlib').Path(__file__).parents[2]
                         / 'scripts/performance/native-cosim.json').read_text())
    source = tmp_path / 'config.json'
    source.write_text(json.dumps(config))
    frozen = freeze(source, tmp_path / 'frozen.json')
    record = json.loads(frozen.read_text())
    record['config']['rc_matrix'][1][1] = 10000
    frozen.write_text(json.dumps(record))
    with pytest.raises(ValueError, match='RC matrix|config identity'):
        audit(frozen, tmp_path)


def test_freeze_rejects_reduced_workload_matrix(tmp_path):
    from scripts.performance.native_cosim_config import validate_config

    config = {
        'schema_version': '1.0', 'launchers': ['docker', 'podman'],
        'arms': ['P', 'H', 'N'], 'rc_matrix': [list(RC_MATRIX[1])],
        'warmups': 1, 'ordinary_trials': 5,
        'wall_ratio_limit': 1.05, 'dense_worker_ratio_limit': 0.80,
        'rss_fraction_limit': 0.05,
        'rss_absolute_allowance_bytes': 4194304,
    }
    with pytest.raises(ValueError, match='RC matrix'):
        validate_config(config)
    config['rc_matrix'] = [list(row) for row in RC_MATRIX]
    validate_config(config)


def test_audit_rejects_forged_success_without_independent_science(tmp_path):
    config = tmp_path / 'config.json'
    config.write_bytes((Path(__file__).parents[2]
                        / 'scripts/performance/native-cosim.json').read_bytes())
    frozen = freeze(config, tmp_path / 'frozen.json')
    schedule = json.loads(frozen.read_text())['schedule']
    artifacts = tmp_path / 'runs'
    artifacts.mkdir()
    with (artifacts / 'trials.jsonl').open('w') as output:
        for trial in schedule:
            output.write(json.dumps(dict(trial, status='success',
                                         wall_seconds=0.000001,
                                         peak_rss_bytes=1)) + '\n')
    result = audit(frozen, artifacts)
    assert result['performance_accepted'] is False
    assert result['qualification_state'] != 'accepted'
    assert result['missing_trials'] == 0
    assert result['invalid_scientific_trials'] == result['scheduled_trials']


@pytest.mark.parametrize('changed', [
    {'boundary': 'instrumented'},
    {'event_engine': 'rust-native'},
    {'codec_sha256': 'f' * 64},
    {'source_sha256': 'f' * 64},
])
def test_audit_marks_identity_mismatch_as_incomplete(tmp_path, changed):
    config = tmp_path / 'config.json'
    settings = json.loads((Path(__file__).parents[2]
                           / 'scripts/performance/native-cosim.json').read_text())
    settings.update(codec_sha256='a' * 64, source_sha256='b' * 64)
    config.write_text(json.dumps(settings))
    frozen = freeze(config, tmp_path / 'frozen.json')
    first = json.loads(frozen.read_text())['schedule'][0]
    artifacts = tmp_path / 'runs'
    artifacts.mkdir()
    row = dict(first, status='success', boundary='worker',
               event_engine='python', codec_sha256='a' * 64,
               source_sha256='b' * 64, scientific_equal=True)
    row.update(changed)
    (artifacts / 'trials.jsonl').write_text(json.dumps(row) + '\n')
    result = audit(frozen, artifacts)
    assert result['performance_accepted'] is False
    assert result['incomplete_cells']
    assert any(item['reason'] == 'invalid_scientific_evidence'
               for item in result['incomplete_cells'])


def comparison_evidence(tmp_path, *, boundaries=None):
    settings = json.loads((Path(__file__).parents[2]
                           / 'scripts/performance/native-cosim.json').read_text())
    settings.update(launchers=['docker'], codec_sha256='a' * 64, source_sha256='b' * 64)
    if boundaries is not None:
        settings['boundaries'] = boundaries
    config = tmp_path / 'config.json'
    config.write_text(json.dumps(settings))
    frozen = freeze(config, tmp_path / 'frozen.json')
    rows = []
    for trial in json.loads(frozen.read_text())['schedule']:
        rows.append(dict(trial, status='success', boundary=trial.get('boundary', 'worker'),
                         event_engine={'P': 'python', 'H': 'rust-hybrid', 'N': 'rust-native'}[trial['arm']],
                         scientific_equal=True, codec_sha256='a' * 64, source_sha256='b' * 64,
                         wall_seconds=10.0 if trial['arm'] == 'P' else 7.0,
                         peak_rss_bytes=100000000))
    artifacts = tmp_path / 'runs'
    artifacts.mkdir()
    return frozen, artifacts, rows


def save_observations(artifacts, rows):
    (artifacts / 'trials.jsonl').write_text(''.join(json.dumps(row) + '\n' for row in rows))


def test_worker_and_cli_schedules_and_distributions_are_independent(tmp_path):
    frozen, artifacts, rows = comparison_evidence(tmp_path, boundaries=['worker', 'cli'])
    assert len(rows) == 252
    for row in rows:
        if row['boundary'] == 'cli' and row['arm'] == 'N':
            row['wall_seconds'] = 11.0
        if row['warmup']:
            row['wall_seconds'] = 1000.0
    save_observations(artifacts, rows)
    result = audit(frozen, artifacts)
    assert result['missing_trials'] == 0
    cells = result['performance_cells']
    assert len(cells) == 14
    worker = next(cell for cell in cells if cell['boundary'] == 'worker' and cell['workload'] == 'rc-4000000-1000-1')
    cli = next(cell for cell in cells if cell['boundary'] == 'cli' and cell['workload'] == worker['workload'])
    assert worker['native_python_wall_ratio'] == pytest.approx(.7)
    assert worker['wall_ratio_limit'] == .8
    assert worker['passed'] is True
    assert cli['native_python_wall_ratio'] == pytest.approx(1.1)
    assert cli['wall_ratio_limit'] == 1.05
    assert cli['passed'] is False
    assert result['performance_accepted'] is False


@pytest.mark.parametrize('damage', ['failed', 'missing', 'instrumented', 'zero-rss'])
def test_incomplete_cell_never_qualifies_using_successful_subset(tmp_path, damage):
    frozen, artifacts, rows = comparison_evidence(tmp_path)
    target = next(row for row in rows if row['arm'] == 'N' and not row['warmup'])
    if damage == 'missing':
        rows.remove(target)
    elif damage == 'instrumented':
        target['mode'] = 'profiled'
    elif damage == 'zero-rss':
        target['peak_rss_bytes'] = 0
    else:
        target['status'] = 'timeout'
    save_observations(artifacts, rows)
    cell = audit(frozen, artifacts)['performance_cells'][0]
    assert cell['complete'] is False
    assert cell['passed'] is False
    assert cell['native_python_wall_ratio'] is None


def test_rss_gate_uses_concurrent_tree_bytes_and_absolute_allowance(tmp_path):
    frozen, artifacts, rows = comparison_evidence(tmp_path)
    for row in rows:
        row['peak_rss_bytes'] = 1000000 if row['arm'] == 'P' else 5194304
    save_observations(artifacts, rows)
    assert audit(frozen, artifacts)['performance_cells'][0]['rss_passed'] is True
    for row in rows:
        if row['arm'] == 'N':
            row['peak_rss_bytes'] += 1
    save_observations(artifacts, rows)
    assert audit(frozen, artifacts)['performance_cells'][0]['rss_passed'] is False


def test_freeze_rejects_duplicate_config_keys_before_creating_output(tmp_path):
    config = tmp_path / 'config.json'
    raw = (Path(__file__).parents[2] / 'scripts/performance/native-cosim.json').read_text()
    config.write_text(raw.replace('"warmups": 1', '"warmups": 0, "warmups": 1'))
    with pytest.raises(ValueError, match='duplicate JSON key'):
        freeze(config, tmp_path / 'frozen.json')
    assert not (tmp_path / 'frozen.json').exists()


def test_measured_worker_inherits_only_the_requested_supervisor_pipe(tmp_path):
    import os
    import sys
    from scripts.performance.runner import execute

    read, write = os.pipe()
    try:
        command = [sys.executable, '-c',
                   'import os,sys; os.fstat(int(sys.argv[1])); print("pipe-ready")', str(read)]
        measured = execute(command, tmp_path, timeout=5, interval=.01, pass_fds=(read,))
        assert measured['exit_code'] == 0
        assert measured['cleanup_verified'] is True
        assert measured['wall_seconds'] > 0
        assert 'pipe-ready' in (tmp_path / 'process.log').read_text()
    finally:
        os.close(read)
        os.close(write)


def test_rc_preparation_captures_seven_shared_bundles_and_detects_mutation(tmp_path):
    from scripts.performance.native_cosim_execution import prepare_rc_inputs, verify_inventory
    from amsforge.prepared_mixed.prepare import read_prepared_bundle

    prepared = prepare_rc_inputs(tmp_path / 'inputs')
    assert len(prepared['cases']) == 7
    case = prepared['cases']['rc-4000000-1000-16']
    bundle = read_prepared_bundle(Path(case['bundle']))
    assert bundle.job.until_tick == 4000000
    assert bundle.job.probe_plan_bytes is not None
    assert bundle.physical_program is not None
    verify_inventory(prepared['files'])
    Path(case['inputs'], 'source.vams').write_text('changed source')
    with pytest.raises(ValueError, match='identity'):
        verify_inventory(prepared['files'])


def test_rc_trial_preserves_process_failure_for_both_boundaries(tmp_path):
    from scripts.performance.native_cosim_execution import run_rc_trial
    import sys

    # An unavailable runtime is an observation, never a success or a retry.
    execution = dict(python=sys.executable, native_worker=sys.executable,
                     cases={'fixture': dict(inputs=str(tmp_path), bundle=str(tmp_path / 'absent'),
                           scenario=dict(id='fixture', family='mixed', horizon=4, delay=1, probes=0))})
    trial = dict(launcher='docker', workload='fixture', scenario_index=0,
                 arm='P', warmup=False, repeat=1)
    for boundary in ('worker', 'cli'):
        directory = tmp_path / boundary
        directory.mkdir()
        row = run_rc_trial(dict(trial, boundary=boundary), execution, directory)
        assert row['status'] == 'failed'
        assert row['scientific_equal'] is False
        if boundary == 'cli':
            assert row['exit_code'] != 0
        assert row['boundary'] == boundary
        assert (directory / 'trial.json').is_file()
        if boundary == 'cli':
            assert row['command']
            assert (directory / 'process.log').is_file()


def test_execution_freeze_rejects_modified_input_before_any_process_runs(tmp_path):
    frozen, artifacts, rows = comparison_evidence(tmp_path, boundaries=['worker', 'cli'])
    record = json.loads(frozen.read_text())
    input_file = tmp_path / 'captured-input'
    input_file.write_text('changed')
    record['config']['execution'] = dict(files={str(input_file): '0' * 64})
    import hashlib
    record['canonical_config_sha256'] = hashlib.sha256(json.dumps(
        record['config'], sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    frozen.write_text(json.dumps(record))
    from scripts.performance.native_cosim_runner import run
    with pytest.raises(ValueError, match='identity'):
        run(frozen, artifacts)
    assert not (artifacts / 'trials.jsonl').exists()


def test_live_rc_workers_and_cli_have_identical_scientific_outputs(tmp_path):
    import os
    if os.environ.get('AMSFORGE_REQUIRE_NATIVE_RC_RUNNER') != '1':
        pytest.skip('Requires the pinned native/Python/hybrid runtime.')
    from scripts.performance.native_cosim_execution import prepare_rc_inputs, run_rc_trial
    import sys
    execution = prepare_rc_inputs(tmp_path / 'inputs')
    execution.update(python=sys.executable, native_worker=os.environ['AMSFORGE_NATIVE_COSIM_WORKER'])
    results = []
    for boundary in ('worker', 'cli'):
        for arm in ('P', 'H', 'N'):
            directory = tmp_path / f'{boundary}-{arm}'
            directory.mkdir()
            row = run_rc_trial(dict(launcher='docker', workload='rc-4000000-100000-1',
                                   scenario_index=2, arm=arm, warmup=True, repeat=0,
                                   boundary=boundary), execution, directory)
            assert row['status'] == 'success', row
            assert row['semantics']['events'] == 1394
            assert row['resource_samples'] > 0
            results.append(row['scientific_files'])
    assert all(files == results[0] for files in results)


@pytest.mark.parametrize('field,value', [('warmup', 1), ('repeat', True), ('scenario_index', False)])
def test_audit_rejects_boolean_integer_aliases_in_trial_identity(tmp_path, field, value):
    frozen, artifacts, rows = comparison_evidence(tmp_path)
    rows[0][field] = value
    save_observations(artifacts, rows)
    with pytest.raises(ValueError, match='trial identity'):
        audit(frozen, artifacts)


def test_audit_rejects_engine_disagreement_in_retained_scientific_bytes(tmp_path):
    frozen, artifacts, rows = comparison_evidence(tmp_path)
    for row in rows:
        row['scientific_files'] = {'events.ndjson': 'a' * 64}
    rows[2]['scientific_files']['events.ndjson'] = 'b' * 64
    save_observations(artifacts, rows)
    result = audit(frozen, artifacts)
    assert result['performance_cells'][0]['complete'] is False
    assert result['invalid_scientific_trials'] > 0
    assert any(row['reason'] == 'scientific_output_mismatch' for row in result['incomplete_cells'])


def test_executable_audit_requires_retained_trials_instead_of_success_flags(tmp_path):
    frozen, artifacts, rows = comparison_evidence(tmp_path, boundaries=['worker', 'cli'])
    record = json.loads(frozen.read_text())
    record['config']['execution'] = dict(files={}, cases={})
    import hashlib
    record['canonical_config_sha256'] = hashlib.sha256(json.dumps(
        record['config'], sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    frozen.write_text(json.dumps(record))
    save_observations(artifacts, rows)
    result = audit(frozen, artifacts)
    assert result['invalid_scientific_trials'] == 252
    assert all(cell['complete'] is False for cell in result['performance_cells'])


def test_cleanup_failure_is_retained_and_stops_the_schedule(tmp_path, monkeypatch):
    from scripts.performance import native_cosim_runner as runner
    from scripts.performance import native_cosim_execution as execution
    from scripts.performance import runner as monitor
    import sys
    cases = {f'rc-{h}-{d}-{p}': dict(inputs=str(tmp_path), scenario=dict(
        id=f'rc-{h}-{d}-{p}', family='mixed', horizon=h, delay=d, probes=p))
             for h, d, p in RC_MATRIX}
    def unsafe(*args, **kwargs):
        raise monitor.CleanupError('owned process may still be alive')
    monkeypatch.setattr(monitor, 'execute', unsafe)
    trial = dict(launcher='docker', workload='rc-4000000-10000-1', scenario_index=0, arm='P',
                 warmup=True, repeat=0, boundary='cli')
    config = dict(execution=dict(files={}, cases=cases, python=sys.executable, launcher='docker'),
                  boundaries=['worker', 'cli'], launchers=['docker'],
                  codec_sha256='a' * 64, source_sha256='b' * 64)
    assert runner._execute_rc(dict(config=config, schedule=[trial, dict(trial, arm='H')]), tmp_path) == 2
    rows = [json.loads(line) for line in (tmp_path / 'trials.jsonl').read_text().splitlines()]
    assert len(rows) == 1
    assert rows[0]['status'] == 'supervision_failure'
    assert 'owned process' in rows[0]['error']
    assert not (tmp_path / 'trial-0001').exists()


def test_openvaf_path_substitution_is_refused_before_measurement(tmp_path, monkeypatch):
    from scripts.performance.native_cosim_execution import verify_environment
    original, replacement = tmp_path / 'original', tmp_path / 'replacement'
    for folder, body in ((original, '#!/bin/sh\nexit 0\n'), (replacement, '#!/bin/sh\nexit 1\n')):
        folder.mkdir()
        (folder / 'openvaf').write_text(body)
        (folder / 'openvaf').chmod(0o755)
    monkeypatch.setenv('PATH', str(replacement))
    execution = dict(openvaf=str(original / 'openvaf'), environment={'PATH': str(replacement)})
    with pytest.raises(ValueError, match='OpenVAF'):
        verify_environment(execution)


def test_worker_validation_has_a_separate_budget_from_measured_execution(monkeypatch):
    from scripts.performance.native_cosim_execution import validation_outcome
    import scripts.performance.native_cosim_execution as execution
    monkeypatch.setattr(execution.time, 'monotonic', lambda: 1000.)
    measured = dict(exit_code=0, timed_out=False, cancelled=False, cleanup_verified=True,
                    descendant_failure=False, wall_seconds=89.)
    outcome = validation_outcome(measured)
    assert outcome.wall_seconds == 89.
    assert outcome.deadline_monotonic > 1002.
    with pytest.raises(ValueError, match='budget'):
        validation_outcome(dict(measured, wall_seconds=91.))


@pytest.mark.parametrize('damage', [dict(exit_code=1), dict(timed_out=True), dict(cancelled=True),
                                  dict(cleanup_verified=False), dict(descendant_failure=True)])
def test_audit_rejects_process_evidence_contradicting_success(tmp_path, damage):
    frozen, artifacts, rows = comparison_evidence(tmp_path)
    for row in rows:
        row['process'] = dict(exit_code=0, timed_out=False, cancelled=False,
                              cleanup_verified=True, descendant_failure=False)
    rows[0]['process'].update(damage)
    save_observations(artifacts, rows)
    result = audit(frozen, artifacts)
    assert result['performance_cells'][0]['complete'] is False
    assert result['performance_cells'][0]['native_python_wall_ratio'] is None


def test_frozen_execution_cannot_substitute_a_shorter_scenario(tmp_path):
    from scripts.performance.native_cosim_config import validate_execution_cases
    cases = {f'rc-{horizon}-{delay}-{probes}': dict(
        scenario=dict(id=f'rc-{horizon}-{delay}-{probes}', family='mixed',
                      horizon=horizon, delay=delay, probes=probes))
             for horizon, delay, probes in RC_MATRIX}
    validate_execution_cases(dict(cases=cases))
    cases['rc-4000000-1000-1']['scenario']['horizon'] = 4
    with pytest.raises(ValueError, match='scenario'):
        validate_execution_cases(dict(cases=cases))


def test_protocol_deviation_prevents_performance_qualification_even_with_complete_data(tmp_path):
    frozen, artifacts, rows = comparison_evidence(tmp_path, boundaries=['worker', 'cli'])
    save_observations(artifacts, rows)
    (artifacts / 'protocol-deviation.json').write_text(json.dumps(dict(
        schema_version='1.0', status='invalid-protocol', reason='concurrent tests during ordinary measurements')))
    result = audit(frozen, artifacts)
    assert result['qualification_state'] == 'invalid-protocol'
    assert result['performance_accepted'] is False
    assert result['rc_performance_passed'] is False
    assert result['observed_trials'] == 252
    assert result['missing_trials'] == 0
    assert all(cell['passed'] is False and cell['native_python_wall_ratio'] is None
               for cell in result['performance_cells'])


def test_runner_cannot_resume_a_protocol_invalid_experiment(tmp_path):
    from scripts.performance.native_cosim_runner import run
    frozen, artifacts, _ = comparison_evidence(tmp_path, boundaries=['worker', 'cli'])
    record = json.loads(frozen.read_text())
    record['config']['execution'] = dict(files={str(tmp_path / 'absent'): '0' * 64})
    import hashlib
    record['canonical_config_sha256'] = hashlib.sha256(json.dumps(
        record['config'], sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    frozen.write_text(json.dumps(record))
    (artifacts / 'protocol-deviation.json').write_text(json.dumps(dict(
        schema_version='1.0', status='invalid-protocol', reason='measurement protocol violation')))
    assert run(frozen, artifacts) == 2
    assert not (artifacts / 'trials.jsonl').exists()
    assert not (artifacts / 'runner-preflight.json').exists()
