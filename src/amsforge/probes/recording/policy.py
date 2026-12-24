# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Strict policy parsing and constant-space exact observation grids."""
from decimal import Decimal, InvalidOperation
from fractions import Fraction
import json
import re
import yaml
from amsforge.frontend.source import SourcePosition, SourceSpan
from .model import RecordingError, RecordingPolicy, RequestedGrid


def decimal_time(value: str, *, positive: bool = False) -> Fraction:
    if (type(value) is not str or len(value) > 4096 or
            not re.fullmatch(r'[+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?', value)):
        raise RecordingError('RECORDING_TIME', 'Time must be a nonnegative exact decimal string.')
    try:
        number = Decimal(value)
        if not number.is_finite() or abs(number.as_tuple().exponent) > 4096:
            raise ValueError('decimal exponent outside supported range')
        result = Fraction(number)
    except (InvalidOperation, ValueError, OverflowError) as exc:
        raise RecordingError('RECORDING_TIME', str(exc)) from exc
    if positive and not result > 0:
        raise RecordingError('RECORDING_TIME', 'Time period must be positive.')
    return result


def _pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError('duplicate key ' + str(key))
        result[key] = value
    return result


class _Loader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        return _pairs((self.construct_object(key, deep=deep),
                       self.construct_object(value, deep=deep)) for key, value in node.value)


def _walk_needed(text: str) -> bool:
    """Whether the structure walk in ``strict_document`` could possibly raise.

    ``json.loads`` yields no aliases and only string keys, so only the node and depth limits
    can fire. Every node occupies at least one character, so at most ``len(text)`` nodes exist;
    nesting depth never exceeds the number of containers, and brackets inside strings only
    over-count them. Within both bounds the walk provably returns without raising.
    """
    return len(text) > 100000 or text.count('[') + text.count('{') > 128


def strict_document(content: bytes, *, format: str, source_path: str):
    position = SourcePosition(0, 1, 1)
    span = SourceSpan(source_path, position, position)
    try:
        text = content.decode('utf-8')
        if format == 'json':
            data = json.loads(text, object_pairs_hook=_pairs,
                              parse_constant=lambda value: (_ for _ in ()).throw(ValueError('nonfinite number')))
        elif format == 'yaml':
            data = yaml.load(text, Loader=_Loader)
        else:
            raise ValueError('expected JSON or YAML')
        if format == 'json' and not _walk_needed(text):
            return data
        active = set()
        count = 0
        def visit(value, depth=0):
            nonlocal count
            count += 1
            if depth > 128 or count > 100000:
                raise ValueError('configuration nesting or expansion limit')
            if type(value) in (dict, list):
                if id(value) in active:
                    raise ValueError('cyclic configuration alias')
                active.add(id(value))
                if type(value) is dict and any(type(key) is not str for key in value):
                    raise ValueError('configuration keys must be strings')
                for child in value.values() if type(value) is dict else value:
                    visit(child, depth + 1)
                active.remove(id(value))
        visit(data)
        return data
    except (ValueError, TypeError, UnicodeError, RecursionError, yaml.YAMLError) as exc:
        mark = getattr(exc, 'problem_mark', None)
        if mark is not None:
            position = SourcePosition(mark.index, mark.line + 1, mark.column + 1)
            span = SourceSpan(source_path, position, position)
        raise RecordingError('RECORDING_INPUT', str(exc), span=span) from exc


def validate_policy(policy: RecordingPolicy) -> None:
    if (not isinstance(policy, RecordingPolicy) or policy.schema_version != '1.0'
            or type(policy.accepted_analog_samples) is not bool or type(policy.requested_times) is not tuple):
        raise RecordingError('RECORDING_POLICY', 'Unsupported or malformed recording policy.')
    times = policy.requested_times
    if any(type(time) is not Fraction or time < 0 for time in times) or any(a >= b for a, b in zip(times, times[1:])):
        raise RecordingError('RECORDING_TIME', 'Requested times must be strictly increasing nonnegative rational times.')
    grid = policy.requested_grid
    if grid is not None and (not isinstance(grid, RequestedGrid) or times or
            any(type(time) is not Fraction for time in (grid.start, grid.step, grid.stop))
            or grid.start < 0 or grid.step <= 0 or grid.stop < grid.start):
        raise RecordingError('RECORDING_TIME', 'Invalid requested observation grid.')


def parse_recording_policy(content: bytes, *, format: str, source_path: str) -> RecordingPolicy:
    data = strict_document(content, format=format, source_path=source_path)
    try:
        if (type(data) is not dict or not {'schema_version', 'accepted_analog_samples'} <= set(data)
                or set(data) - {'schema_version', 'accepted_analog_samples', 'requested_times', 'requested_grid'}
                or data['schema_version'] != '1.0' or type(data['accepted_analog_samples']) is not bool):
            raise RecordingError('RECORDING_POLICY', 'Expected strict recording policy schema 1.0.')
        if 'requested_times' in data and 'requested_grid' in data:
            raise RecordingError('RECORDING_POLICY', 'Select a requested list or grid, not both.')
        times = data.get('requested_times', [])
        if type(times) is not list:
            raise RecordingError('RECORDING_POLICY', 'Requested times must be an array.')
        grid = data.get('requested_grid')
        if 'requested_grid' in data:
            if type(grid) is not dict or set(grid) != {'start', 'step', 'stop'}:
                raise RecordingError('RECORDING_POLICY', 'Expected exactly grid start, step and stop.')
            grid = RequestedGrid(decimal_time(grid['start']), decimal_time(grid['step'], positive=True), decimal_time(grid['stop']))
        policy = RecordingPolicy(data['accepted_analog_samples'], tuple(decimal_time(time) for time in times), grid)
        validate_policy(policy)
        return policy
    except RecordingError as exc:
        if exc.span is None:
            position = SourcePosition(0, 1, 1)
            exc.span = SourceSpan(source_path, position, position)
        raise


def iter_requested_times(policy: RecordingPolicy, *, horizon: Fraction):
    validate_policy(policy)
    if type(horizon) is not Fraction or horizon < 0:
        raise RecordingError('RECORDING_TIME', 'A nonnegative exact horizon is required.')
    grid = policy.requested_grid
    end = grid.stop if grid is not None else policy.requested_times[-1] if policy.requested_times else Fraction(0)
    if end > horizon:
        raise RecordingError('RECORDING_TIME', 'Requested observations exceed the run horizon.')
    if grid is None:
        return iter(policy.requested_times)
    count = (grid.stop - grid.start) // grid.step + 1
    return (grid.start + index * grid.step for index in range(count))
