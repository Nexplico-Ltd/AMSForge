# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
from dataclasses import asdict

import pytest


def config():
    return {'schema_version': '1.0', 'scenarios': [dict(id='event-center', family='event', horizon=100, delay=10, probes=1)]}


def test_config_defaults():
    from amsforge.performance.codec import parse_config
    result = parse_config(json.dumps(config()).encode())
    assert (result.warmups, result.repetitions, result.sample_interval_seconds) == (1, 5, .01)


@pytest.mark.parametrize('patch', [{'repetitions': True}, {'repetitions': 0}, {'warmups': -1},
                                 {'unknown': 1}, {'timeout_seconds': float('nan')},
                                 {'sample_interval_seconds': 0}])
def test_strict_json(patch):
    from amsforge.performance.codec import parse_config
    with pytest.raises(ValueError):
        parse_config(json.dumps(config() | patch).encode())


def test_duplicate_keys():
    from amsforge.performance.codec import parse_config
    with pytest.raises(ValueError):
        parse_config(b'{"schema_version":"1.0","schema_version":"1.0","scenarios":[]}')


@pytest.mark.parametrize('namespace', ['/tmp/out', '../out', 'a/../../out', 'a\x00b', ''])
def test_request_namespace(namespace):
    from amsforge.performance.codec import parse_request
    with pytest.raises(ValueError):
        parse_request(json.dumps(dict(schema_version='1.0', mode='instrumented', trial_id='one', namespace=namespace)).encode())


def test_trial_roundtrip():
    from amsforge.performance.codec import decode_trial, encode_trial
    from amsforge.performance.model import Metric, TrialRecord
    trial = TrialRecord('one', 'event-center', 'ordinary', 0, False, 'success', 0,
                        {'zero': Metric(0, 'bytes', 'stat', 'simulation', 'available'),
                         'missing': Metric(None, 'seconds', 'procfs', 'tree', 'unavailable', 'not observed')}, {}, {})
    assert decode_trial(encode_trial(trial)) == trial
    document = asdict(trial)
    document['schema_version'] = '1.0'
    document['metrics']['missing']['availability'] = 'available'
    with pytest.raises(ValueError):
        decode_trial(json.dumps(document).encode())


@pytest.mark.parametrize('patch', [{'mode': 'fake'}, {'trial_id': '../escape'}, {'namespace': 'a/./b'}, {'extra': True}])
def test_request_rejects_invalid_content(patch):
    from amsforge.performance.codec import parse_request
    data = dict(schema_version='1.0', mode='instrumented', trial_id='one', namespace='telemetry') | patch
    with pytest.raises(ValueError):
        parse_request(json.dumps(data).encode())


def test_large_exact_integer_horizon_is_not_converted_to_float():
    from amsforge.performance.codec import parse_config
    data = config()
    data['scenarios'][0]['horizon'] = 10**400
    assert parse_config(json.dumps(data).encode()).scenarios[0].horizon == 10**400
