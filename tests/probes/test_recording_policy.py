# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import itertools
import json
from fractions import Fraction

import pytest


def parse(data):
    from amsforge.probes.recording.policy import parse_recording_policy
    return parse_recording_policy(json.dumps(data).encode(), format='json', source_path='policy.json')


def test_decimal_grid_is_exact_and_lazy():
    from amsforge.probes.recording.policy import iter_requested_times
    policy = parse({'schema_version': '1.0', 'accepted_analog_samples': False,
                    'requested_grid': {'start': '0', 'step': '0.1', 'stop': '0.3'}})
    assert tuple(iter_requested_times(policy, horizon=Fraction(1))) == (
        Fraction(0), Fraction(1, 10), Fraction(1, 5), Fraction(3, 10))
    large = parse({'schema_version': '1.0', 'accepted_analog_samples': True,
                   'requested_grid': {'start': '0', 'step': '0.1', 'stop': '1000000000'}})
    times = iter_requested_times(large, horizon=Fraction(10**9))
    assert iter(times) is times
    assert tuple(itertools.islice(times, 3)) == (Fraction(0), Fraction(1, 10), Fraction(1, 5))
    assert tuple(iter_requested_times(policy, horizon=Fraction(3, 10))) == (
        Fraction(0), Fraction(1, 10), Fraction(1, 5), Fraction(3, 10))


@pytest.mark.parametrize('change', [
    {'schema_version': '2.0'}, {'accepted_analog_samples': 1}, {'extra': 0},
    {'requested_times': [0.1]}, {'requested_times': [True]},
    {'requested_times': ['0.1', '0.1']}, {'requested_times': ['0.2', '0.1']},
    {'requested_times': ['-1']}, {'requested_times': ['NaN']},
    {'requested_grid': {'start': '0', 'step': '0', 'stop': '1'}},
    {'requested_grid': {'start': '1', 'step': '0.1', 'stop': '0'}},
    {'requested_times': ['0'], 'requested_grid': {'start': '0', 'step': '1', 'stop': '1'}},
])
def test_policy_rejects_ambiguous_inputs(change):
    from amsforge.probes.recording.model import RecordingError
    with pytest.raises(RecordingError):
        parse({'schema_version': '1.0', 'accepted_analog_samples': False, **change})


@pytest.mark.parametrize('content, format', [
    (b'{"schema_version":"1.0","accepted_analog_samples":false,"accepted_analog_samples":true}', 'json'),
    (b'!!python/object:builtins.object {}', 'yaml'),
    (b'&a [*a]', 'yaml'), (b'\xff', 'json'),
    (b'[' * 140 + b'0' + b']' * 140, 'json'),
])
def test_policy_rejects_unsafe_documents(content, format):
    from amsforge.probes.recording.model import RecordingError
    from amsforge.probes.recording.policy import parse_recording_policy
    with pytest.raises(RecordingError) as error:
        parse_recording_policy(content, format=format, source_path='policy')
    assert error.value.span.path == 'policy'


def test_horizon_is_validated_before_iteration():
    from amsforge.probes.recording.model import RecordingError
    from amsforge.probes.recording.policy import iter_requested_times
    policy = parse({'schema_version': '1.0', 'accepted_analog_samples': False,
                    'requested_times': ['0', '1.1']})
    with pytest.raises(RecordingError):
        iter_requested_times(policy, horizon=Fraction(1))


def test_yaml_json_policy_equivalence():
    from amsforge.probes.recording.policy import parse_recording_policy
    policy = parse({'schema_version': '1.0', 'accepted_analog_samples': False,
                    'requested_times': ['0', '0.125']})
    yaml = parse_recording_policy(b'schema_version: "1.0"\naccepted_analog_samples: false\nrequested_times: ["0", "0.125"]\n',
                                 format='yaml', source_path='policy.yaml')
    assert yaml == policy
