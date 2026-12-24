# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Strict versioned JSON boundaries for engineering measurements."""
from dataclasses import asdict, fields
import json
import math
import re

from .model import BenchmarkConfig, MeasurementRequest, Metric, Scenario, TrialRecord

MODES = ('ordinary', 'instrumented', 'profiled')
STATUSES = ('success', 'execution_failure', 'timeout', 'measurement_failure', 'semantic_failure', 'cancelled')


def require(condition, message):
    if not condition:
        raise ValueError(f'invalid performance data: {message}')


def loads(content: bytes):
    def pairs(rows):
        result = {}
        for key, value in rows:
            require(key not in result, f'duplicate key {key}')
            result[key] = value
        return result
    try:
        return json.loads(content.decode('utf-8'), object_pairs_hook=pairs,
                          parse_constant=lambda value: require(False, f'nonfinite {value}'))
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError(f'invalid performance JSON: {exc}') from exc


def dumps(value) -> bytes:
    return (json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + '\n').encode()


def shape(value, required, optional=()):
    require(type(value) is dict and set(required) <= set(value) <= set(required) | set(optional), 'object fields')


def identifier(value):
    require(type(value) is str and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,127}', value) is not None, 'identifier')


def positive(value, *, integer=False, zero=False):
    require(type(value) in ((int,) if integer else (int, float)), 'number type')
    require((type(value) is int or math.isfinite(value)) and (value >= 0 if zero else value > 0), 'number range')


def parse_config(content: bytes) -> BenchmarkConfig:
    data = loads(content)
    shape(data, ('schema_version', 'scenarios'), ('warmups', 'repetitions', 'sample_interval_seconds', 'timeout_seconds'))
    require(data.pop('schema_version') == '1.0', 'configuration version')
    rows = data.pop('scenarios')
    require(type(rows) is list and bool(rows), 'nonempty scenarios')
    scenarios, seen = [], set()
    for row in rows:
        shape(row, ('id', 'family', 'horizon', 'delay', 'probes'))
        identifier(row['id'])
        require(row['id'] not in seen and row['family'] in ('event', 'mixed'), 'scenario identity/family')
        seen.add(row['id'])
        for key in ('horizon', 'delay'):
            positive(row[key], integer=True)
        positive(row['probes'], integer=True, zero=True)
        require(row['probes'] <= 32, 'at most 32 scalar probes')
        scenarios.append(Scenario(**row))
    result = BenchmarkConfig(tuple(scenarios), **data)
    positive(result.warmups, integer=True, zero=True)
    positive(result.repetitions, integer=True)
    positive(result.sample_interval_seconds)
    positive(result.timeout_seconds)
    return result


def parse_request(content: bytes) -> MeasurementRequest:
    data = loads(content)
    shape(data, ('schema_version', 'mode', 'trial_id', 'namespace'))
    require(data.pop('schema_version') == '1.0' and data['mode'] in ('instrumented', 'profiled'), 'measurement mode/version')
    identifier(data['trial_id'])
    namespace = data['namespace']
    require(type(namespace) is str and bool(namespace) and all(
        re.fullmatch(r'[A-Za-z0-9_-]+', part) for part in namespace.split('/')), 'relative namespace')
    return MeasurementRequest(**data)


def request_bytes(request: MeasurementRequest) -> bytes:
    data = {'schema_version': '1.0', **asdict(request)}
    parse_request(dumps(data))
    return dumps(data)


def decode_trial(content: bytes) -> TrialRecord:
    data = loads(content)
    shape(data, ('schema_version', *(f.name for f in fields(TrialRecord))))
    require(data.pop('schema_version') == '1.0', 'trial version')
    identifier(data['id'])
    identifier(data['scenario_id'])
    require(data['mode'] in MODES and data['status'] in STATUSES, 'trial mode/status')
    positive(data['repetition'], integer=True, zero=True)
    require(type(data['warmup']) is bool and type(data['exit_code']) in (int, type(None)), 'trial outcome')
    for key in ('provenance', 'artifacts', 'metrics'):
        require(type(data[key]) is dict, key)
    metrics = {}
    for name, row in data['metrics'].items():
        shape(row, ('value', 'unit', 'method', 'scope', 'availability', 'reason'))
        availability, value = row['availability'], row['value']
        require(availability in ('available', 'partial', 'unavailable', 'not_applicable'), 'metric availability')
        require(all(type(row[k]) is str and row[k] for k in ('unit', 'method', 'scope')), 'metric labels')
        if availability in ('available', 'partial'):
            positive(value, zero=True)
        else:
            require(value is None, 'missing metric value')
        require(row['reason'] is None or type(row['reason']) is str, 'metric reason')
        require(availability == 'available' or bool(row['reason']), 'missing metric reason')
        metrics[name] = Metric(**row)
    data['metrics'] = metrics
    return TrialRecord(**data)


def encode_trial(trial: TrialRecord) -> bytes:
    content = dumps({'schema_version': '1.0', **asdict(trial)})
    decode_trial(content)
    return content
