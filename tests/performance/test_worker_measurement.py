# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from dataclasses import replace
import json
import pstats

import pytest

from amsforge.performance.model import MeasurementRequest, Scenario
from amsforge.project_job_protocol import read_job_bundle, write_job_bundle
from tests.backend.test_project_job_protocol import captured


def test_old_job_bytes_unchanged(tmp_path):
    _, _, job = captured(tmp_path)
    before = write_job_bundle(tmp_path/'before', job).read_bytes()
    after = write_job_bundle(tmp_path/'after', replace(job, measurement_request=None)).read_bytes()
    assert before == after


@pytest.mark.parametrize('recording', [False, True])
def test_measurement_bundle_roundtrip_with_and_without_recording(tmp_path, recording):
    _, _, job = captured(tmp_path)
    job = replace(job, measurement_request=MeasurementRequest('instrumented', 'one'),
                  probe_plan_bytes=b'plan' if recording else None,
                  recording_policy_bytes=b'policy' if recording else None)
    path = write_job_bundle(tmp_path/'bundle', job)
    assert json.loads(path.read_bytes())['schema_version'] == '1.3'
    assert read_job_bundle(path) == job


def test_reject_unknown_mode_path_and_digest(tmp_path):
    _, _, job = captured(tmp_path)
    job = replace(job, measurement_request=MeasurementRequest('instrumented', 'one'))
    path = write_job_bundle(tmp_path/'bundle', job)
    data = json.loads(path.read_bytes())
    data['measurement']['request']['mode'] = 'unknown'
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        read_job_bundle(path)


def test_worker_profile_contains_dispatch(tmp_path):
    from amsforge.cli import main
    from amsforge.performance.worker import run_measured_worker, validate_worker_measurement
    from scripts.performance.workloads import materialize, simulation_argv
    scenario = Scenario('event', 'event', 10, 10, 0)
    materialize(scenario, tmp_path/'inputs')
    request = MeasurementRequest('profiled', 'one')
    assert run_measured_worker(request, tmp_path/'measurement',
        lambda: main([*simulation_argv(scenario, tmp_path/'inputs', tmp_path/'run'), '--event-engine', 'python'])) == 0
    _, _, job = captured(tmp_path)
    job = replace(job, measurement_request=request)
    paths = validate_worker_measurement(job, tmp_path)
    assert any(p.name == 'metrics.json' for p in paths)
    metadata = json.loads((tmp_path/'measurement/metrics.json').read_bytes())
    assert 'thread attribution is not guaranteed' in metadata['callback_profile_coverage']
    profile = pstats.Stats(str(tmp_path/'measurement/profile.pstats'))
    assert any(key[2] == '_dispatch' for key in profile.stats)


@pytest.mark.parametrize('damage', ['missing', 'identity', 'digest', 'path'])
def test_missing_or_tampered_telemetry_fails_measurement(tmp_path, damage):
    from amsforge.performance.worker import run_measured_worker, validate_worker_measurement
    _, _, job = captured(tmp_path)
    request = MeasurementRequest('instrumented', 'one')
    job = replace(job, measurement_request=request)
    directory = tmp_path/'measurement'
    if damage != 'missing':
        run_measured_worker(request, directory, lambda: 0)
        index = json.loads((directory/'index.json').read_bytes())
        if damage == 'identity': index['trial_id'] = 'another'
        if damage == 'digest': (directory/'metrics.json').write_text('{}')
        if damage == 'path': index['artifacts']['../escape'] = '0'*64
        (directory/'index.json').write_text(json.dumps(index))
    with pytest.raises((ValueError, OSError)):
        validate_worker_measurement(job, tmp_path)


def test_profile_failure_preserves_runtime_failure(tmp_path):
    from amsforge.performance.worker import run_measured_worker
    def fail():
        raise RuntimeError('runtime failure')
    with pytest.raises(RuntimeError, match='runtime failure'):
        run_measured_worker(MeasurementRequest('profiled', 'one'), tmp_path/'measurement', fail)


def test_nested_profiled_measurement_pauses_and_resumes_parent_profile(tmp_path):
    from amsforge.performance.worker import run_measured_worker,validate_measurement
    outer=MeasurementRequest('profiled','outer')
    inner=MeasurementRequest('profiled','inner')
    nested_dir=tmp_path/'nested'
    def invoke_nested():
        return run_measured_worker(inner,nested_dir,lambda:sum(range(1000)))
    assert run_measured_worker(outer,tmp_path/'outer',invoke_nested)==sum(range(1000))
    assert validate_measurement(inner,nested_dir)
    assert validate_measurement(outer,tmp_path/'outer')
    assert pstats.Stats(str(nested_dir/'profile.pstats')).total_calls>0


@pytest.mark.parametrize('mode', ['instrumented', 'profiled'])
def test_measurement_toggle_preserves_artifacts(tmp_path, mode):
    from amsforge.cli import main
    from amsforge.performance.worker import run_measured_worker
    from scripts.performance.workloads import materialize, prepare_probes, simulation_argv
    scenario = Scenario('event', 'event', 20, 10, 1)
    materialize(scenario, tmp_path/'inputs')
    prepare_probes(scenario, tmp_path/'inputs')
    assert main([*simulation_argv(scenario, tmp_path/'inputs', tmp_path/'ordinary'), '--event-engine', 'python']) == 0
    assert run_measured_worker(MeasurementRequest(mode, 'one'), tmp_path/'measurement',
        lambda: main([*simulation_argv(scenario, tmp_path/'inputs', tmp_path/'measured'), '--event-engine', 'python'])) == 0
    for name in ('model.ir.json', 'origin-map.json', 'events.ndjson', 'assignments.ndjson', 'state.json',
                 'probe-recording.json', 'probe-observations.ndjson.gz'):
        assert (tmp_path/'ordinary'/name).read_bytes() == (tmp_path/'measured'/name).read_bytes()
    from amsforge.performance.worker import validate_measurement
    validate_measurement(MeasurementRequest(mode, 'one'), tmp_path/'measurement')
    metrics = json.loads((tmp_path/'measurement/metrics.json').read_bytes())
    for name, count in [('trace.finish', 2), ('trace.fsync', 2), ('recording.fsync', 1)]:
        assert metrics['counters'][name] == count
        assert metrics['timers'][name]['calls'] == count
