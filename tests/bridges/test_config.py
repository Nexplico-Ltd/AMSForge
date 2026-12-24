# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
from fractions import Fraction
import pytest


def configuration():
    return {'schema_version': '1.0', 'module': 'feedback', 'bridges': {
        'a2d': [{'id': 'sense', 'target': 'sense', 'channel': 'sense',
                 'quantity': 'voltage', 'threshold': .9, 'hysteresis': .04,
                 'edge_direction': 'both', 'encoding': 'binary'}],
        'd2a': [{'id': 'drive', 'source': 'sense', 'channel': 'drive',
                 'quantity': 'voltage', 'value_map': [[0, 0.0], [1, -1.8]],
                 'update': 'ideal'}]},
        'runtime': {'tick_period_seconds': {'numerator': 1, 'denominator': 1000000000}},
        'backends': {'ngspice': {
            'a2d': [{'channel': 'sense', 'node': 'out'}],
            'd2a': [{'channel': 'drive', 'source_name': 'Vdrive', 'source_kind': 'voltage'}],
            'max_step_seconds': {'numerator': 1, 'denominator': 100000},
            'wall_timeout_seconds': 30}}}


def test_round_trip_configuration():
    from amsforge.bridges.config import parse_bridge_config, render_bridge_config
    config = parse_bridge_config(json.dumps(configuration()), 'bridges.json')
    assert config.module == 'feedback'
    assert config.tick_period_seconds == Fraction(1, 1000000000)
    assert config.event_time_tolerance_seconds == 0
    assert config.max_same_time_iterations == 100
    assert config.max_events_per_time == 10000
    rendered = render_bridge_config(config)
    assert rendered.endswith('\n')
    assert render_bridge_config(parse_bridge_config(rendered, 'bridges.json')) == rendered


def test_duplicate_nested_key():
    from amsforge.bridges.config import parse_bridge_config, BridgeConfigError
    text = json.dumps(configuration()).replace('"threshold": 0.9', '"threshold": 0.9, "threshold": 1')
    with pytest.raises(BridgeConfigError) as caught:
        parse_bridge_config(text, 'bridges.json')
    assert caught.value.path == 'bridges.json'
    assert 'threshold' in caught.value.pointer


@pytest.mark.parametrize('change', [
    lambda d: d.update(schema_version='2.0'),
    lambda d: d.update(unknown=1),
    lambda d: d['runtime']['tick_period_seconds'].update(numerator=True),
    lambda d: d['runtime']['tick_period_seconds'].update(denominator=0),
    lambda d: d['runtime']['tick_period_seconds'].update(numerator=0),
    lambda d: d['runtime'].update(max_events_per_time=True),
    lambda d: d['bridges']['a2d'][0].update(hysteresis=-1),
    lambda d: d['bridges']['a2d'][0].update(threshold=float('nan')),
    lambda d: d['bridges']['a2d'][0].update(encoding='four-state'),
    lambda d: d['bridges']['d2a'][0].update(update='slew'),
    lambda d: d['bridges']['d2a'][0].update(value_map=[[0, 0], [0.0, 1]]),
    lambda d: d['backends']['ngspice']['a2d'][0].update(channel='unused'),
    lambda d: d['backends']['ngspice']['d2a'][0].update(source_kind='current'),
    lambda d: d['bridges']['d2a'][0].update(id='sense'),
])
def test_invalid_configuration(change):
    from amsforge.bridges.config import parse_bridge_config, BridgeConfigError
    data = configuration()
    change(data)
    with pytest.raises(BridgeConfigError) as caught:
        parse_bridge_config(json.dumps(data), 'bridges.json')
    assert caught.value.path == 'bridges.json'
    assert caught.value.pointer.startswith('/')


def test_invalid_utf8(tmp_path):
    from amsforge.bridges.config import read_bridge_config, BridgeConfigError
    path = tmp_path / 'bad.json'
    path.write_bytes(b'\xff')
    with pytest.raises(BridgeConfigError):
        read_bridge_config(path)


def test_duplicate_a2d_channel_is_rejected():
    from amsforge.bridges.config import parse_bridge_config, BridgeConfigError
    data = configuration()
    extra = dict(data['bridges']['a2d'][0], id='second', target='second')
    data['bridges']['a2d'].append(extra)
    with pytest.raises(BridgeConfigError) as caught:
        parse_bridge_config(json.dumps(data), 'bridges.json')
    assert '/bridges/a2d/1/channel' in caught.value.pointer
