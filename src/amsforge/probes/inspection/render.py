# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Incremental deterministic output with lossless timestamps and evidence."""
from collections.abc import Iterator
from dataclasses import fields, is_dataclass
from fractions import Fraction
import json
from amsforge.probes.recording.codec import encode_observation, policy_data, time_data
from .model import InspectionError


def write_value(value, stream, *, ascii_only=False):
    if isinstance(value, Fraction):value = time_data(value)
    elif is_dataclass(value):value = {f.name: getattr(value, f.name) for f in fields(value)}
    if isinstance(value, dict):
        stream.write('{')
        for i, key in enumerate(sorted(value)):
            if i:stream.write(',')
            stream.write(json.dumps(key, ensure_ascii=ascii_only)+':')
            write_value(value[key], stream, ascii_only=ascii_only)
        stream.write('}')
    elif isinstance(value, (list, tuple, Iterator)):
        stream.write('[')
        for i, item in enumerate(value):
            if i:stream.write(',')
            write_value(item, stream, ascii_only=ascii_only)
        stream.write(']')
    else:stream.write(json.dumps(value, ensure_ascii=ascii_only, allow_nan=False, separators=(',', ':')))


def evidence_data(prepared, match):
    result = {'status': match.status, 'checked_fields': match.checked_fields,
              'unavailable_checks': match.unavailable_checks}
    if match.reference is not None:
        result.update(reference=match.reference, record=prepared.evidence_row(match.reference))
    if match.status == 'ambiguous':
        result.update(candidate_count=match.candidate_count, candidates=prepared.iter_candidates(match))
    return result


def write_evidence(prepared, match, stream):
    write_value(evidence_data(prepared, match), stream)


def row_data(prepared, row):
    return {'signal_id': row.observation.signal_id, 'coordinate': row.coordinate.value,
            'coordinate_basis': row.coordinate.basis, 'order_basis': row.order_basis,
            'same_coordinate_count': row.same_coordinate_count,
            'observation': json.loads(encode_observation(row.observation)),
            'assignment': evidence_data(prepared, row.assignment),
            'bridge': evidence_data(prepared, row.bridge),
            'source_statement': prepared.alignment.source_details(row.observation)}


def document(prepared):
    s = prepared.summary
    return {'schema_version': s.schema_version, 'status': 'completed',
            'inspector_version': s.inspector_version, 'query': s.query,
            'signals': s.resolved_query.signals, 'time_unit': s.resolved_query.time_unit,
            'tick_period': s.resolved_query.tick_period,
            'recording_policy': policy_data(s.metadata.policy),
            'provenance': dict(s.metadata.provenance), 'input_digests': dict(s.input_digests),
            'evidence_availability': dict(s.evidence_availability),
            'evidence_bindings': dict(s.evidence_bindings),
            'content_validation': 'content_checked',
            'matched_count': s.matched_count, 'displayed_count': s.displayed_count,
            'truncated': s.truncated, 'timeline': (row_data(prepared, row) for row in prepared.iter_rows())}


def escaped(value):
    return json.dumps(value, ensure_ascii=True, allow_nan=False)


def text_evidence(prepared, label, match, stream):
    stream.write(f'  {label}: {match.status}')
    if match.reference is not None:
        ref = match.reference
        stream.write(f' {ref.artifact}:{ref.line_number} index={ref.record_index} sha256={ref.sha256}')
        stream.write(' record='+escaped(prepared.evidence_row(ref)))
    stream.write(' unavailable_checks='+escaped(match.unavailable_checks)+'\n')
    if match.status == 'ambiguous':
        stream.write(f'    candidates={match.candidate_count}\n')
        for ref in prepared.iter_candidates(match):
            stream.write(f'    {ref.artifact}:{ref.line_number} index={ref.record_index} sha256={ref.sha256}\n')


def write_inspection(prepared, stream, *, format):
    if format == 'json':
        write_value(document(prepared), stream)
        stream.write('\n')
        return
    if format != 'text':raise InspectionError('INSPECTION_QUERY', 'Inspection format must be text or json.')
    s = prepared.summary
    stream.write(f'AMSForge inspection {s.schema_version}; unit={s.resolved_query.time_unit}; matched={s.matched_count}; displayed={s.displayed_count}; truncated={str(s.truncated).lower()}\n')
    stream.write('Equal-coordinate ties use recorded capture order; cross-domain causality unspecified.\n')
    stream.write('Evidence availability: '+escaped(dict(s.evidence_availability))+'\n')
    stream.write('Evidence bindings: '+escaped(dict(s.evidence_bindings))+'\n')
    for name, digest in s.input_digests:stream.write(f'Input {name} sha256={digest}\n')
    stream.write('Recording policy: '+escaped(policy_data(s.metadata.policy))+'\n')
    stream.write('Provenance: '+escaped(dict(s.metadata.provenance))+'\n')
    # Query and signal metadata use the same lossless serializer as JSON.
    stream.write('Query: ');write_value(s.query, stream, ascii_only=True);stream.write('\n')
    stream.write('Signals: ');write_value(s.resolved_query.signals, stream, ascii_only=True);stream.write('\n')
    stream.write('coordinate | signal | acquisition | value | DES order | observation sequence\n')
    signals = {signal.signal_id: signal for signal in s.resolved_query.signals}
    for row in prepared.iter_rows():
        obs = row.observation
        time = row.coordinate.value
        value = escaped(obs.value) if obs.initialized else 'uninitialized (null)'
        stream.write(f'{time.numerator}/{time.denominator} [{row.coordinate.basis}] | '+
                     escaped('.'.join(signals[obs.signal_id].canonical_path))+f' | {obs.acquisition} | {value} | '+
                     f'delta={obs.delta} phase={obs.phase} | {obs.sequence}\n')
        stream.write('  observation='+escaped(json.loads(encode_observation(obs)))+'\n')
        source = prepared.alignment.source_details(obs)
        if source is not None:stream.write('  source_statement='+escaped(source)+'\n')
        text_evidence(prepared, 'assignment', row.assignment, stream)
        text_evidence(prepared, 'bridge', row.bridge, stream)
