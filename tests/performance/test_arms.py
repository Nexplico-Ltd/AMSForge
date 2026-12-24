# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Arm definitions and the interleaved benchmark schedule."""
import json

import pytest

from amsforge.performance.codec import parse_config
from amsforge.performance.model import BenchmarkConfig, Scenario
from scripts.performance.arms import Arm, interleaved_schedule, parse_arms


def arms_json(*arms, **extra):
    return json.dumps({'schema_version': '1.0', 'arms': list(arms), **extra}).encode()


def arm(label, engine='python', pythonpath=None, **extra):
    return {'label': label, 'pythonpath': pythonpath, 'event_engine': engine, **extra}


def test_valid_arms_parse():
    arms = parse_arms(arms_json(arm('control'), arm('candidate', 'rust', '/tmp/current')))
    assert arms == (Arm('control', None, 'python'), Arm('candidate', '/tmp/current', 'rust'))


@pytest.mark.parametrize('data', [
    arms_json(arm('same'), arm('same')),
    arms_json(arm('only')),
    arms_json(arm('a'), arm('b'), arm('c')),
    arms_json(arm('a'), arm('b', 'go')),
    arms_json(arm('a'), arm('b', pythonpath='relative/path')),
    arms_json(arm('a'), arm('b', extra=1)),
    arms_json(arm('a'), arm('Bad Label')),
    arms_json(arm('a'), arm('b'), unknown=True),
    b'not json',
])
def test_malformed_arms_are_rejected(data):
    with pytest.raises(ValueError):
        parse_arms(data)


def scenario(identifier='event-center'):
    return Scenario(id=identifier, family='event', horizon=100, delay=10, probes=1)


def test_schedule_alternates_and_ends_with_diagnostic_modes():
    arms = (Arm('control', None, 'python'), Arm('candidate', None, 'rust'))
    config = BenchmarkConfig((scenario(),), warmups=1, repetitions=3)
    expected = [('ordinary', 0, True, 0), ('ordinary', 0, True, 1),
                ('ordinary', 0, False, 0), ('ordinary', 0, False, 1),
                ('ordinary', 1, False, 1), ('ordinary', 1, False, 0),
                ('ordinary', 2, False, 0), ('ordinary', 2, False, 1),
                ('instrumented', 0, False, 0), ('instrumented', 0, False, 1),
                ('profiled', 0, False, 0), ('profiled', 0, False, 1)]
    got = [(mode, repetition, warmup, index) for _, mode, repetition, warmup, index in interleaved_schedule(config, arms)]
    assert got == expected


def test_fifteen_repetition_schedule_counts_and_balance():
    config = parse_config(open('scripts/performance/event-compat-adr031.json', 'rb').read())
    arms = (Arm('control', None, 'python'), Arm('candidate', None, 'rust'))
    rows = interleaved_schedule(config, arms)
    assert len(rows) == len(config.scenarios)*2*(1 + 15 + 2)
    first = [index for scen, mode, rep, warm, index in rows if scen.id == config.scenarios[0].id and mode == 'ordinary' and not warm][::2]
    assert first.count(0) in (8, 7) and first.count(1) in (7, 8)
