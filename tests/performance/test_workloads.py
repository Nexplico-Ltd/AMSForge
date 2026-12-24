# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
from dataclasses import replace
from pathlib import Path

import pytest

from amsforge.performance.model import Scenario


def test_materialization_is_deterministic(tmp_path):
    from scripts.performance.workloads import materialize
    scenario = Scenario('event', 'event', 20, 10, 1)
    assert materialize(scenario, tmp_path/'a') == materialize(scenario, tmp_path/'b')


def test_independent_axes(tmp_path):
    from amsforge.performance.codec import parse_config
    from scripts.performance.workloads import materialize
    scenarios = parse_config(Path('scripts/performance/baseline.json').read_bytes()).scenarios
    assert len(scenarios) == 14
    center = next(s for s in scenarios if s.id == 'event-center')
    for count in (0, 1, 16):
        folder = tmp_path/str(count)
        materialize(replace(center, probes=count), folder)
        assert (folder/'source.vams').read_bytes() == (tmp_path/'0'/'source.vams').read_bytes()
        assert (folder/'source.vams').read_text().count('integer x') == 32


def test_event_oracle(tmp_path):
    from amsforge.cli import main
    from scripts.performance.workloads import materialize, prepare_probes, simulation_argv, check_semantics
    scenario = Scenario('event', 'event', 20, 10, 1)
    materialize(scenario, tmp_path/'inputs')
    prepare_probes(scenario, tmp_path/'inputs')
    assert main(simulation_argv(scenario, tmp_path/'inputs', tmp_path/'run')) == 0
    result = check_semantics(scenario, tmp_path/'run')
    assert result['recurrences'] == 3
    assert result['assignments'] == 192
    assignments = tmp_path/'run'/'assignments.ndjson'
    rows = assignments.read_text().splitlines()
    assignments.write_text('\n'.join(rows[:-1])+'\n')
    with pytest.raises(ValueError, match='assignment'):
        check_semantics(scenario, tmp_path/'run')


def test_mixed_has_feedback(tmp_path):
    from scripts.performance.workloads import check_semantics
    scenario = Scenario('mixed', 'mixed', 2000000, 10000, 0)
    with pytest.raises((ValueError, OSError)):
        check_semantics(scenario, tmp_path)


def test_unsupported_selection_fails(tmp_path):
    from scripts.performance.workloads import materialize
    with pytest.raises(ValueError):
        materialize(Scenario('bad', 'event', 10, 1, 33), tmp_path/'bad')


def test_feedback_oracle_uses_saved_operation_names():
    from scripts.performance.workloads import check_feedback
    rows = [dict(operation='a2d-commit', value=0), dict(operation='d2a-apply', value=0.),
            dict(operation='a2d-commit', value=1), dict(operation='d2a-apply', value=-1.8)]
    assert check_feedback(iter(rows)) == {'a2d_values': [0, 1], 'd2a_values': [-1.8, 0.]}


def test_rc_waveform_oracle_rejects_wrong_or_missing_voltage():
    import math
    from scripts.performance.workloads import check_rc_waveform
    # Independent closed-form solution after a 1 us ramp, tau = 0.5 ms.
    at_rise = 1e6*(1e-6 - .0005*(1-math.exp(-1e-6/.0005)))
    expected = 1+(at_rise-1)*math.exp(-(.001-1e-6)/.0005)
    samples = [dict(time={'numerator':1,'denominator':1000}, voltages={'v(out)':expected})]
    assert check_rc_waveform(iter(samples), iter(()))['checked_samples'] == 1
    samples[0]['voltages']['v(out)'] += .01
    with pytest.raises(ValueError, match='RC waveform'):
        check_rc_waveform(iter(samples), iter(()))
    with pytest.raises(ValueError, match='voltage'):
        check_rc_waveform(iter([dict(time={'numerator':0,'denominator':1}, voltages={})]), iter(()))


@pytest.mark.parametrize('damage', ['state', 'time', 'order'])
def test_event_oracle_rejects_state_time_and_order_corruption(tmp_path, damage):
    from amsforge.cli import main
    from scripts.performance.workloads import materialize, simulation_argv, check_semantics
    scenario = Scenario('event', 'event', 20, 10, 0)
    materialize(scenario, tmp_path/'inputs')
    assert main(simulation_argv(scenario, tmp_path/'inputs', tmp_path/'run')) == 0
    if damage == 'state':
        path = tmp_path/'run/state.json'
        data = json.loads(path.read_bytes())
        data['declarations'][0]['value'] = 999
        path.write_text(json.dumps(data))
    else:
        path = tmp_path/'run/assignments.ndjson'
        data = [json.loads(line) for line in path.read_text().splitlines()]
        if damage == 'time': data[0]['tick'] = 1
        else: data[0], data[1] = data[1], data[0]
        path.write_text(''.join(json.dumps(row)+'\n' for row in data))
    with pytest.raises(ValueError):
        check_semantics(scenario, tmp_path/'run')
