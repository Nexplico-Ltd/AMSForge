# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Pin recording observation decoding to a frozen copy of the pre-optimization code.

The ``reference_*`` functions below are verbatim copies of ``strict_document``,
``decode_observation`` and ``validate_observation`` from before the decode fast path.
Production decoding must accept and reject exactly the same inputs, with the same error
class, code and message.
"""
from dataclasses import fields
from fractions import Fraction
import json
import math
import re

import pytest
import yaml

from amsforge.frontend.source import SourcePosition, SourceSpan
from amsforge.probes.recording import codec
from amsforge.probes.recording.codec import (MAX_RECORD_BYTES, OPERATIONS, decode_observation,
                                             encode_observation, fail, integer, rational)
from amsforge.probes.recording.model import Observation, RecordingError
from amsforge.probes.recording.policy import _pairs, _walk_needed, strict_document


# ---- frozen oracle (verbatim copies; do not edit) ------------------------------------

def reference_strict_document(content: bytes, *, format: str, source_path: str):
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


def reference_validate_observation(row: Observation):
    if not isinstance(row, Observation):
        fail('Expected an observation.')
    integer(row.sequence)
    if type(row.signal_id) is not str or not re.fullmatch(r'sig_[0-9a-f]{64}', row.signal_id):
        fail('Invalid signal identity.')
    if row.operation not in OPERATIONS or row.acquisition not in OPERATIONS[row.operation]:
        fail('Observation operation and acquisition disagree.')
    if row.value_type not in ('integer', 'real') or type(row.initialized) is not bool:
        fail('Invalid scalar type or initialization flag.')
    if row.initialized:
        if type(row.value) is not (int if row.value_type == 'integer' else float):
            fail('Scalar value has the wrong type.')
        if type(row.value) is float and not math.isfinite(row.value):
            fail('Recorded values must be finite.')
    elif row.value is not None or row.acquisition != 'initial':
        fail('Only an initial observation can be uninitialized, with a null value.')
    for value in (row.tick, row.delta, row.source_sequence):
        if value is not None:
            integer(value)
    for value in (row.physical_time, row.requested_time):
        if value is not None and (type(value) is not Fraction or value < 0):
            fail('Observation time must be a nonnegative rational.')
    if row.phase is not None and row.phase not in ('active', 'nonblocking-update'):
        fail('Unsupported scheduler phase.')
    if row.native_time_hex is not None:
        try:
            native = float.fromhex(row.native_time_hex)
            if not math.isfinite(native) or native < 0 or native.hex() != row.native_time_hex:
                fail('Invalid native timestamp.')
        except (ValueError, TypeError, OverflowError) as exc:
            raise RecordingError('RECORDING_ARTIFACT', 'Invalid native timestamp.') from exc
    if row.tick is not None and row.physical_time is not None:
        fail('Native event ticks and physical timestamps are distinct time modes.')
    if row.operation != 'voltage' and row.tick is None and row.physical_time is None:
        fail('Event and bridge records require an actual time.')
    if row.operation == 'voltage' and (row.native_time_hex is None or row.delta is not None or row.phase is not None):
        fail('Analog records require native time without invented DES ordering.')
    if (row.requested_time is not None) != (row.acquisition == 'requested_analog'):
        fail('Requested timestamps belong to requested observations.')
    if type(row.references) is not tuple or any(type(pair) is not tuple or len(pair) != 2
            or type(pair[0]) is not str or not pair[0] or type(pair[1]) not in (str, int) for pair in row.references):
        fail('Invalid source observation references.')
    if len(dict(row.references)) != len(row.references):
        fail('Duplicate observation references.')


def reference_decode_observation(content: bytes) -> Observation:
    if len(content) > MAX_RECORD_BYTES:
        fail('Observation exceeds the 1 MiB record limit.')
    data = reference_strict_document(content, format='json', source_path='probe-observations.ndjson.gz')
    names = {field.name for field in fields(Observation)}
    required = {'sequence', 'signal_id', 'operation', 'acquisition', 'value_type', 'initialized', 'value'}
    if type(data) is not dict or not required <= set(data) or set(data) - names:
        fail('Missing or unknown observation fields.')
    for name in ('physical_time', 'requested_time'):
        if name in data:
            data[name] = rational(data[name])
    references = data.get('references', [])
    if type(references) is not list or any(type(pair) is not list for pair in references):
        fail('Invalid reference array.')
    data['references'] = tuple(tuple(pair) for pair in references)
    row = Observation(**data)
    reference_validate_observation(row)
    return row


# ---- corpus ---------------------------------------------------------------------------

SID = 'sig_' + 'a' * 64
BASE_ROWS = (
    Observation(0, SID, 'event_value', 'initial', 'real', False, None, tick=0),
    Observation(1, SID, 'event_value', 'initial', 'integer', True, 7, tick=0),
    Observation(2, SID, 'event_value', 'event_commit', 'integer', True, 3, tick=1, delta=0,
                phase='active', source_sequence=0),
    Observation(3, SID, 'event_value', 'event_commit', 'real', True, -0.5,
                physical_time=Fraction(1, 3), delta=1, phase='nonblocking-update', source_sequence=1),
    Observation(4, SID, 'bridge_value', 'bridge_transfer', 'real', True, 0.5,
                physical_time=Fraction(1, 3), references=(('a', 1), ('b', 'x'))),
    Observation(5, SID, 'voltage', 'accepted_analog', 'real', True, 1.25, native_time_hex=(0.5).hex()),
    Observation(6, SID, 'voltage', 'requested_analog', 'real', True, 1.25,
                native_time_hex=(0.5).hex(), requested_time=Fraction(1, 2)),
)
SUBSTITUTES = (None, True, False, 0, -1, 1, 1.5, 'x', '', [], {}, [[]], [1], {'a': 1},
               {'numerator': 1, 'denominator': 2}, 10 ** 30, -0.0)


def lines():
    return [encode_observation(row) for row in BASE_ROWS]


def corpus_lines():
    out = list(lines())
    for line in lines():
        data = json.loads(line)
        out.append(json.dumps({**data, 'unknown_field': 1}).encode() + b'\n')
        out.append(b'{"sequence":0,' + line[1:])  # duplicate key
        for key in data:
            out.append(json.dumps({k: v for k, v in data.items() if k != key}).encode() + b'\n')
            for value in SUBSTITUTES:
                out.append(json.dumps({**data, key: value}).encode() + b'\n')
            for literal in ('NaN', 'Infinity', '-Infinity'):
                out.append(json.dumps({**data, key: '__s__'}).replace('"__s__"', literal).encode() + b'\n')
        out.append(line[:5] + b'\xff' + line[5:])
        out.append(line[: len(line) // 2])
        out.append(line.rstrip(b'\n'))
    for depth in range(120, 134):
        out.append(b'{"references":' + b'[' * depth + b']' * depth + b'}\n')
        out.append(b'{"references":' + b'[' * depth + b'1' + b']' * depth + b'}\n')
    out += [b'', b'\n', b'[]\n', b'null\n', b'1\n', b'"x"\n', b'{}\n', b' ' * (MAX_RECORD_BYTES + 1)]
    return out


def outcome(function, *args, **kwargs):
    try:
        return ('ok', function(*args, **kwargs))
    except Exception as exc:  # the verdict, not the exception type, is under test
        return ('error', type(exc).__name__, getattr(exc, 'code', None), str(exc))


def decode_verdict(function, line):
    return outcome(function, line)


# ---- tests ----------------------------------------------------------------------------

def test_decode_matches_the_reference_on_every_input():
    for line in corpus_lines():
        assert decode_verdict(decode_observation, line) == decode_verdict(reference_decode_observation, line), line[:120]


def test_the_corpus_exercises_both_verdicts():
    verdicts = [decode_verdict(reference_decode_observation, line)[0] for line in corpus_lines()]
    assert verdicts.count('ok') >= 20 and verdicts.count('error') >= 100


def _document(content):
    return outcome(strict_document, content, format='json', source_path='x'), \
        outcome(reference_strict_document, content, format='json', source_path='x')


@pytest.mark.parametrize('content', (
    b'[' * 127 + b'1' + b']' * 127, b'[' * 128 + b'1' + b']' * 128, b'[' * 129 + b'1' + b']' * 129,
    b'{"a":' * 127 + b'1' + b'}' * 127, b'{"a":' * 128 + b'1' + b'}' * 128,
    b'[' + b','.join([b'0'] * 99998) + b']', b'[' + b','.join([b'0'] * 99999) + b']',
    b'[' + b','.join([b'0'] * 100000) + b']', b'[' + b','.join([b'0'] * 100001) + b']',
    b'[[' + b','.join([b'0'] * 50000) + b'],[' + b','.join([b'0'] * 49996) + b']]',
    b'[[' + b','.join([b'0'] * 50000) + b'],[' + b','.join([b'0'] * 49997) + b']]',
    b'{"a":[' * 63 + b'1' + b']}' * 63, b'{"a":[' * 64 + b'1' + b']}' * 64, b'{"a":[' * 65 + b'1' + b']}' * 65,
    b'["' + b'[' * 100000 + b'"]', b'["' + b'{' * 100000 + b'"]', b'["' + b'x' * 100000 + b'"]',
    b'{"a":1,"a":2}', b'{"a":NaN}', b'\xff', b'', b'[1,', b'{"a":[1,{"b":[2]}]}',
))
def test_strict_document_matches_the_reference_at_the_limits(content):
    new, old = _document(content)
    assert new == old


def test_the_limits_are_actually_crossed():
    assert _document(b'[' + b','.join([b'0'] * 99999) + b']')[1][0] == 'ok'
    assert _document(b'[' + b','.join([b'0'] * 100000) + b']')[1][0] == 'error'
    assert _document(b'[' * 128 + b'1' + b']' * 128)[1][0] == 'ok'
    assert _document(b'[' * 129 + b'1' + b']' * 129)[1][0] == 'error'


def test_the_harness_detects_a_divergence(monkeypatch):
    bad = json.loads(lines()[2])
    bad['signal_id'] = 'not-a-signal'
    line = json.dumps(bad).encode() + b'\n'
    assert decode_verdict(decode_observation, line)[0] == 'error'
    monkeypatch.setattr(codec, 'validate_observation', lambda row: None)
    assert decode_verdict(decode_observation, line) != decode_verdict(reference_decode_observation, line)


def test_walk_needed_at_the_bounds():
    assert not _walk_needed('[' * 128)
    assert _walk_needed('[' * 129)
    assert not _walk_needed('{' * 64 + '[' * 64)
    assert _walk_needed('{' * 64 + '[' * 65)
    assert not _walk_needed('0' * 100000)
    assert _walk_needed('0' * 100001)
    assert not _walk_needed(lines()[2].decode())
    assert _walk_needed('"' + '[' * 129 + '"')  # brackets inside strings count: the bound stays conservative


def test_the_shortcut_never_changes_a_verdict():
    for line in corpus_lines():
        assert outcome(strict_document, line, format='json', source_path='x') == \
            outcome(reference_strict_document, line, format='json', source_path='x'), line[:120]
