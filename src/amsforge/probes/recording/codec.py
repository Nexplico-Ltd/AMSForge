# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Strict typed recording schemas with exact rational and native timing."""
from dataclasses import fields
from fractions import Fraction
import json
import math
import re
from amsforge.probes.codec import _encode, _decode, render_probe_artifact, read_probe_artifact
from .model import Observation, RecordingMetadata, RecordedSignal, RecordingError, RecordingPolicy, RequestedGrid
from .policy import strict_document, validate_policy

MAX_RECORD_BYTES = 1024 * 1024
_OBSERVATION_FIELDS = fields(Observation)
_OBSERVATION_NAMES = frozenset(field.name for field in _OBSERVATION_FIELDS)
ACQUISITIONS = {'initial', 'event_commit', 'bridge_transfer', 'accepted_analog', 'requested_analog'}
OPERATIONS = {'event_value': ('initial', 'event_commit'), 'bridge_value': ('bridge_transfer',),
              'voltage': ('accepted_analog', 'requested_analog')}


def fail(message):
    raise RecordingError('RECORDING_ARTIFACT', message)


def integer(value, *, minimum=0):
    if type(value) is not int or value < minimum:
        fail('Expected a nonnegative integer.')
    return value


def rational(value):
    if type(value) is not dict or set(value) != {'numerator', 'denominator'}:
        fail('Expected an exact rational timestamp.')
    numerator, denominator = integer(value['numerator']), integer(value['denominator'], minimum=1)
    result = Fraction(numerator, denominator)
    if result.numerator != numerator or result.denominator != denominator:
        fail('Rational timestamp must be reduced.')
    return result


def time_data(value):
    return {'numerator': value.numerator, 'denominator': value.denominator}


def json_bytes(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)+'\n').encode('utf-8')


def validate_observation(row: Observation):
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


def encode_observation(row: Observation) -> bytes:
    encoder = json.JSONEncoder(sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)
    return _encode_observation(row, encoder)


def _encode_observation(row: Observation, encoder: json.JSONEncoder) -> bytes:
    validate_observation(row)
    data = {}
    for field in (_OBSERVATION_FIELDS if type(row) is Observation else fields(row)):
        value = getattr(row, field.name)
        if value is None and field.name != 'value':
            continue
        data[field.name] = time_data(value) if type(value) is Fraction else list(map(list, value)) if field.name == 'references' else value
    content = (encoder.encode(data)+'\n').encode('utf-8')
    if len(content) > MAX_RECORD_BYTES:
        fail('Observation exceeds the 1 MiB record limit.')
    return content


def decode_observation(content: bytes) -> Observation:
    if len(content) > MAX_RECORD_BYTES:
        fail('Observation exceeds the 1 MiB record limit.')
    data = strict_document(content, format='json', source_path='probe-observations.ndjson.gz')
    names = _OBSERVATION_NAMES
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
    validate_observation(row)
    return row


def policy_data(policy):
    return {'schema_version': policy.schema_version, 'accepted_analog_samples': policy.accepted_analog_samples,
            'requested_times': [time_data(t) for t in policy.requested_times],
            'requested_grid': {name: time_data(getattr(policy.requested_grid, name)) for name in ('start', 'step', 'stop')}
            if policy.requested_grid is not None else None}


def validate_metadata(metadata):
    if metadata.schema_version != '1.0' or metadata.status != 'completed':
        fail('Recording is not a supported completed capture.')
    validate_policy(metadata.policy)
    if not re.fullmatch('[0-9a-f]{64}', metadata.stream_sha256):
        fail('Invalid recording digest.')
    integer(metadata.total_count)
    if type(metadata.stream_path) is not str or metadata.stream_path != 'probe-observations.ndjson.gz':
        fail('Unsupported recording stream path.')
    ids = {signal.signal_id for signal in metadata.signals}
    if len(ids) != len(metadata.signals) or not ids:
        fail('Missing or duplicate recorded signals.')
    if {(s.signal_id, s.operation) for s in metadata.signals} != {(p.signal_id, p.operation) for p in metadata.plan.probes}:
        fail('Signal metadata does not match its validated plan.')
    for signal in metadata.signals:
        if (not re.fullmatch('sig_[0-9a-f]{64}', signal.signal_id) or signal.operation not in OPERATIONS
                or signal.value_type not in ('integer', 'real') or not signal.canonical_path
                or signal.kind not in ('event_variable', 'bridge_signal', 'electrical_node')
                or any(type(segment) is not str or not segment for path in (signal.canonical_path, *signal.aliases) for segment in path)):
            fail('Invalid signal metadata.')
    keys = set()
    total = 0
    for sid, acquisition, count in metadata.counts:
        integer(count)
        if sid not in ids or acquisition not in ACQUISITIONS or (sid, acquisition) in keys:
            fail('Invalid or duplicate stream counts.')
        keys.add((sid, acquisition))
        total += count
    if total != metadata.total_count:
        fail('Stream counts disagree with recording total.')
    expected = set()
    amounts = {(sid, acquisition): count for sid, acquisition, count in metadata.counts}
    requested_count = len(metadata.policy.requested_times)
    if metadata.policy.requested_grid is not None:
        grid = metadata.policy.requested_grid
        requested_count = (grid.stop - grid.start) // grid.step + 1
    for signal in metadata.signals:
        for acquisition in OPERATIONS[signal.operation]:
            if acquisition == 'accepted_analog' and not metadata.policy.accepted_analog_samples:
                continue
            if acquisition == 'requested_analog' and not requested_count:
                continue
            expected.add((signal.signal_id, acquisition))
        if signal.operation == 'event_value' and amounts.get((signal.signal_id, 'initial')) != 1:
            fail('Completed event capture requires exactly one initial state per signal.')
        if signal.operation == 'voltage' and metadata.policy.accepted_analog_samples and amounts.get((signal.signal_id, 'accepted_analog'), 0) < 1:
            fail('Completed analog capture requires accepted native samples.')
        if signal.operation == 'voltage' and requested_count and amounts.get((signal.signal_id, 'requested_analog')) != requested_count:
            fail('Completed requested capture must contain every requested time.')
    if keys != expected:
        fail('Stream counts do not match the recording acquisition policy.')
    for pairs in (metadata.provenance, metadata.capture_evidence):
        if len(dict(pairs)) != len(pairs) or any(type(k) is not str or type(v) is not str for k, v in pairs):
            fail('Invalid provenance or capture evidence.')
    if metadata.tick_period is not None and (type(metadata.tick_period) is not Fraction or metadata.tick_period <= 0):
        fail('Invalid physical tick period.')


def render_recording_metadata(metadata: RecordingMetadata) -> bytes:
    validate_metadata(metadata)
    data = {field.name: getattr(metadata, field.name) for field in fields(metadata)}
    data.update(signals=[_encode(signal) for signal in metadata.signals],
                plan=json.loads(render_probe_artifact(metadata.plan)), policy=policy_data(metadata.policy),
                tick_period=time_data(metadata.tick_period) if metadata.tick_period is not None else None)
    return json_bytes(data)


def read_recording_metadata(content: bytes) -> RecordingMetadata:
    try:
        data = strict_document(content, format='json', source_path='probe-recording.json')
        if type(data) is not dict or set(data) != {field.name for field in fields(RecordingMetadata)}:
            fail('Missing or unknown recording metadata fields.')
        data['plan'] = read_probe_artifact(json_bytes(data['plan']), artifact_kind='validated-plan')
        data['signals'] = tuple(_decode(RecordedSignal, item) for item in data['signals'])
        policy = data['policy']
        if type(policy) is not dict or set(policy) != {'schema_version', 'accepted_analog_samples', 'requested_times', 'requested_grid'}:
            fail('Invalid saved recording policy.')
        grid = policy['requested_grid']
        if grid is not None and (type(grid) is not dict or set(grid) != {'start', 'step', 'stop'}):
            fail('Invalid saved grid.')
        data['policy'] = RecordingPolicy(policy['accepted_analog_samples'], tuple(rational(t) for t in policy['requested_times']),
                                        RequestedGrid(*(rational(grid[name]) for name in ('start', 'step', 'stop'))) if grid is not None else None,
                                        policy['schema_version'])
        for key in ('provenance', 'counts', 'capture_evidence'):
            if type(data[key]) is not list or any(type(pair) is not list for pair in data[key]):
                fail('Expected metadata arrays.')
            data[key] = tuple(tuple(pair) for pair in data[key])
        data['tick_period'] = rational(data['tick_period']) if data['tick_period'] is not None else None
        result = RecordingMetadata(**data)
        validate_metadata(result)
        return result
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError) as exc:
        if isinstance(exc, RecordingError):
            raise
        raise RecordingError('RECORDING_ARTIFACT', str(exc)) from exc
