# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Strict, source-aware reader for explicit bridge configuration."""
from fractions import Fraction
import json
import math
from pathlib import Path
from amsforge.bridges.model import BackendEndpoint, BridgeConfiguration, BridgeSpec, CrossEndpoint


class BridgeConfigError(ValueError):
    def __init__(self, path: str, pointer: str, message: str):
        self.path, self.pointer = path, pointer
        super().__init__(f'{path}:{pointer}: {message}')


class _Pairs(list):
    pass


def parse_bridge_config(text: str, source_path: str) -> BridgeConfiguration:
    def fail(pointer, message):
        raise BridgeConfigError(source_path, pointer or '/', message)

    def unpack(value, pointer=''):
        if isinstance(value, _Pairs):
            result = {}
            for key, item in value:
                child = pointer + '/' + key.replace('~', '~0').replace('/', '~1')
                if key in result:
                    fail(child, 'duplicate JSON key')
                result[key] = unpack(item, child)
            return result
        if isinstance(value, list):
            return [unpack(item, f'{pointer}/{i}') for i, item in enumerate(value)]
        return value

    try:
        data = unpack(json.loads(text, object_pairs_hook=_Pairs))
    except (json.JSONDecodeError, RecursionError) as exc:
        fail('/', f'invalid JSON: {exc}')

    def obj(value, pointer, required, optional=()):
        if not isinstance(value, dict):
            fail(pointer, 'expected object')
        for key in value:
            if key not in (*required, *optional):
                fail(pointer + '/' + key, 'unknown field')
        for key in required:
            if key not in value:
                fail(pointer + '/' + key, 'missing field')
        return value

    def string(value, pointer):
        if not isinstance(value, str) or not value.strip():
            fail(pointer, 'expected nonempty string')
        try:
            value.encode('utf-8')
        except UnicodeError:
            fail(pointer, 'invalid UTF-8 string')
        return value

    def number(value, pointer):
        try:
            valid = type(value) in (int, float) and math.isfinite(value)
        except OverflowError:
            valid = False
        if not valid:
            fail(pointer, 'expected finite number')
        return value

    def positive_int(value, pointer):
        if type(value) is not int or value <= 0:
            fail(pointer, 'expected positive integer')
        return value

    def time(value, pointer, positive):
        obj(value, pointer, ('numerator', 'denominator'))
        n, d = value['numerator'], value['denominator']
        if type(n) is not int or n < 0 or (positive and n == 0):
            fail(pointer + '/numerator', 'invalid time numerator')
        positive_int(d, pointer + '/denominator')
        return Fraction(n, d)

    def sequence(value, pointer):
        if not isinstance(value, list):
            fail(pointer, 'expected array')
        return value

    obj(data, '', ('schema_version', 'module', 'bridges', 'runtime', 'backends'))
    if data['schema_version'] not in ('1.0','1.1'):
        fail('/schema_version', 'unsupported configuration version')
    module = string(data['module'], '/module')
    directions = ('a2d','d2a','sampled_real') if data['schema_version']=='1.1' else ('a2d','d2a')
    groups = obj(data['bridges'], '/bridges', directions)
    bridges, ids, targets, channels = [], set(), set(), set()
    a2d_channels = set()
    for direction in directions:
        for i, record in enumerate(sequence(groups[direction], '/bridges/' + direction)):
            pointer = f'/bridges/{direction}/{i}'
            if direction == 'sampled_real':
                obj(record,pointer,('id','target','channel','quantity','encoding','sample'))
                for key in ('id','target','channel'):
                    string(record[key],pointer+'/'+key)
                if record['id'] in ids:
                    fail(pointer+'/id','duplicate bridge ID')
                if record['target'] in targets:
                    fail(pointer+'/target','duplicate external owner')
                if record['channel'] in a2d_channels or record['channel'] in channels:
                    fail(pointer+'/channel','duplicate bridge channel')
                if record['quantity']!='voltage' or record['encoding']!='real' or record['sample']!='arrival_snapshot':
                    fail(pointer,'unsupported sampled-real contract')
                ids.add(record['id']); targets.add(record['target']); a2d_channels.add(record['channel'])
                bridges.append(BridgeSpec(record['id'],direction,record['target'],record['channel'],
                                         'voltage',config_path=source_path,pointer=pointer))
                continue
            fields = ('id', 'channel', 'quantity') + (
                ('target', 'threshold', 'hysteresis', 'edge_direction', 'encoding')
                if direction == 'a2d' else ('source', 'value_map', 'update'))
            obj(record, pointer, fields)
            for key in ('id', 'channel', 'target' if direction == 'a2d' else 'source'):
                string(record[key], pointer + '/' + key)
            if record['id'] in ids:
                fail(pointer + '/id', 'duplicate bridge ID')
            ids.add(record['id'])
            quantity = record['quantity']
            if quantity not in (('voltage',) if direction == 'a2d' else ('voltage', 'current')):
                fail(pointer + '/quantity', 'unsupported quantity')
            if direction == 'a2d':
                if record['channel'] in a2d_channels:
                    fail(pointer + '/channel', 'duplicate A2D channel')
                a2d_channels.add(record['channel'])
                if record['target'] in targets:
                    fail(pointer + '/target', 'duplicate A2D owner')
                targets.add(record['target'])
                threshold = number(record['threshold'], pointer + '/threshold')
                hysteresis = number(record['hysteresis'], pointer + '/hysteresis')
                if hysteresis < 0:
                    fail(pointer + '/hysteresis', 'must be nonnegative')
                if record['encoding'] != 'binary':
                    fail(pointer + '/encoding', 'unsupported encoding')
                if record['edge_direction'] not in ('rising', 'falling', 'both'):
                    fail(pointer + '/edge_direction', 'unsupported edge direction')
                bridges.append(BridgeSpec(record['id'], direction, record['target'], record['channel'],
                    quantity, threshold, hysteresis, record['edge_direction'], config_path=source_path, pointer=pointer))
            else:
                if record['channel'] in channels:
                    fail(pointer + '/channel', 'duplicate D2A driver')
                channels.add(record['channel'])
                if record['update'] != 'ideal':
                    fail(pointer + '/update', 'unsupported update profile')
                pairs, keys = [], set()
                for j, pair in enumerate(sequence(record['value_map'], pointer + '/value_map')):
                    pp = f'{pointer}/value_map/{j}'
                    if not isinstance(pair, list) or len(pair) != 2:
                        fail(pp, 'expected numeric pair')
                    key, value = number(pair[0], pp + '/0'), number(pair[1], pp + '/1')
                    if key in keys:
                        fail(pp, 'duplicate mapping key')
                    keys.add(key)
                    pairs.append((key, value))
                bridges.append(BridgeSpec(record['id'], direction, record['source'], record['channel'],
                    quantity, value_map=tuple(pairs), config_path=source_path, pointer=pointer))
    runtime = obj(data['runtime'], '/runtime', ('tick_period_seconds',),
                  ('event_time_tolerance_seconds', 'max_same_time_iterations', 'max_events_per_time', 'settle_d2a_before_a2d','cdr_observations'))
    settle=runtime.get('settle_d2a_before_a2d',False)
    if type(settle) is not bool:
        fail('/runtime/settle_d2a_before_a2d','expected boolean')
    cdr=runtime.get('cdr_observations',False)
    if type(cdr) is not bool:
        fail('/runtime/cdr_observations','expected boolean')
    tick = time(runtime['tick_period_seconds'], '/runtime/tick_period_seconds', True)
    tolerance = time(runtime.get('event_time_tolerance_seconds', {'numerator': 0, 'denominator': 1}),
                     '/runtime/event_time_tolerance_seconds', False)
    iterations = positive_int(runtime.get('max_same_time_iterations', 100), '/runtime/max_same_time_iterations')
    events = positive_int(runtime.get('max_events_per_time', 10000), '/runtime/max_events_per_time')
    backend = obj(data['backends'], '/backends', ('ngspice',))
    ng = obj(backend['ngspice'], '/backends/ngspice', (*directions, 'max_step_seconds', 'wall_timeout_seconds'), ('cross',) if data['schema_version']=='1.1' else ())
    cross, cross_targets = [], set()
    for i, record in enumerate(sequence(ng.get('cross', []), '/backends/ngspice/cross')):
        pointer=f'/backends/ngspice/cross/{i}'
        obj(record,pointer,('target','node','observation'))
        for key in record: string(record[key],pointer+'/'+key)
        if record['target'] in cross_targets: fail(pointer+'/target','duplicate cross target')
        if record['observation']!='model_output': fail(pointer+'/observation','source cross requires model_output')
        cross_targets.add(record['target']); cross.append(CrossEndpoint(**record))
    if cross and tolerance: fail('/runtime/event_time_tolerance_seconds','source cross requires zero grouping tolerance')
    if cross and settle: fail('/runtime/settle_d2a_before_a2d','source cross requires arrival-first ordering')
    endpoints = {}
    for direction in directions:
        items, seen, sources = [], set(), set()
        for i, record in enumerate(sequence(ng[direction], '/backends/ngspice/' + direction)):
            pointer = f'/backends/ngspice/{direction}/{i}'
            obj(record, pointer, ('channel', 'node') if direction in ('a2d','sampled_real') else ('channel', 'source_name', 'source_kind'), ('observation',) if direction=='a2d' else ())
            for key, value in record.items():
                string(value, pointer + '/' + key)
            channel = record['channel']
            if channel in seen:
                fail(pointer + '/channel', 'duplicate endpoint channel')
            seen.add(channel)
            if direction in ('a2d','sampled_real'):
                mode=record.get('observation','capacitor_state')
                if mode not in {'capacitor_state','ideal_source','model_output'}:
                    fail(pointer+'/observation','unsupported observation mode')
                items.append(BackendEndpoint(channel, node=record['node'],observation=mode))
            else:
                if record['source_name'].casefold() in sources:
                    fail(pointer + '/source_name', 'duplicate external source')
                sources.add(record['source_name'].casefold())
                matching = next((b for b in bridges if b.direction == direction and b.channel == channel), None)
                if matching is None or record['source_kind'] != matching.quantity:
                    fail(pointer + '/source_kind', 'source kind must match bridge quantity')
                items.append(BackendEndpoint(channel, source_name=record['source_name'], source_kind=record['source_kind']))
        expected = {b.channel for b in bridges if b.direction == direction}
        if seen != expected:
            fail('/backends/ngspice/' + direction, 'endpoints must match all bridge channels')
        endpoints[direction] = tuple(items)
    max_step = time(ng['max_step_seconds'], '/backends/ngspice/max_step_seconds', True)
    timeout = number(ng['wall_timeout_seconds'], '/backends/ngspice/wall_timeout_seconds')
    if timeout <= 0:
        fail('/backends/ngspice/wall_timeout_seconds', 'must be positive')
    return BridgeConfiguration(module, tuple(bridges), tick, tolerance, iterations, events,
                               endpoints['a2d'], endpoints['d2a'], max_step, timeout,
                               endpoints.get('sampled_real',()),data['schema_version'],settle,cdr,tuple(cross))


def read_bridge_config(path: Path) -> BridgeConfiguration:
    try:
        text = Path(path).read_text(encoding='utf-8')
    except (OSError, UnicodeError) as exc:
        raise BridgeConfigError(str(path), '/', str(exc)) from exc
    return parse_bridge_config(text, str(path))


def render_bridge_config(config: BridgeConfiguration) -> str:
    def rational(value):
        return {'numerator': value.numerator, 'denominator': value.denominator}
    groups = {'a2d': [], 'd2a': []}
    if config.schema_version=='1.1':
        groups['sampled_real']=[]
    for b in config.bridges:
        record = {'id': b.id, 'channel': b.channel, 'quantity': b.quantity}
        if b.direction == 'a2d':
            record.update(target=b.symbol, threshold=b.threshold, hysteresis=b.hysteresis,
                          edge_direction=b.edge_direction, encoding='binary')
        elif b.direction=='sampled_real':
            record.update(target=b.symbol,encoding='real',sample='arrival_snapshot')
        else:
            record.update(source=b.symbol, value_map=[list(p) for p in b.value_map], update='ideal')
        groups[b.direction].append(record)
    data = {'schema_version': config.schema_version, 'module': config.module, 'bridges': groups,
            'runtime': {'tick_period_seconds': rational(config.tick_period_seconds),
                        'event_time_tolerance_seconds': rational(config.event_time_tolerance_seconds),
                        'max_same_time_iterations': config.max_same_time_iterations,
                        'max_events_per_time': config.max_events_per_time},
            'backends': {'ngspice': {
                'a2d': [{'channel': e.channel, 'node': e.node, **({'observation':e.observation} if e.observation!='capacitor_state' else {})} for e in config.a2d_endpoints],
                'd2a': [{'channel': e.channel, 'source_name': e.source_name, 'source_kind': e.source_kind} for e in config.d2a_endpoints],
                'max_step_seconds': rational(config.max_step_seconds),
                'wall_timeout_seconds': config.wall_timeout_seconds}}}
    if config.cdr_observations:
        data['runtime']['cdr_observations']=True
    if config.settle_d2a_before_a2d:
        data['runtime']['settle_d2a_before_a2d']=True
    if config.schema_version=='1.1':
        data['backends']['ngspice']['sampled_real']=[{'channel':e.channel,'node':e.node} for e in config.sampled_real_endpoints]
    if config.cross_endpoints:
        data['backends']['ngspice']['cross']=[dict(target=e.target,node=e.node,observation=e.observation) for e in config.cross_endpoints]
    return json.dumps(data, sort_keys=True, indent=2, allow_nan=False) + '\n'
